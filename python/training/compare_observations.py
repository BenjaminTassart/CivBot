"""Expérience appariée sur les observations, sans sélection sur les cartes de test."""
import argparse
import csv
import hashlib
from io import BytesIO
from pathlib import Path

import torch
from sb3_contrib import MaskablePPO
from stable_baselines3.common.vec_env import DummyVecEnv

from env.bassin_v2 import BasinV2Env
from env.civ6_env import EMPIRE_ITEMS
from env.economic_score import OBJECTIVE
from env.observations import V1, V2
from training.benchmark import PROFILE, episode, export, statistics
from training.eco import Batch
from training.strategy import empire_model, observation_version, transfer_policy


TURNS, BATCH = 60, 16
TRAIN_SEED, TEST_SEED = 731745, 20261231


def train(source, version, games, folder):
    env = DummyVecEnv([lambda: BasinV2Env(TURNS, {"economy": PROFILE}, version=version,
                                        manual_institutions=False)] * BATCH)
    try:
        # Mêmes poids de départ et optimiseur neuf dans les deux bras.
        model = empire_model(None, env, TURNS, TRAIN_SEED)
        transfer_policy(source, model)
        model.preferences = source.preferences.copy()
        for game in env.envs:
            # Reproduire le lot 4, antérieur aux règles par défaut de Bassin V2.
            game.driver.secondary = None
            game.driver.preferences = model.preferences
        model.batch_size = BATCH*TURNS
        model.set_random_seed(TRAIN_SEED)
        path = folder / f"entrainement_{version}.csv"
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(Batch.columns)
            callback = Batch(writer)
            for n in range(0, games, BATCH):
                model.learn(BATCH*TURNS, reset_num_timesteps=False, callback=callback)
                print(f"{version} | {n+BATCH}/{games} parties d'entraînement", flush=True)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            worlds = [int(r["graine_monde"]) for r in csv.DictReader(stream, delimiter=";")]
        if len(worlds) != games or model.num_timesteps-source.num_timesteps != games*TURNS:
            raise RuntimeError("Budget d'entraînement incorrect")
        model.baselines = source.baselines.copy() if getattr(source, "objective", None) == OBJECTIVE else {}
        model.save(folder / f"ppo_{version}.zip")
        return model, worlds
    finally:
        env.close()


def evaluation(before, after, games, training_worlds):
    rows = []
    for seed in range(TEST_SEED, TEST_SEED+games):
        row = dict(graine=seed)
        # Les témoins indépendants de PPO ne sont joués qu'une seule fois par carte.
        for name, policy, model in (("hasard", "hasard", None), ("regles", "regles", None),
                                    ("ppo_v1", "ppo", before), ("ppo_v2", "ppo", after)):
            world, score = episode(policy, model, seed, TURNS)
            if world != row.setdefault("graine_monde", world) or world in training_worlds:
                raise RuntimeError(f"Départ non apparié ou déjà vu à l'entraînement : {seed}")
            row[name] = score
        for a, b in (("regles", "hasard"), ("ppo_v1", "hasard"), ("ppo_v1", "regles"),
                     ("ppo_v2", "hasard"), ("ppo_v2", "regles"), ("ppo_v2", "ppo_v1")):
            row[f"{a}_moins_{b}"] = row[a] - row[b]
        rows.append(row)
        if len(rows) % 16 == 0:
            print(f"Test | {len(rows)}/{games} cartes", flush=True)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True, help="Champion PPO du lot 3")
    parser.add_argument("--output", type=Path, required=True, help="Nouveau dossier pour les modèles et les CSV")
    parser.add_argument("--games", type=int, default=256, help="Parties par modèle, multiple de 16")
    parser.add_argument("--test-games", type=int, default=128)
    args = parser.parse_args(argv)
    if args.games < BATCH or args.games % BATCH or args.test_games < 2:
        parser.error("Budget attendu par lots de 16 et au moins deux cartes de test")
    if args.output.exists():
        parser.error("Dossier existant. Choisir un nouveau dossier pour conserver les résultats.")
    torch.set_num_threads(1)
    archive = args.model.read_bytes()
    source = MaskablePPO.load(BytesIO(archive), device="cpu")
    if observation_version(source) != V1 or tuple(source.items) != EMPIRE_ITEMS:
        parser.error("Un modèle de l'empire au format v1 est nécessaire")
    args.output.mkdir(parents=True)
    before, worlds = train(source, V1, args.games, args.output)
    after, others = train(source, V2, args.games, args.output)
    if worlds != others:
        raise RuntimeError("Cartes d'entraînement différentes entre les deux formats")
    rows = evaluation(before, after, args.test_games, set(worlds))
    stats = statistics(rows, TEST_SEED, list(rows[0])[2:])
    for stat in stats:
        stat.update(cartes=len(rows), tours=TURNS, graine_test=TEST_SEED, profil=PROFILE,
                    objectif=OBJECTIVE, graine_entrainement=TRAIN_SEED, lots=args.games//BATCH,
                    taille_lot=BATCH, pas_par_modele=args.games*TURNS, pas_initiaux=source.num_timesteps,
                    source_sha256=hashlib.sha256(archive).hexdigest())
        print(f"{stat['mesure']} {stat['moyenne']:.3f} IC 95 % [{stat['ic95_bas']:.3f}, {stat['ic95_haut']:.3f}]")
    export(args.output/"cartes.csv", rows)
    export(args.output/"resume.csv", stats)


if __name__ == "__main__":
    main()
