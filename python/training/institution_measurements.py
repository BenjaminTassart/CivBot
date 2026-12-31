"""Cartes appariées et traces de décisions pour l’expérience sur les institutions."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
from functools import lru_cache
import gzip
import json
from pathlib import Path

from training.benchmark import export, statistics
from training.evaluate_secondary import TEST, TUNING, previous_worlds, read_csv, register
from training.institution_protocol import freeze, frozen, recommend, speed
from training.institutions import COMBOS, FAMILIES, play, selection, variants
from training.train_secondary import capital


ROOT = Path("../resultats/institutions")
PHASES = {"diagnostic": range(31_000_000, 31_000_128),
          "selection": range(32_000_000, 32_000_128),
          "test": range(33_000_000, 33_000_256)}


def exclusions(root, phase):
    old = root.parent/"lot5_v1"
    worlds = previous_worlds(old)
    register(worlds, read_csv(old/"reglage.csv"), TUNING)
    register(worlds, read_csv(old/"test.csv"), TEST)
    prior_seeds = set()
    for folder in (root.parent, Path("checkpoints")):
        for path in folder.rglob("*.csv"):
            if root in path.parents:
                continue
            with path.open(encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream, delimiter=";"):
                    world = row.get("graine_monde") or row.get("monde")
                    if world:
                        worlds.add(int(world))
                    if row.get("graine"):
                        prior_seeds.add(int(row["graine"]))
    for previous, seeds in PHASES.items():
        if previous == phase:
            break
        register(worlds, read_csv(root/previous/"scores.csv"), seeds)
        prior_seeds.update(seeds)
    if prior_seeds.intersection(PHASES[phase]):
        raise ValueError("Graines déjà utilisées")
    return worlds


@lru_cache(maxsize=1)
def frozen_ppo():
    return capital()


def block(seeds, methods):
    model = frozen_ppo()
    return [[play(model, s, method) for method in methods] for s in seeds]


def count_fallbacks(counts, variant, events):
    for event in events:
        if event["motif"] in ("priorite", "repli"):
            counts[variant, event["famille"], event["motif"]] += 1


def fallback_table(counts, methods):
    rows = []
    for name in methods:
        if not name.startswith("regles_"):
            continue
        combo = name.split("_")[1]
        for family in [*combo, "ensemble"]:
            keys = combo if family == "ensemble" else [family]
            fallback = sum(counts[name, f, "repli"] for f in keys)
            total = fallback + sum(counts[name, f, "priorite"] for f in keys)
            rows.append(dict(variante=name, famille=FAMILIES.get(family, family),
                             replis=fallback, choix_regle=total,
                             part=fallback/total if total else ""))
    return rows


def summary(rows, combos, seed):
    sample = []
    for r in rows:
        scores = {k: float(r[k]) for k in ["reference"] + [
            f"{mode}_{c}" for c in combos for mode in ("regles", "argmax")]}
        for c in combos:
            for mode in ("regles", "argmax"):
                name = mode+"_"+c
                scores[name+"_moins_reference"] = scores[name] - scores["reference"]
            scores["regles_moins_argmax_"+c] = scores["regles_"+c] - scores["argmax_"+c]
        sample.append(scores)
    return statistics(sample, seed, list(sample[0]))


def measure(root, phase, workers):
    record = frozen(root, PHASES) if phase == "test" else None
    combo = record["combinaison"] if record else None
    seeds = PHASES[phase]
    methods = variants(combo)
    worlds = exclusions(root, phase)
    print(f"{phase} | {len(worlds)} mondes exclus | {len(methods)} variantes", flush=True)
    folder = root/phase
    # La création exclusive protège aussi un test partiellement écrit.
    folder.mkdir(parents=True, exist_ok=False)
    counts, rows = Counter(), []
    with (folder/"scores.csv").open("x", encoding="utf-8-sig", newline="") as scores, \
         (folder/"parties.csv").open("x", encoding="utf-8-sig", newline="") as games, \
         gzip.open(folder/"decisions.jsonl.gz", "xt", encoding="utf-8", compresslevel=5) as trace, \
         ProcessPoolExecutor(max_workers=workers) as pool:
        score_writer = csv.DictWriter(scores, ["graine", "graine_monde", *methods], delimiter=";")
        score_writer.writeheader()
        jobs = [pool.submit(block, seeds[i:i+4], methods) for i in range(0, len(seeds), 4)]
        for job in jobs:
            for batch in job.result():
                row = {"graine": seeds[len(rows)], "graine_monde": batch[0][0]["graine_monde"]}
                register(worlds, [row], [row["graine"]])
                for method, (result, events) in zip(methods, batch, strict=True):
                    if (result["variante"] != method or result["graine"] != row["graine"]
                            or result["graine_monde"] != row["graine_monde"]):
                        raise RuntimeError("Variantes non appariées")
                    if not rows and method == "reference":
                        writer = csv.DictWriter(games, list(result), delimiter=";")
                        writer.writeheader()
                    writer.writerow(result)
                    row[method] = result["score"]
                    count_fallbacks(counts, method, events)
                    trace.write(json.dumps(dict(graine=row["graine"], variante=method,
                                                decisions=events), separators=(",", ":"))+"\n")
                score_writer.writerow(row)
                rows.append(row)
            scores.flush()
            if len(rows) % 16 == 0:
                print(f"{phase} | {len(rows)}/{len(seeds)} cartes", flush=True)
    export(folder/"replis.csv", fallback_table(counts, methods))
    stats = summary(rows, [combo] if combo else COMBOS, seeds.start)
    export(folder/"resume.csv", stats)
    if phase == "selection":
        chosen, ranking = selection(rows)
        export(folder/"classement.csv", ranking)
        print("Combinaison retenue", chosen)
    if record:
        decision = recommend(stats, record)
        with (folder/"decision.json").open("x", encoding="utf-8") as stream:
            json.dump(dict(proposition=decision, activation=False, actions_illegales=0,
                           interruptions=0, mondes_distincts=len(worlds)), stream, indent=2)
        print("Proposition sans activation", decision)
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["diagnostic", "selection", "gel", "test"])
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.phase == "gel":
        speed(ROOT, PHASES["selection"])
        freeze(ROOT, PHASES)
        print("Protocole figé", frozen(ROOT, PHASES)["combinaison"])
    else:
        measure(ROOT, args.phase, args.workers)
