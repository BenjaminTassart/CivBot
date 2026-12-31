"""Entraînement hors ligne sur des mondes Continents indépendants."""
import argparse
import hashlib
import json
import secrets
import torch

from env.bassin_v2 import BasinV2Env
from training.calibrate import calibrate
from training.hybrid import ROOT,STEPS,source_path,store_json
from training.strategy import empire_model
from training.eco import train
from training.atlas import export


def identity(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path else None


def sources(folder,champion):
    candidate=folder/"candidat.zip"
    reference=candidate if candidate.is_file() else champion
    state=folder/"progression.json"
    if reference and state.is_file():
        record=json.loads(state.read_text(encoding="utf-8"))
        if record.get("poursuivre") and record["reference"]==identity(reference):
            trial=folder/record["lot"]/"transfert.zip"
            if trial.is_file() and identity(trial)==record["modele"]:
                return trial,reference
    return reference,reference


def session(folder,champion,params,seed,games,batch):
    source,reference=sources(folder,champion)
    archive=train(games,batch,STEPS,seed,source,folder,profile=params,incumbent=reference)
    report=json.loads((archive/"bilan.json").read_text(encoding="utf-8"))
    trial=archive/"transfert.zip"
    promoted=report["retenu"]
    pursue=bool(reference and not promoted and report["best_at"] and report["delta"]>0)
    store_json(folder/"progression.json",dict(lot=archive.name,poursuivre=pursue,
               reference=identity(trial if promoted else archive/"reference.zip" if reference else None),
               modele=identity(trial)))
    decision="nouveau modèle validé" if promoted else (
        "piste à poursuivre au prochain lot" if pursue else "retour au modèle de référence")
    print(f"Gain {report['delta']:+.3f} ± {report['margin95']:.3f} | {decision}",flush=True)
    return archive


def run(seed,games=256,batch=16):
    torch.set_num_threads(1)
    folder=ROOT/"continents"
    folder.mkdir(exist_ok=True,parents=True)
    source=source_path(ROOT)
    print(f"Reprise prévue depuis {sources(folder,source)[0]} | calibrage depuis {source}",flush=True)
    profile_path=ROOT/"calibrage.json"
    previous=json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.exists() else None
    model=empire_model(source,BasinV2Env(),STEPS,seed,frozen=True)
    print("Comparaison des départs de Continents aux rapports BOT…",flush=True)
    result=calibrate(model,previous=previous)
    store_json(folder/"controle.json",result)
    params=result.get("rejected_profile",result)
    if params.get("economy")!=6:
        params={"economy":6}
    if result.get("changed") and result.get("control_maps") and not (ROOT/"en_cours.json").exists():
        if previous:
            store_json(folder/"profil_precedent.json",previous)
        store_json(profile_path,result)
    archive=session(folder,source,params,seed,games,batch)
    store_json(archive/"controle.json",result)
    export(archive)
    return archive


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games",type=int,default=256)
    parser.add_argument("--batch",type=int,default=16)
    parser.add_argument("--seed",type=int,default=secrets.randbelow(1_000_000))
    args=parser.parse_args()
    run(args.seed,args.games,args.batch)
