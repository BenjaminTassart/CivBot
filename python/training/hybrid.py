"""Campagne hybride. Les modèles testés dans le jeu ont leur propre répertoire."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import secrets
import shutil
import statistics

import torch

from bridge.journal import Journal
from bridge.launch import launch
from bridge.replay import Replay
from env.bassin_v2 import BasinV2Env
from env.civ6_env import Civ6Env
from env.economic_score import OBJECTIVE
from training.calibrate import calibrate
from training.eco import train, save
from training.report import Report, scores as report_scores
from training.strategy import empire_model

ROOT=Path("checkpoints/bassin_v2")
STEPS=60


def store_json(path, data):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8")
    tmp.replace(path)


def source_path(root):
    champion=root/"champion.zip"
    if champion.is_file():
        return champion
    for folder in ("checkpoints/live/empire","checkpoints/live"):
        path=max((p for p in Path(folder).glob("civbot_*.zip") if not p.name.endswith(".tmp.zip")),default=None)
        if path:
            return path
    fallback=Path("checkpoints/simulation/capital_v1.zip")
    return fallback if fallback.is_file() else None


class RealSeries:
    """Une seule carte et une nouvelle connexion vérifiée pour chaque essai."""
    def __init__(self):
        self.replay=Replay()
        self.last_turn=None
        self.attempt=0
        self.previous_objective=OBJECTIVE
        self.allow_investments=True

    def play(self,path,seed,role,output=None):
        env=Civ6Env(empire=True,horizon=STEPS)
        game=env.driver
        game.economy=self.allow_investments
        game.preset=True
        self.attempt+=1
        journal=Journal("Solo, préréglage BOT | Bassin V2",STEPS)
        game.journal=journal
        title=f"Essai {self.attempt} | sauvegarde {self.replay.path.name} | {role}"
        journal.write(title)
        print(title,flush=True)
        try:
            model=empire_model(path,env,STEPS,seed,frozen=output is None,upgrade=output is not None)
            model.set_random_seed(seed)
            game.configure_strategy(model.preferences,seed)
            journal.write(f"Modèle de départ {path} | graine IA {seed}")
            cold=self.attempt>1 and self.last_turn is None
            if self.attempt>1 and not cold:
                if game.command("check")!="OK":
                    raise RuntimeError("Partie précédente inaccessible")
                self.replay.reload(game,self.last_turn)
                game.close()
            launch(game,reloading=self.attempt>1 and not cold,restore=self.replay.restore_start,
                   saved=self.replay if cold else None)
            if game.command("check")!="OK":
                raise RuntimeError("FireTuner indisponible")
            self.replay.prepare(game,self.attempt)
            report=Report(journal,STEPS)
            if output is None:
                report.evaluate(env,model,seed)
            else:
                model.learn(STEPS,reset_num_timesteps=False,callback=report)
            if journal.turns!=STEPS:
                raise RuntimeError("Essai incomplet")
            if output is not None:
                save(model,output)
            self.last_turn=journal.last["turn"]
            return dict(role=role,seed=seed,score=report.score,objective=OBJECTIVE,report=report.path.name,
                        model=str(path),empire=journal.last["empire"])
        except BaseException as exc:
            journal.write(f"Interruption {type(exc).__name__} {exc}")
            raise
        finally:
            env.close()
            journal.summary()


def contest(series,reference,challenger,seed,pairs,folder):
    """Les deux politiques sont figées sur les mêmes graines. Alterner l'ordre."""
    path_results=folder/"essais.json"
    previous=json.loads(path_results.read_text(encoding="utf-8")) if path_results.exists() else []
    if len(previous)>2*pairs:
        raise ValueError("Nombre d'essais incohérent")
    trials=[]
    differences=[]
    for i in range(pairs):
        scores={}
        candidates=[("reference",reference),("candidat",challenger)]
        for role,path in (candidates if i%2==0 else reversed(candidates)):
            if len(trials)<len(previous):
                result=previous[len(trials)]
                if (result["role"],result["seed"],result["model"])!=(role,seed+i,str(path)):
                    raise ValueError("Essai enregistré incompatible avec cette comparaison")
                if result.get("objective", series.previous_objective) != OBJECTIVE:
                    if not result.get("report"):
                        raise ValueError("Rapport manquant pour réévaluer un ancien essai hybride")
                    report=Path("logs/parties")/result["report"]
                    result=dict(result,score=sum(report_scores(report,STEPS,rescore=True)),
                                objective=OBJECTIVE)
            else:
                print(f"Validation {len(trials)+1}/{2*pairs} | {role} | graine {seed+i}",flush=True)
                result=series.play(path,seed+i,role)
            trials.append(result)
            scores[role]=result["score"]
            if len(trials)>len(previous):
                store_json(path_results,trials)
        differences.append(scores["candidat"]-scores["reference"])
    delta=statistics.mean(differences)
    wins=sum(d>0 for d in differences)
    return dict(objective=OBJECTIVE,differences=differences,delta=delta,wins=wins,
                retained=delta>0 and wins>pairs/2)


def restore_series(series,root,state):
    run=root/state["run"]
    if run.resolve().parent!=root.resolve():
        raise ValueError("Dossier de cycle invalide")
    replay=Replay(name=state["save"])
    replay.saved=tuple(state["signature"])
    replay.seeds=state["seeds"]
    if replay.signature()!=replay.saved:
        raise RuntimeError("Sauvegarde du tour 1 modifiée")
    for file in ("reference.zip","apres_jeu.zip","apprentissage.json"):
        if not (run/file).is_file():
            raise RuntimeError(f"Fichier manquant pour la reprise : {file}")
    completed=run/"essais.json"
    trials=json.loads(completed.read_text(encoding="utf-8")) if completed.exists() else []
    series.replay=replay
    series.attempt=state["start"]+len(trials)
    # Les anciens cycles indiquaient le barème dans en_cours.json seulement.
    series.previous_objective=state.get("objective","legacy")
    # Conserver les mêmes choix d'achat entre les deux membres d'une paire.
    series.allow_investments=series.previous_objective == OBJECTIVE
    print(f"Reprise {run.name} | apprentissage terminé | {len(trials)}/{2*state['pairs']} validations terminées",flush=True)
    return run


def campaign(games=256,batch=16,cycles=1,pairs=3,seed=42,offline=False,root=ROOT,source=None,continue_cycle=False):
    if cycles<0 or pairs<2 or games<batch or batch<1 or games%batch or not 0<=seed<2**31:
        raise ValueError("Vérifier le nombre de cycles, les paires (minimum 2), les lots et la graine")
    torch.set_num_threads(1)
    root.mkdir(exist_ok=True,parents=True)
    profile_path=root/"calibrage.json"
    previous=json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.exists() else None
    # Un candidat hors jeu peut amorcer la première campagne, jamais remplacer
    # la référence à laquelle il doit être comparé.
    bootstrap=(source is None and (root/"candidat.zip").is_file()
               and (offline or not (root/"champion.zip").exists()))
    source=source or source_path(root)
    series=None if offline else RealSeries()
    cycle=0
    pending=root/"en_cours.json"
    if continue_cycle and pending.exists() and not offline:
        state=json.loads(pending.read_text(encoding="utf-8"))
        run=restore_series(series,root,state)
        seed=state["seed"]
        pairs=state["pairs"]
        profile=json.loads((run/"calibrage.json").read_text(encoding="utf-8"))
        source,previous=finish_cycle(series,run,seed,pairs,state["passed"],profile)
        series.allow_investments=True
        pending.unlink()
        cycle=1
        bootstrap=False
        if cycles==1:
            return run
    while True:
        cycle+=1
        current=(seed+(cycle-1)*1009)%(2**31)
        print(f"Cycle {cycle} | référence {source}",flush=True)
        base=empire_model(source,BasinV2Env(),STEPS,current,frozen=True)
        profile=calibrate(base,previous=previous)
        store_json(profile_path,profile)
        simulation_source=root/"candidat.zip" if bootstrap else source
        run=train(games,batch,STEPS,current,simulation_source,root,
                  profile=dict(profile,objective=OBJECTIVE))
        if offline:
            return run
        save(base,run/"reference.zip")
        outcome=json.loads((run/"bilan.json").read_text(encoding="utf-8"))
        passed=outcome["best_at"]>0 and outcome["delta"]>outcome["margin95"]
        # Si la simulation est décevante, revenir au dernier candidat validé
        # hors jeu pour l'amorçage ou à la référence pour les cycles suivants.
        initial=run/("transfert.zip" if passed else "reference.zip")
        if bootstrap and not passed:
            initial=simulation_source
        bootstrap=False
        challenger=run/"apres_jeu.zip"
        learning=series.play(initial,current,"apprentissage",challenger)
        store_json(run/"apprentissage.json",learning)
        if continue_cycle:
            replay=series.replay
            store_json(pending,dict(run=run.name,seed=current,pairs=pairs,passed=passed,objective=OBJECTIVE,
                       start=series.attempt,save=replay.path.name,signature=replay.saved,seeds=replay.seeds))
        source,previous=finish_cycle(series,run,current,pairs,passed,profile)
        if continue_cycle:
            pending.unlink()
        if cycles and cycle>=cycles:
            return run



def finish_cycle(series,run,current,pairs,passed,profile):
    root=run.parent
    profile_path=root/"calibrage.json"
    challenger=run/"apres_jeu.zip"
    result=contest(series,run/"reference.zip",challenger,current+100,pairs,run)
    result.update(simulation_accepted=passed,save=series.replay.path.name)
    store_json(run/"decision.json",result)
    winner=challenger if result["retained"] else run/"reference.zip"
    tmp=run/"champion.tmp.zip"
    shutil.copyfile(winner,tmp)
    tmp.replace(root/"champion.zip")
    source=root/"champion.zip"
    print(f"Écart moyen en jeu {result['delta']:+.3f} | version retenue {winner.name}",flush=True)
    # Recalibrer dès la fin du cycle, même si on ne relance pas immédiatement.
    updated=empire_model(source,BasinV2Env(),STEPS,current,frozen=True)
    previous=calibrate(updated,previous=profile)
    store_json(run/"calibrage_apres.json",previous)
    store_json(profile_path,previous)
    return source,previous


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--offline",action="store_true",help="Calibrage et simulation seulement")
    parser.add_argument("--games",type=int,default=256)
    parser.add_argument("--batch",type=int,default=16)
    parser.add_argument("--cycles",type=int,default=1,help="0 pour boucler")
    parser.add_argument("--pairs",type=int,default=3)
    parser.add_argument("--seed",type=int,default=secrets.randbelow(1_000_000))
    parser.add_argument("--resume",type=Path)
    parser.add_argument("--continue-cycle",action="store_true",help="Reprendre les validations interrompues")
    args=parser.parse_args()
    try:
        campaign(args.games,args.batch,args.cycles,args.pairs,args.seed,args.offline,source=args.resume,
                 continue_cycle=args.continue_cycle)
    except KeyboardInterrupt:
        print("Boucle interrompue. Les parties terminées sont conservées.")
    except (OSError,ValueError,RuntimeError) as exc:
        raise SystemExit(f"Arrêt de la campagne : {exc}") from None


if __name__=="__main__":
    main()
