"""python -m training.train --dummy  /  --live  /  --probe"""
import argparse
from datetime import datetime
from pathlib import Path
import numpy as np
import torch
from sb3_contrib import MaskablePPO
from env.civ6_env import Civ6Env, Simulation, ITEMS
from env.economic_score import OBJECTIVE


def run_episode(env, model, seed, turns):
    obs, _ = env.reset(seed=seed)
    rng = np.random.default_rng(seed)
    score = 0.
    for _ in range(turns):
        mask = env.action_masks()
        if model is None:
            action = rng.choice(np.flatnonzero(mask))
        else:
            action, _ = model.predict(obs, deterministic=True, action_masks=mask)
        obs, reward, done, truncated, _ = env.step(action)
        score += reward
        if done or truncated:
            break
    return score


def benchmark(model):
    for name, policy in [("Hasard légal", None), ("PPO", model)]:
        scores = [run_episode(Civ6Env(Simulation(), version=model.observation_version), policy, seed, 48)
                  for seed in range(1000, 1064)]
        print(f"{name} sur 64 simulations identiques entre agents, "
              f"score moyen {np.mean(scores):.3f}, écart-type {np.std(scores):.3f}")


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group(required=True)
    for mode in ("dummy", "live", "probe"):
        modes.add_argument("--"+mode, action="store_true")
    paths = parser.add_mutually_exclusive_group()
    paths.add_argument("--resume")
    paths.add_argument("--eval")
    parser.add_argument("--steps", type=int)
    parser.add_argument("--attempts", type=int, default=1, help="Essais sur la même carte (0 = jusqu'à Ctrl+C)")
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument("--lan", action="store_true", help="LAN contre IA, vitesse En ligne")
    profiles.add_argument("--solo-online", action="store_true", help="Solo, vitesse En ligne")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--auto", action="store_true", help="Créer une partie solo et apprendre du rapport")
    parser.add_argument("--eco-test", action="store_true", help="Tester le candidat de Bassin sans entraînement")
    args = parser.parse_args()
    if args.eco_test:
        if not args.auto or args.attempts!=1 or args.resume or args.eval:
            parser.error("--eco-test requiert une seule partie automatique sans autre modèle")
        args.resume=Path("checkpoints/eco/candidat.zip")
        if not args.resume.is_file():
            parser.error("Aucun candidat validé dans Bassin. Utiliser le choix 8.")
    if args.attempts < 0 or (args.attempts != 1 and not args.auto):
        parser.error("--attempts nécessite --auto et un entier positif ou nul")
    if args.auto:
        if not args.live or args.lan or args.eval or args.steps == 1:
            parser.error("--auto nécessite --live en solo, sans --eval, avec au moins deux tours")
        args.solo_online = True
    steps = args.steps if args.steps is not None else (8192 if args.dummy else 60)
    if (args.lan or args.solo_online) and args.dummy:
        parser.error("Le profil de jeu nécessite --live ou --probe")
    if steps < 1:
        parser.error("--steps doit être positif")
    torch.set_num_threads(1)
    replay = None
    validation = None
    if args.attempts != 1:
        from bridge.replay import Replay
        replay = Replay()
        from training.strategy import Validation
        validation = Validation(steps, args.seed)
    attempt = 1
    while True:
        again = not args.attempts or attempt < args.attempts
        # Pas de groupe de validation partiel pour une série de longueur fixe.
        phase = (attempt-1) % 6
        validate = phase>=3 and (not args.attempts or attempt+5-phase<=args.attempts)
        args.resume = run_session(args, parser, steps, replay, attempt, again,
                                  validation if validate else None)
        if not again:
            return
        attempt += 1


def run_session(args, parser, steps, replay, attempt, again, validation=None):
    env = Civ6Env(Simulation() if args.dummy else None, empire=args.auto,
                  horizon=None if args.dummy else steps)
    journal = None
    rollout = 32
    if not args.dummy:
        env.driver.lan = args.lan
        env.driver.solo_online = args.solo_online
        env.driver.preset = args.auto
        if args.live:
            from bridge.journal import Journal
            profile = "LAN IA, vitesse En ligne" if args.lan else ("Solo, vitesse En ligne" if args.solo_online else "Session libre")
            journal = Journal("Solo, préréglage BOT" if args.auto else profile, steps)
            env.driver.journal = journal
            rollout = next((n for n in range(min(32,steps),1,-1) if steps % n == 0), 2)
    callback = None
    try:
        if args.auto:
            from bridge.launch import launch
            from training.report import Report
            rollout = steps
            callback = Report(journal, steps)
            if replay:
                phase = "validation" if validation else "apprentissage"
                title = f"Essai {attempt} | sauvegarde {replay.path.name} | {phase}"
                print(title, flush=True)
                journal.write(title)
            launch(env.driver, reloading=attempt > 1, restore=bool(replay and replay.restore_start))
        if not args.dummy:
            print("Vérification de FireTuner et de la partie…", flush=True)
            if env.driver.command("check") != "OK":
                raise ConnectionError("La partie ne répond pas au diagnostic.")
            if replay:
                replay.prepare(env.driver, attempt)
        if args.probe:
            print("Connexion réussie. Lecture de la partie sans donner d'ordre.")
            result = env.driver.command("read")
            if result == "NO_CITY":
                print("Partie détectée, capitale à fonder. Le bot peut le faire au démarrage.")
            elif result == "WAIT":
                print("Jeu occupé ou tour en attente.")
            else:
                print(env.driver.read())
            return
        path = args.resume or args.eval
        folder = Path("checkpoints") / ("simulation" if args.dummy else "live")
        if args.auto:
            folder = folder / "empire"
            if not path:
                from bridge.replay import start_identity
                from training.strategy import Validation
                identity = replay.seeds if replay else start_identity(env.driver)
                path, best = Validation(steps, args.seed).champion(folder, identity)
                if path:
                    detail = (f"moyenne sur ce départ {best:.3f}" if np.isfinite(best)
                              else "sans score de référence sur ce départ")
                    journal.write(f"Reprise du champion {path.name} | {detail}")
                else:
                    path = max((p for p in folder.glob("civbot_*.zip")
                                if p.is_file() and not p.name.endswith(".tmp.zip")), default=None)
        if args.live and not path:
            saves = Path("checkpoints/live").glob("civbot_*.zip")
            path = max((p for p in saves if not p.name.endswith(".tmp.zip")), default=None)
            if path is None:
                path = Path("checkpoints/simulation/capital_v1.zip")
                if not path.exists():
                    path = None
        if args.auto:
            from training.strategy import empire_model
            frozen = args.eco_test or validation is not None
            model = empire_model(path, env, rollout, args.seed, frozen=frozen, upgrade=not frozen)
            seed = (args.seed + (100000 + len(validation.scores) if validation else model.num_timesteps + attempt)) % (2**32)
            model.set_random_seed(seed)
            env.driver.configure_strategy(model.preferences, seed)
            journal.write(f"Modèle de départ {path} | graine IA {seed} | observations {model.observation_version}")
            if args.eco_test:
                journal.write("Évaluation Bassin dans Civ VI, modèle figé")
                callback.evaluate(env, model, seed)
                print(f"Score en jeu du candidat : {callback.score:.3f}. Rapport {callback.path}")
                return path
            if validation:
                callback.evaluate(env, model, seed)
                callback.compare(replay.path.stem, attempt, path, True)
                champion = validation.add(path, callback.score, replay.path.stem, journal,
                                          identity=replay.seeds)
                if again:
                    replay.reload(env.driver, journal.last["turn"])
                return champion or path
        elif path:
            from training.strategy import observation_version, transfer_policy
            print(f"Chargement de {path}", flush=True)
            model = MaskablePPO.load(path, device="cpu", n_steps=rollout, batch_size=rollout)
            if tuple(getattr(model, "items", ())) != ITEMS:
                raise ValueError("Catalogue incompatible")
            version = observation_version(model)
            if args.eval:
                env.set_observations(version)
            if version == env.observation_version:
                model.set_env(env)
            else:
                source = model
                model = MaskablePPO("MlpPolicy", env, n_steps=rollout, batch_size=rollout,
                                    n_epochs=6, gamma=.97, seed=args.seed, device="cpu")
                model.items = ITEMS
                model.observation_version = env.observation_version
                transfer_policy(source, model)
                print("Transfert des poids de capitale vers les observations v2, optimiseur réinitialisé.")
        else:
            model = MaskablePPO("MlpPolicy", env, n_steps=rollout, batch_size=rollout,
                                n_epochs=6, gamma=.97, seed=args.seed, device="cpu")
            model.items = ITEMS
        model.observation_version = env.observation_version
        model.objective = OBJECTIVE
        if args.eval:
            if args.dummy:
                benchmark(model)
            else:
                print("Score", run_episode(env, model, args.seed, steps))
            return
        if steps % model.n_steps:
            parser.error(f"--steps doit être un multiple de {model.n_steps} en entraînement")
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / datetime.now().strftime("civbot_%Y%m%d_%H%M%S_%f.zip")
        # Sauvegarder après les mises à jour de la politique, jamais au milieu d'un tour.
        block = 1024 if args.dummy else model.n_steps
        while steps:
            count = min(block, steps)
            model.learn(count, reset_num_timesteps=False, callback=callback)
            tmp = target.with_suffix(".tmp.zip")
            model.save(tmp)
            tmp.replace(target)
            if journal:
                journal.write(f"Modèle enregistré après {journal.turns} tours dans {target}")
            print(f"{model.num_timesteps} pas, modèle enregistré dans {target}", flush=True)
            steps -= count
        if args.dummy:
            benchmark(model)
        if replay:
            callback.compare(replay.path.stem, attempt, target)
        if again:
            replay.reload(env.driver, journal.last["turn"])
        return target
    except BaseException as exc:
        if journal:
            journal.write(f"Interruption {type(exc).__name__} {exc}")
        raise
    finally:
        env.close()
        if journal:
            journal.summary()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Arrêt demandé. Les modèles des essais terminés sont conservés.")
    except (ConnectionError, TimeoutError, RuntimeError, ValueError) as exc:
        parser_error = str(exc)
        raise SystemExit(f"Arrêt du bot — {parser_error}") from None


