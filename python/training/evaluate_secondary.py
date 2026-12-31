"""Réglage puis test unique de la V1. Aucune sélection à partir des courbes."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

import torch

from training.benchmark import episode, export, statistics
from training.secondary import FORMAT, Choice, network
from training.train_secondary import BATCH, LOTS, SEEDS, SOURCE_HASH, TURNS, capital


TUNING = range(29_000_000, 29_000_128)
TEST = range(30_000_000, 30_000_128)
SCALES = (1., .5, 2.)  # Ordre de départage fixé avant le réglage
CONTROLS = ("actuel", "argmax", "regles")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter=";"))


def register(worlds, rows, expected):
    if [int(r["graine"]) for r in rows] != list(expected):
        raise ValueError("Graines absentes, inattendues ou désordonnées")
    for row in rows:
        world = int(row["graine_monde"])
        if world in worlds:
            raise ValueError(f"Carte déjà utilisée : {world}")
        worlds.add(world)


def previous_worlds(root):
    worlds = set()
    register(worlds, read_csv(root.parent/"lot5_diagnostic.csv"), range(20261231, 20261359))
    for seed, start in SEEDS.items():
        register(worlds, read_csv(root/f"parties_{seed}.csv"), range(start, start+BATCH*LOTS))
    return worlds


def load_network(root, seed):
    data = torch.load(root/f"final_{seed}.pt", map_location="cpu", weights_only=True)
    if (data["version"], data["seed"], data["updates"], data["source"]) != (
            FORMAT, seed, LOTS, SOURCE_HASH):
        raise ValueError("Archive secondaire incompatible ou entraînement incomplet")
    model = network()
    model.load_state_dict(data["state"])
    if not all(torch.isfinite(p).all() for p in model.parameters()):
        raise ValueError("Poids secondaires non finis")
    return model.eval().requires_grad_(False)


def key(seed, scale):
    return f"v1_{seed}_x{scale:g}"


def tuning_scores(rows):
    return {scale: mean(float(row[key(s, scale)]) for row in rows for s in SEEDS)
            for scale in SCALES}


def manifest(root, rows):
    scores = tuning_scores(rows)
    paths = [root/f"final_{s}.pt" for s in SEEDS] + [root/"reglage.csv"]
    return dict(version=FORMAT, ppo=SOURCE_HASH, coefficient=max(scores, key=scores.get),
                moyennes={str(k): v for k, v in scores.items()},
                sha256={p.name: sha256(p.read_bytes()).hexdigest() for p in paths})


def frozen(root):
    record = json.loads((root/"fige.json").read_text(encoding="utf-8"))
    record.pop("date_utc")
    rows = read_csv(root/"reglage.csv")
    if record != manifest(root, rows):
        raise ValueError("Le réglage ou les modèles ont changé depuis le gel")
    return record["coefficient"], rows


def variants(root, scale):
    models = {s: load_network(root, s) for s in SEEDS}
    if scale is None:
        return {key(s, k): Choice("v1", model, k)
                for s, model in models.items() for k in SCALES}
    return dict(actuel=None, argmax=Choice("argmax"), regles=Choice("regles"),
                **{f"v1_{s}": Choice("v1", model, scale) for s, model in models.items()})


@torch.inference_mode()
def block(root, seeds, scale):
    ppo = capital()
    methods = variants(root, scale)
    rows = []
    for seed in seeds:
        row = dict(graine=seed)
        for name, choice in methods.items():
            world, score = episode("ppo", ppo, seed, TURNS, secondary=choice)
            if row.setdefault("graine_monde", world) != world:
                raise RuntimeError(f"Cartes non appariées pour {seed}")
            row[name] = score
        rows.append(row)
    return rows


def measure(root, seeds, scale, workers, path, worlds):
    # Création exclusive avant la première simulation. Ne jamais rejouer un test entamé.
    with path.open("x", encoding="utf-8-sig", newline="") as stream, \
         ProcessPoolExecutor(max_workers=workers) as pool:
        blocks = [seeds[i:i+8] for i in range(0, len(seeds), 8)]
        jobs = [pool.submit(block, root, chunk, scale) for chunk in blocks]
        rows = []
        for chunk, job in zip(blocks, jobs):
            batch = job.result()
            register(worlds, batch, chunk)
            if not rows:
                writer = csv.DictWriter(stream, fieldnames=list(batch[0]), delimiter=";")
                writer.writeheader()
            writer.writerows(batch)
            stream.flush()
            rows.extend(batch)
            print(f"{path.name} : {len(rows)}/{len(seeds)} cartes", flush=True)
    return rows


def tune(root, workers):
    worlds = previous_worlds(root)
    rows = measure(root, TUNING, None, workers, root/"reglage.csv", worlds)
    record = manifest(root, rows)
    record["date_utc"] = datetime.now(timezone.utc).isoformat()
    with (root/"fige.json").open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2)
    print("Réglage figé", record)


def paired(rows):
    """Les trois graines partagent les mêmes cartes. Une ligne par carte au bootstrap."""
    output = []
    for raw in rows:
        row = {k: float(v) for k, v in raw.items() if k not in ("graine", "graine_monde")}
        row["v1"] = mean(row[f"v1_{seed}"] for seed in SEEDS)
        for name in ["v1", *(f"v1_{s}" for s in SEEDS)]:
            for control in CONTROLS:
                row[f"{name}_moins_{control}"] = row[name] - row[control]
        output.append(row)
    return statistics(output, TEST.start, list(output[0]))


def final_test(root, workers):
    scale, tuning = frozen(root)
    worlds = previous_worlds(root)
    register(worlds, tuning, TUNING)
    rows = measure(root, TEST, scale, workers, root/"test.csv", worlds)
    summary = paired(rows)
    export(root/"test_resume.csv", summary)
    for row in summary:
        print(row["mesure"], row["moyenne"], row["ic95_bas"], row["ic95_haut"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["reglage", "test"])
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    action = tune if args.phase == "reglage" else final_test
    action(args.root, args.workers)


if __name__ == "__main__":
    main()
