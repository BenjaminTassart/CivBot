"""python -m training.train --dummy  /  --live  /  --probe"""
import argparse
from datetime import datetime
from pathlib import Path
import numpy as np
import torch
from sb3_contrib import MaskablePPO
from env.civ6_env import Civ6Env, Simulation, ITEMS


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
        scores = [run_episode(Civ6Env(Simulation()), policy, seed, 48)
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
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument("--lan", action="store_true", help="LAN contre IA, vitesse En ligne")
    profiles.add_argument("--solo-online", action="store_true", help="Solo, vitesse En ligne")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--auto", action="store_true", help="Créer une partie solo et apprendre du rapport")
    args = parser.parse_args()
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
    env = Civ6Env(Simulation() if args.dummy else None)
    journal = None
    rollout = 32
    if not args.dummy:
        env.driver.lan = args.lan
        env.driver.solo_online = args.solo_online
        if args.live:
            from bridge.journal import Journal
            profile = "LAN IA, vitesse En ligne" if args.lan else ("Solo, vitesse En ligne" if args.solo_online else "Session libre")
            journal = Journal(profile, steps)
            env.driver.journal = journal
            rollout = next((n for n in range(min(32,steps),1,-1) if steps % n == 0), 2)
    callback = None
    try:
        if args.auto:
            from bridge.launch import launch
            from training.report import Report
            rollout = steps
            callback = Report(journal, steps)
            launch(env.driver)
        if not args.dummy:
            print("Vérification de FireTuner et de la partie…", flush=True)
            if env.driver.command("check") != "OK":
                raise ConnectionError("La partie ne répond pas au diagnostic.")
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
        if args.live and not path:
            saves = Path("checkpoints/live").glob("civbot_*.zip")
            path = max((p for p in saves if not p.name.endswith(".tmp.zip")), default=None)
            if path is None:
                path = Path("checkpoints/simulation/capital_v1.zip")
                if not path.exists():
                    path = None
        if path:
            print(f"Chargement de {path}", flush=True)
            model = MaskablePPO.load(path, env=env, device="cpu", n_steps=rollout, batch_size=rollout)
            if tuple(getattr(model, "items", ())) != ITEMS:
                raise ValueError("Catalogue incompatible")
        else:
            model = MaskablePPO("MlpPolicy", env, n_steps=rollout, batch_size=rollout,
                                n_epochs=6, gamma=.97, seed=args.seed, device="cpu")
            model.items = ITEMS
        if args.eval:
            if args.dummy:
                benchmark(model)
            else:
                print("Score", run_episode(env, model, args.seed, steps))
            return
        if steps % model.n_steps:
            parser.error(f"--steps doit être un multiple de {model.n_steps} en entraînement")
        folder = Path("checkpoints") / ("simulation" if args.dummy else "live")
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
    except (ConnectionError, TimeoutError, RuntimeError) as exc:
        parser_error = str(exc)
        raise SystemExit(f"Arrêt du bot — {parser_error}") from None


