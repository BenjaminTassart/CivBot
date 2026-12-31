"""Gel et décision statistique pour les institutions. Aucune activation automatique."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

import torch
from stable_baselines3.common.vec_env import DummyVecEnv
from time import perf_counter

from training.benchmark import PROFILE, export
from training.evaluate_secondary import read_csv
from training.institutions import PRIORITIES, StudyEnv, selection, variants
from training.train_secondary import BATCH, SOURCE, SOURCE_HASH, TURNS, capital, rollout


MIN_GAIN, MIN_SPEED = 1., .90
PLAN = Path("../PLAN_TECHNOLOGIES_DOGMES_CARTES.md")


def choose(rows):
    combo, _ = selection(rows)
    if not combo:
        raise ValueError("Aucune règle ne bat les deux témoins sur la sélection. Test fermé.")
    return combo


@torch.inference_mode()
def timed_pass(ppo, seeds, expected, method):
    torch.manual_seed(seeds[0])
    env = DummyVecEnv([lambda i=i: StudyEnv(ppo, seeds[i::BATCH], method) for i in range(BATCH)])
    try:
        start = perf_counter()
        obs = env.reset()
        for i in range(0, len(seeds), BATCH):
            obs, worlds, _ = rollout(ppo, env, obs)
            if worlds != expected[i:i+BATCH]:
                raise RuntimeError("Départs de chronométrage non appariés")
        return perf_counter()-start
    finally:
        env.close()


def speed(root, seeds):
    rows = read_csv(root/"selection"/"scores.csv")
    if [int(r["graine"]) for r in rows] != list(seeds):
        raise ValueError("Sélection incomplète")
    methods = variants(choose(rows))
    expected = [int(r["graine_monde"]) for r in rows]
    ppo = capital()
    for method in methods:
        timed_pass(ppo, seeds[:BATCH], expected[:BATCH], method)
    results = []
    # Chaque méthode occupe une fois chaque position dans l’ordre de passage.
    for i in range(3):
        for method in methods[i:]+methods[:i]:
            elapsed = timed_pass(ppo, seeds, expected, method)
            row = dict(passage=i+1, variante=method, secondes=elapsed, parties_min=60*len(seeds)/elapsed)
            results.append(row)
            print(row, flush=True)
    export(root/"debit.csv", results)


def rates(rows, combo):
    result = {}
    for method in variants(combo):
        times = [r for r in rows if r["variante"] == method]
        if sorted(int(r["passage"]) for r in times) != [1, 2, 3]:
            raise ValueError("Trois mesures requises par méthode")
        result[method] = median(float(r["parties_min"]) for r in times)
    return result


def digest(path):
    # Le contenu textuel est indépendant des fins de ligne de Git sous Windows.
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def protocol(root, phases):
    if sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_HASH:
        raise ValueError("PPO différent de celui du lot 4")
    combo = choose(read_csv(root/"selection"/"scores.csv"))
    files = [PLAN, root/"diagnostic"/"scores.csv", root/"selection"/"scores.csv", root/"debit.csv",
             Path("env/bassin_v2.py"), Path("env/bassin.py"), Path("env/manual.py"),
             Path("env/economic_score.py"), Path("training/benchmark.py"), Path("training/institutions.py"),
             Path("training/institution_measurements.py"), Path("training/institution_protocol.py")]
    return dict(combinaison=combo, methodes=variants(combo), priorites=PRIORITIES,
                ppo=SOURCE.as_posix(), ppo_sha256=SOURCE_HASH, profil=PROFILE, tours=TURNS,
                graines={k: [r.start, r.stop-1] for k, r in phases.items()},
                debit_median=rates(read_csv(root/"debit.csv"), combo), lot=BATCH,
                bootstrap=dict(cartes_appariees=10000, graine=phases["test"].start, niveau=.95),
                seuils=dict(gain_min=MIN_GAIN, ratio_debit_min=MIN_SPEED, borne_basse_exclusive=0,
                            illegales=0, interruptions=0),
                decision="Règles si seuils atteints et borne basse règles moins argmax > 0. "
                         "Si cette borne est <= 0 et que l’argmax atteint les seuils face à la "
                         "référence, proposer cet argmax. Sinon conserver la référence.",
                repli="Aucune priorité disponible parmi au moins deux options légales. "
                       "Dénominateur limité aux choix non forcés faits par la règle.",
                activation=False, sha256_lf={p.as_posix(): digest(p) for p in files})


def freeze(root, phases):
    if (root/"test").exists():
        raise FileExistsError("Test déjà ouvert")
    record = protocol(root, phases)
    record["date_utc"] = datetime.now(timezone.utc).isoformat()
    with (root/"fige.json").open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, ensure_ascii=False)


def frozen(root, phases):
    record = json.loads((root/"fige.json").read_text(encoding="utf-8"))
    record.pop("date_utc")
    if record != json.loads(json.dumps(protocol(root, phases))):
        raise ValueError("Protocole, modèle ou résultats modifiés après le gel")
    return record


def recommend(stats, record):
    # Toute action illégale ou interruption arrête la mesure avant cette étape.
    results = {r["mesure"]: r for r in stats}
    combo = record["combinaison"]
    speeds = record["debit_median"]

    def passes(method):
        key = method+"_"+combo
        gain = results[key+"_moins_reference"]
        return (gain["moyenne"] >= MIN_GAIN and gain["ic95_bas"] > 0
                and speeds[key] >= MIN_SPEED*speeds["reference"])

    if results["regles_moins_argmax_"+combo]["ic95_bas"] > 0:
        return "regles_"+combo if passes("regles") else "reference"
    return "argmax_"+combo if passes("argmax") else "reference"
