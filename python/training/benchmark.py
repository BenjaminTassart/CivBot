"""Comparer trois stratégies sur les mêmes départs de Bassin V2, sans entraînement."""
import argparse
import csv
import hashlib
from io import BytesIO
from pathlib import Path

import numpy as np
import torch
from sb3_contrib import MaskablePPO

from env.bassin_v2 import BasinV2Env
from env.civ6_env import EMPIRE_ITEMS
from env.economic_score import OBJECTIVE
from env.observations import V2
from training.strategy import observation_version


POLICIES = ("hasard", "regles", "ppo")
PAIRS = (("regles", "hasard"), ("ppo", "hasard"), ("ppo", "regles"))
PROFILE = 6
RESEARCH = {
    "TECH": ("TECH_POTTERY", "TECH_MINING", "TECH_WRITING", "TECH_CURRENCY",
             "TECH_ANIMAL_HUSBANDRY", "TECH_IRRIGATION", "TECH_APPRENTICESHIP"),
    "CIVIC": ("CIVIC_CODE_OF_LAWS", "CIVIC_FOREIGN_TRADE", "CIVIC_EARLY_EMPIRE",
              "CIVIC_CRAFTSMANSHIP", "CIVIC_STATE_WORKFORCE", "CIVIC_POLITICAL_PHILOSOPHY"),
}


def first_legal(labels, priorities):
    return next((labels.index(item) for item in priorities if item in labels), 0)


def production(labels, turn, cities):
    """Expansion en début de partie, puis commerce, science et production."""
    expansion = ("UNIT_SETTLER",) if turn <= 38 and cities < 6 else ()
    return first_legal(labels, expansion + (
        "UNIT_TRADER", "BUILDING_GRANARY", "UNIT_BUILDER", "DISTRICT_CAMPUS",
        "BUILDING_LIBRARY", "DISTRICT_COMMERCIAL_HUB", "BUILDING_MARKET",
        "DISTRICT_INDUSTRIAL_ZONE", "BUILDING_WORKSHOP", "BUILDING_UNIVERSITY",
        "BUILDING_WATER_MILL", "DISTRICT_THEATER", "BUILDING_AMPHITHEATER"))


def manual_choice(world, group, labels, priors):
    if group.startswith("CITY_"):
        return production(labels, world.turn, len(world.towns))
    if group in RESEARCH:
        return first_legal(labels, RESEARCH[group])
    if group.startswith("SLOT_ECONOMIC_"):
        card = {"SLOT_ECONOMIC_EXPAND": "POLICY_COLONIZATION",
                "SLOT_ECONOMIC_WORK": "POLICY_ILKUM"}.get(group)
        return first_legal(labels, (card, "POLICY_URBAN_PLANNING"))
    # Sites, routes, achats et aménagements : meilleur indice fourni par Bassin.
    return int(np.argmax(priors))


def episode(policy, model, seed, turns, *, secondary=None):
    version = observation_version(model) if policy == "ppo" else V2
    env = BasinV2Env(turns, profile={"economy": PROFILE}, version=version)
    world = env.driver
    try:
        if policy == "hasard":
            rng = np.random.default_rng(seed)
            world.choose = lambda group, labels, priors: int(world.rng.integers(len(labels)))
        elif policy == "regles":
            world.choose = lambda group, labels, priors: manual_choice(world, group, labels, priors)
        else:
            world.preferences = model.preferences
            world.secondary = secondary
            torch.manual_seed(seed)
        obs, _ = env.reset(seed=seed)
        score = 0.
        for turn in range(1, turns+1):
            mask = env.action_masks()
            if policy == "ppo":
                action, _ = model.predict(obs, action_masks=mask, deterministic=False)
            else:
                legal = np.flatnonzero(mask)
                if policy == "hasard":
                    action = rng.choice(legal)
                else:
                    labels = [EMPIRE_ITEMS[i] for i in legal]
                    action = legal[production(labels, turn, env.empire["villes"])]
            obs, reward, done, truncated, info = env.step(action)
            if truncated or done != (turn == turns) or not np.isfinite(reward):
                raise RuntimeError(f"Partie invalide pour {policy}, graine {seed}, tour {turn}")
            score += reward
        return info["world_seed"], score
    finally:
        # Les deux stratégies témoins capturent le monde dans leur fonction de choix.
        if policy != "ppo":
            del world.choose
        env.close()


def compare(model, seed, games, turns):
    rows = []
    with torch.random.fork_rng(devices=[]):
        for current in range(seed, seed+games):
            row = {"graine": current}
            for policy in POLICIES:
                world, score = episode(policy, model, current, turns)
                if row.setdefault("graine_monde", world) != world:
                    raise RuntimeError(f"Cartes différentes pour la graine {current}")
                row[policy] = score
            for left, right in PAIRS:
                row[f"{left}_moins_{right}"] = row[left] - row[right]
            rows.append(row)
            if len(rows) % 16 == 0:
                print(f"{len(rows)}/{games} cartes terminées", flush=True)
    return rows


def statistics(rows, seed, columns=None):
    """IC percentile à 95 % par bootstrap de cartes entières, appariement conservé."""
    if columns is None:
        columns = [*POLICIES, *(f"{a}_moins_{b}" for a, b in PAIRS)]
    values = np.array([[row[k] for k in columns] for row in rows])
    rng = np.random.default_rng(seed)
    means = values.mean(axis=0)
    samples = np.empty((10_000, len(columns)))
    for batch in np.array_split(samples, 100):
        indices = rng.integers(len(rows), size=(len(batch), len(rows)))
        batch[:] = values[indices].mean(axis=1)
    low, high = np.percentile(samples, (2.5, 97.5), axis=0)
    return [dict(mesure=k, moyenne=m, ic95_bas=l, ic95_haut=h)
            for k, m, l, h in zip(columns, means, low, high)]


def export(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=Path("checkpoints/bassin_v2/champion.zip"),
                        help="Archive PPO de l'empire à évaluer")
    parser.add_argument("--seed", type=int, default=42, help="Première graine de partie")
    parser.add_argument("--games", type=int, default=128, help="Nombre de cartes appariées")
    parser.add_argument("--turns", type=int, default=60, help="Nombre de tours par partie")
    parser.add_argument("--csv", type=Path, default=Path("comparaison_bassin_v2.csv"),
                        help="Scores par carte, accompagnés d'un fichier _resume.csv")
    args = parser.parse_args(argv)
    if args.games < 2 or args.turns < 2 or not 0 <= args.seed <= 2**32-args.games:
        parser.error("Prévoir au moins deux cartes, deux tours et des graines entre 0 et 2^32-1.")
    if not args.model.is_file():
        parser.error(f"Modèle introuvable : {args.model}. Indiquer une archive avec --model.")
    summary = args.csv.with_name(args.csv.stem + "_resume.csv")
    if args.csv.exists() or summary.exists():
        parser.error("Un CSV de sortie existe déjà. Choisir un autre nom avec --csv.")
    torch.set_num_threads(1)
    archive = args.model.read_bytes()
    model = MaskablePPO.load(BytesIO(archive), device="cpu")
    if tuple(getattr(model, "items", ())) != EMPIRE_ITEMS:
        parser.error("Catalogue incompatible. Utiliser un modèle de l'empire.")
    version = observation_version(model)
    digest = hashlib.sha256(archive).hexdigest()
    print(f"Bassin V2 | Continents {PROFILE} | {OBJECTIVE} | {args.games} cartes × {args.turns} tours "
          f"| graine {args.seed} | PPO {args.model} | observations {version}", flush=True)
    rows = compare(model, args.seed, args.games, args.turns)
    stats = statistics(rows, args.seed)
    for stat in stats:
        label = stat["mesure"].replace("_moins_", " - ").replace("regles", "règles").replace("ppo", "PPO")
        print(f"{label:18} {stat['moyenne']:8.3f}   IC 95 % [{stat['ic95_bas']:.3f}, {stat['ic95_haut']:.3f}]")
        stat.update(cartes=args.games, tours=args.turns, graine=args.seed, profil=PROFILE,
                    objectif=OBJECTIVE, modele=args.model.name, sha256=digest, observations=version)
    args.csv.parent.mkdir(parents=True, exist_ok=True)
    export(args.csv, rows)
    export(summary, stats)
    print(f"Résultats : {args.csv} et {summary}")


if __name__ == "__main__":
    main()
