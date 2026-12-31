"""Collecte de parties indépendantes sur le préréglage BOT, champion figé."""
import argparse
import json
from pathlib import Path
import shutil
import time

import torch

from bridge.launch import menu
from bridge.live import LiveGame
from bridge.replay import Replay, IDENTITY
from env.civ6_env import EMPIRE_ITEMS
from training.hybrid import ROOT,RealSeries,store_json


def leave(seeds,last):
    game=LiveGame(EMPIRE_ITEMS)
    try:
        game._connect()
        if menu(game,game.context,IDENTITY)!=f"{last}|{seeds}":
            raise RuntimeError("Partie différente, retour au menu refusé")
        try:
            menu(game,game.context,'Events.ExitToMainMenu(); return "MENU"')
        except (ConnectionError,TimeoutError):
            pass
    finally:
        game.close()
    for _ in range(90):
        time.sleep(2)
        try:
            contexts=game.contexts()
            if game.find_context(contexts,"MainMenu") is not None and game.find_context(contexts,"InGame") is None:
                return
        except OSError:
            pass
        finally:
            game.close()
    raise TimeoutError("Retour au menu non confirmé")


def collect(folder,count,retry=None):
    torch.set_num_threads(1)
    folder.mkdir(exist_ok=True,parents=True)
    path=folder/"cartes.json"
    frozen=folder/"modele.zip"
    rows=json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    if not frozen.exists():
        if rows:
            raise RuntimeError("Modèle de la série manquant")
        shutil.copyfile(ROOT/"champion.zip",frozen)
    pending=folder/"depart.json"
    class Start(Replay):
        def prepare(self,game,attempt):
            super().prepare(game,attempt)
            seed=self.seeds.split("|")[0]
            if any(row["map"]==seed for row in rows):
                raise RuntimeError("Carte déjà utilisée")
            store_json(pending,dict(seeds=self.seeds,save=self.path.name,signature=self.saved,number=len(rows)+1))
            print("Départ vérifié",self.seeds,flush=True)
    while len(rows)<count:
        i=len(rows)+1
        series=RealSeries()
        series.replay=Start()
        if retry is not None:
            state=json.loads(pending.read_text(encoding="utf-8"))
            if state["number"]!=i:
                raise RuntimeError("Reprise incompatible")
            r=series.replay=Start(name=state["save"])
            r.seeds=state["seeds"]
            r.saved=tuple(state["signature"])
            if r.signature()!=r.saved:
                raise RuntimeError("Sauvegarde modifiée")
            series.attempt=1
            series.last_turn=retry or None
            retry=None
        print(f"Carte {i}/{count}",flush=True)
        result=series.play(frozen,731700+i,"diversité")
        r=series.replay
        result.update(map=r.seeds.split("|")[0],identity=r.seeds,save=r.path.name,last=series.last_turn)
        rows.append(result)
        store_json(path,rows)
        print(f"Carte validée {i}/{count} | score {result['score']:.3f}",flush=True)
        leave(r.seeds,series.last_turn)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--folder",type=Path,required=True)
    parser.add_argument("--count",type=int,default=20)
    parser.add_argument("--retry",type=int,help="Tour actif à vérifier avant reprise, 0 depuis le menu")
    args=parser.parse_args()
    collect(args.folder,args.count,args.retry)
