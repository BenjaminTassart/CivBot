"""Deux évaluations solo sur la même sauvegarde chargée manuellement. Aucun apprentissage."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import time
from zipfile import ZipFile, ZIP_DEFLATED

import torch

from bridge.journal import Journal
from bridge.observe import Observer, write_csv
from bridge.replay import start_identity
from env.civ6_env import Civ6Env
from training.report import Report
from training.strategy import empire_model


MODEL = Path("checkpoints/bassin_v2/champion.zip")
STEPS = 60
SEED = 42


def play(folder, fingerprint, expected=None):
    observed = expected is not None
    role = "observation" if observed else "temoin"
    journal = Journal("Diagnostic solo " + role, STEPS, folder / role)
    report = Report(journal, STEPS)
    env = Civ6Env(empire=True, horizon=STEPS)
    game = env.driver
    game.journal = journal
    game.economy = game.solo_online = game.require_turn_one = True
    game.trace = []
    start = time.monotonic()
    try:
        if hashlib.sha256(MODEL.read_bytes()).hexdigest() != fingerprint:
            raise RuntimeError("Le modèle a changé entre les passages.")
        model = empire_model(MODEL, env, STEPS, SEED, frozen=True)
        model.set_random_seed(SEED)
        game.configure_strategy(model.preferences, SEED)
        if game.command("check") != "OK":
            raise RuntimeError("Partie solo inaccessible")
        identity = start_identity(game)
        if observed and identity != expected:
            raise RuntimeError("Graines ou dirigeant différents. Recharger OBS01 au tour 1.")
        journal.write(f"OBS01 | {identity} | {MODEL} | SHA256 {fingerprint} | graine IA {SEED}")
        if observed:
            game.observer = Observer(folder / (journal.path.stem + ".jsonl"), "OBS01|" + identity, 2)
        report.evaluate(env, model, SEED)
        if journal.turns != STEPS:
            raise RuntimeError("Essai incomplet")
        return identity, report.path, game.trace
    except BaseException as exc:
        journal.write(f"Interruption {type(exc).__name__} {exc}")
        raise
    finally:
        env.close()
        journal.write(f"Durée {time.monotonic()-start:.1f} secondes")
        journal.summary()
        (folder / role / "actions.json").write_text(json.dumps(game.trace, indent=2), encoding="utf-8")
        if game.observer:
            game.observer.export()
            print(f"{len(game.observer.rows)} décisions, {game.observer.errors} erreurs de collecte.")


def compare(folder, baseline, observed):
    def read(path):
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    rows = []
    for a, b in zip(read(baseline[1]), read(observed[1]), strict=True):
        rows.append(dict(turn=a["turn"], same_turn=a["turn"] == b["turn"],
                         capital=a.get("choice") == b.get("choice"),
                         order=a.get("order") == b.get("order"),
                         draws=a.get("decisions") == b.get("decisions"),
                         state=a == b))
    write_csv(folder / "comparaison.csv", rows)
    first = next((r["turn"] for r in rows if not all(list(r.values())[1:])), None)
    same = baseline[2] == observed[2]
    result = (f"Traces CIVACT identiques (ordre compris) = {same}\n"
              f"Premier écart dans les rapports de tours = {first if first is not None else 'aucun'}\n")
    (folder / "comparaison.txt").write_text(result, encoding="utf-8")
    print(result)


def main():
    if not MODEL.is_file():
        raise FileNotFoundError(f"Modèle figé absent du poste : {MODEL}")
    torch.set_num_threads(1)
    fingerprint = hashlib.sha256(MODEL.read_bytes()).hexdigest()
    folder = Path("logs/decisions") / datetime.now().strftime("OBS01_%Y%m%d_%H%M%S_%f")
    folder.mkdir(parents=True)
    print("Le bot actuel va jouer deux fois 60 tours. Aucun enregistrement ou rechargement automatique.")
    print("Dossier de diagnostic", folder.resolve())
    try:
        input("Chargez la sauvegarde solo OBS01 au tour 1, vitesse En ligne. Entrée pour le témoin. ")
        baseline = play(folder, fingerprint)
        input("Rechargez manuellement la même sauvegarde OBS01 au tour 1. Entrée pour l'observation. ")
        observed = play(folder, fingerprint, baseline[0])
        compare(folder, baseline, observed)
    finally:
        archive = folder.with_suffix(".zip")
        with ZipFile(archive, "x", ZIP_DEFLATED) as out:
            for path in folder.rglob("*"):
                if path.is_file():
                    out.write(path, path.relative_to(folder))
        print("Archive à renvoyer", archive.resolve())


if __name__ == "__main__":
    main()
