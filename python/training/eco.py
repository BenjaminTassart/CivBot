"""Entraînement économique en lots sur CPU. Aucune connexion au jeu."""
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
import secrets
import shutil
import time

import numpy as np
import torch
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.vec_env import DummyVecEnv

from env.bassin import BasinEnv
from env.economic_score import OBJECTIVE
from training.strategy import empire_model, update_preferences


def latest_source():
    candidate=Path("checkpoints/eco/candidat.zip")
    if candidate.is_file():
        return candidate
    for folder in ("checkpoints/live/empire", "checkpoints/live"):
        path=max((p for p in Path(folder).glob("civbot_*.zip")
                  if not p.name.endswith(".tmp.zip")),default=None)
        if path:
            return path
    path=Path("checkpoints/simulation/capital_v1.zip")
    return path if path.exists() else None


class Batch(BaseCallback):
    columns = ("partie", "score", "villes", "production", "science", "culture",
               "choix_secondaires", "graine_monde", "depart", "objectif")

    def __init__(self,writer):
        super().__init__()
        self.writer=writer
        self.completed=0

    def _on_rollout_start(self):
        self.rows=[[] for _ in range(self.training_env.num_envs)]

    def _on_step(self):
        for history,info in zip(self.rows,self.locals["infos"]):
            history.append((info["reward"],info["decisions"],info["empire"],
                            info.get("world_seed",""),info.get("start_kind","")))
        return True

    def _on_rollout_end(self):
        # Toutes les trajectoires partagent les mêmes paramètres de départ.
        # Moyenner les mises à jour pour éviter un biais lié à l'ordre des cartes.
        old=self.model.preferences
        baseline=self.model.baselines
        changes={}
        means={}
        for history in self.rows:
            rewards,actions,states,seeds,kinds=zip(*history)
            self.model.preferences=old.copy()
            self.model.baselines=baseline.copy()
            update_preferences(self.model,actions,rewards)
            for k,v in self.model.preferences.items():
                changes[k]=changes.get(k,0)+(v-old.get(k,0))/len(self.rows)
            for k,v in self.model.baselines.items():
                means[k]=means.get(k,0)+v/len(self.rows)
            self.completed+=1
            e=states[-1]
            self.writer.writerow([self.completed,round(sum(rewards),3),e["villes"],
                                  e["production"],e["science"],e["culture"],sum(map(len,actions)),seeds[0],kinds[0],
                                  OBJECTIVE])
        old.update({k:old.get(k,0)+v for k,v in changes.items()})
        self.model.preferences=old
        self.model.baselines=means


def evaluate(model, seeds, horizon, trace=None, factory=BasinEnv, economics=None):
    """Les cartes et les tirages sont appariés entre deux versions."""
    envs=[factory(horizon) for _ in seeds]
    for e in envs:
        e.set_observations(model.observation_version)
        e.driver.preferences=model.preferences
    obs=[e.reset(seed=s)[0] for e,s in zip(envs,seeds)]
    scores=np.zeros(len(envs))
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(seeds[0])
        for turn in range(horizon):
            acts,_=model.predict(np.stack(obs),action_masks=np.stack([e.action_masks() for e in envs]),
                                 deterministic=False)
            for i,(env,act) in enumerate(zip(envs,acts)):
                obs[i],reward,_,_,info=env.step(act)
                scores[i]+=reward
                if economics is not None and "economics" in info:
                    row=economics.setdefault(seeds[i],{})
                    for key in ("production","science","culture"):
                        row[key]=env.empire[key]
                        row[key+"_cumule"]=row.get(key+"_cumule",0)+env.empire[key]
                    row["villes"]=env.empire["villes"]
                    row.update(info["economics"])
                if trace and i==0:
                    detail=env.driver.trace() if hasattr(env.driver,"trace") else {}
                    print(json.dumps(dict(tour=turn+1,projet=info["choice"],score=reward,objective=OBJECTIVE,
                                          empire=env.empire,decisions=info["decisions"],**detail)),file=trace)
    for env in envs:
        env.close()
    return scores


def save(model,path):
    tmp=path.with_suffix(".tmp.zip")
    model.save(tmp)
    tmp.replace(path)


def train(games=1024,batch=16,horizon=60,seed=42,source=None,root=Path("checkpoints/eco"),*,profile=None,
          incumbent=None):
    if batch<1 or games<batch or games%batch or horizon<2 or seed<0 or seed>=2**31:
        raise ValueError("Nombre de parties multiple du lot, au moins 2 tours et graine entre 0 et 2^31-1.")
    torch.set_num_threads(1)
    factory=BasinEnv
    if profile is not None:
        from functools import partial
        from env.bassin_v2 import BasinV2Env
        factory=partial(BasinV2Env,profile=profile)
    run=root/datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    run.mkdir(parents=True)
    if profile is not None:
        (run/"calibrage.json").write_text(json.dumps(profile,indent=2),encoding="utf-8")
    env=DummyVecEnv([lambda: factory(horizon) for _ in range(batch)])
    if incumbent is not None:
        shutil.copyfile(incumbent,run/"reference.zip")
        if source==incumbent:
            initial=run/"reference.zip"
        else:
            initial=run/"initial.zip"
            shutil.copyfile(source,initial)
    else:
        initial=source
    model=empire_model(initial,env,horizon,seed,upgrade=True)
    initial_steps=model.num_timesteps
    # Réinitialiser le tirage même si l'archive source provient d'une autre série.
    model.set_random_seed(seed)
    model.batch_size=horizon*batch
    live_baselines=model.baselines
    model.baselines={}
    for e in env.envs:
        e.driver.preferences=model.preferences
    print(f"Source {source} | {games} parties par lots de {batch} | {horizon} tours | graine {seed}",flush=True)
    # Graines disjointes de celles des environnements d'apprentissage.
    start=3_000_000_000+(seed%1_000_000)*256
    selection=range(start,start+64)
    holdout=range(start+64,start+192)
    before,after={},{}
    benchmark=model
    if initial is not None:
        reference_path=run/"reference.zip" if incumbent is not None else initial
        benchmark=empire_model(reference_path,factory(horizon),horizon,seed,frozen=True)
        print(f"Comparaison à la référence {reference_path}",flush=True)
    reference=evaluate(benchmark,holdout,horizon,factory=factory,economics=before)
    if benchmark is not model:
        benchmark.get_env().close()
        model.set_random_seed(seed)
    best=float(evaluate(model,selection,horizon,factory=factory).mean())
    print(f"Référence sur {len(selection)} cartes de sélection : {best:.2f}",flush=True)
    best_at=0
    best_path=run/"best.zip"
    save(model,best_path)
    started=time.perf_counter()
    with (run/"parties.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.writer(stream,delimiter=";")
        writer.writerow(Batch.columns)
        callback=Batch(writer)
        for n in range(1,games//batch+1):
            model.learn(horizon*batch,reset_num_timesteps=False,callback=callback)
            stream.flush()
            if n%8==0 or n*batch==games:
                value=float(evaluate(model,selection,horizon,factory=factory).mean())
                if value>best:
                    best,best_at=value,n*batch
                    save(model,best_path)
                print(f"{n*batch}/{games} | sélection {value:.2f} | meilleure moyenne {best:.2f}",flush=True)
                save(model,run/"last.zip")
    elapsed=time.perf_counter()-started
    env.close()
    # Rechargement dans un environnement unique comme lors du passage en jeu.
    selected=empire_model(best_path,factory(horizon),horizon,seed)
    with (run/"exemple.jsonl").open("w",encoding="utf-8") as trace:
        final=evaluate(selected,holdout,horizon,trace,factory,economics=after)
    diff=final-reference
    with (run/"comparaison.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.writer(stream,delimiter=";")
        writer.writerow(["graine","avant","apres","ecart","objectif"])
        for row in zip(holdout,reference,final,diff):
            writer.writerow([*row,OBJECTIVE])
    margin=1.96*float(diff.std(ddof=1))/np.sqrt(len(diff))
    promoted=bool(diff.mean()>margin and best_at)
    summary=dict(objectif=OBJECTIVE,source=str(source),games=games,batch=batch,horizon=horizon,seed=seed,
                 reference=str(incumbent or source),retenu=promoted,
                 tours_depart=initial_steps,tours_selection=selected.num_timesteps,
                 seconds=round(elapsed,2),best_at=best_at,selection=best,
                 before=float(reference.mean()),after=float(final.mean()),
                 delta=float(diff.mean()),margin95=float(margin),
                 wins=int((diff>0).sum()),losses=int((diff<0).sum()),maps=len(diff))
    if before and after:
        summary["economie"]={}
        with (run/"economie.csv").open("w",encoding="utf-8-sig",newline="") as stream:
            writer=csv.writer(stream,delimiter=";")
            writer.writerow(["graine","indicateur","avant","apres","ecart"])
            for key in before[holdout[0]]:
                a=np.array([before[s][key] for s in holdout])
                b=np.array([after[s][key] for s in holdout])
                writer.writerows(zip(holdout,[key]*len(a),a,b,b-a))
                summary["economie"][key]=dict(avant=float(a.mean()),apres=float(b.mean()))
    (run/"bilan.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(f"Test sur {len(diff)} cartes inédites : {reference.mean():.2f} → {final.mean():.2f} "
          f"({summary['wins']} victoires, {summary['losses']} reculs). Durée des lots {elapsed:.1f} s.")
    # Le niveau moyen de récompense en simulation ne doit pas servir de référence en jeu.
    selected.baselines=live_baselines
    save(selected,run/"transfert.zip")
    if promoted:
        tmp=root/(run.name+".tmp.zip")
        shutil.copyfile(run/"transfert.zip",tmp)
        tmp.replace(root/"candidat.zip")
        print("Candidat de simulation disponible pour un essai en jeu.")
    else:
        print("Aucun nouveau candidat retenu. Les archives antérieures restent intactes.")
    print(f"Rapports : {run.resolve()}")
    return run


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--games",type=int,default=1024)
    parser.add_argument("--batch",type=int,default=16)
    parser.add_argument("--turns",type=int,default=60)
    parser.add_argument("--seed",type=int,default=secrets.randbelow(1_000_000))
    parser.add_argument("--resume",type=Path)
    args=parser.parse_args()
    try:
        train(args.games,args.batch,args.turns,args.seed,args.resume or latest_source())
    except ValueError as exc:
        parser.error(str(exc))


if __name__=="__main__":
    main()
