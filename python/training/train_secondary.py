"""Lot 5. Trois entraînements indépendants avec PPO de capitale figé."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from hashlib import sha256
from pathlib import Path

import numpy as np
from sb3_contrib import MaskablePPO
from stable_baselines3.common.vec_env import DummyVecEnv
import torch

from env.bassin_v2 import BasinV2Env
from env.economic_score import OBJECTIVE
from env.observations import V2
from training.benchmark import PROFILE
from training.secondary import FORMAT, Choice, network, update
from training.strategy import observation_version


SOURCE = Path("checkpoints/lot4_observations/ppo_v2.zip")
SOURCE_HASH = "cdea575da22e66ae16cb1489fadcc310abca32943fdc1d56518ff5399175c43f"
SEEDS = {731745: 21_000_000, 732745: 22_000_000, 733745: 23_000_000}
BATCH, TURNS, LOTS = 16, 60, 128


def capital():
    torch.set_num_threads(1)
    if sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_HASH:
        raise ValueError("Le PPO ne correspond pas au diagnostic du lot 5")
    ppo = MaskablePPO.load(SOURCE, device="cpu")
    if observation_version(ppo) != V2 or ppo.objective != OBJECTIVE:
        raise ValueError("Format PPO ou barème incompatible")
    ppo.policy.set_training_mode(False)
    ppo.policy.requires_grad_(False)
    return ppo


class ScheduledEnv(BasinV2Env):
    """Le reset automatique de DummyVecEnv prépare le départ du lot suivant."""
    def __init__(self, ppo, seeds, choice):
        super().__init__(TURNS, profile={"economy": PROFILE}, version=V2, manual_institutions=False)
        self.driver.preferences = ppo.preferences
        self.driver.secondary = choice
        self.seeds = seeds
        self.index = 0

    def reset(self, *, seed=None, options=None):
        # Après le dernier lot, le reset automatique ne doit ouvrir aucune autre carte.
        seed = self.seeds[self.index % len(self.seeds)]
        self.index += 1
        return super().reset(seed=seed, options=options)


def vector(ppo, seeds, choices):
    if len(seeds) % BATCH or len(choices) != BATCH:
        raise ValueError("Lot incomplet")
    return DummyVecEnv([lambda i=i: ScheduledEnv(ppo, seeds[i::BATCH], choices[i])
                        for i in range(BATCH)])


def rollout(ppo, env, obs):
    worlds = [e.driver.valley.seed for e in env.envs]
    rewards = np.empty((BATCH, TURNS))
    for t in range(TURNS):
        masks = np.stack([e.action_masks() for e in env.envs])
        actions, _ = ppo.predict(obs, action_masks=masks, deterministic=False)
        obs, _, dones, infos = env.step(actions)
        if not np.all(dones == (t == TURNS-1)) or [i["world_seed"] for i in infos] != worlds:
            raise RuntimeError("Parties ou cartes désalignées")
        rewards[:, t] = [i["reward"] for i in infos]
    if not np.isfinite(rewards).all():
        raise ValueError("Récompense non finie")
    return obs, worlds, rewards


def train(root, seed):
    ppo = capital()
    torch.manual_seed(seed)
    model = network()
    optimizer = torch.optim.Adam(model.parameters(), lr=.001)
    seeds = range(SEEDS[seed], SEEDS[seed] + BATCH*LOTS)
    choices = [Choice("train", model) for _ in range(BATCH)]
    histories = [c.history for c in choices]
    env = vector(ppo, seeds, choices)
    try:
        with (root/f"parties_{seed}.csv").open("x", newline="", encoding="utf-8-sig") as games, \
             (root/f"courbe_{seed}.csv").open("x", newline="", encoding="utf-8-sig") as curve:
            rows, trace = csv.writer(games, delimiter=";"), csv.writer(curve, delimiter=";")
            rows.writerow(["lot", "graine", "graine_monde", "score", "decisions"])
            trace.writerow(["lot", "score_moyen", "norme_rms", "perte", "decisions"])
            obs = env.reset()
            for lot in range(1, LOTS+1):
                obs, worlds, rewards = rollout(ppo, env, obs)
                scores = rewards.sum(axis=1)
                for i, world in enumerate(worlds):
                    rows.writerow([lot, seeds[(lot-1)*BATCH+i], world, scores[i], len(histories[i])])
                stats = update(model, optimizer, histories, rewards)
                trace.writerow([lot, scores.mean(), stats["norme_rms"], stats["perte"], stats["decisions"]])
                games.flush()
                curve.flush()
                if lot == 1 or lot % 8 == 0:
                    print(f"{seed} : lot {lot}/{LOTS}, score {scores.mean():.3f}", flush=True)
    finally:
        env.close()
    # Un seul état enregistré, jamais de sélection sur la courbe.
    with (root/f"final_{seed}.pt").open("xb") as stream:
        torch.save(dict(version=FORMAT, seed=seed, updates=LOTS, source=SOURCE_HASH,
                        state=model.state_dict()), stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    args.root.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(train, args.root, seed) for seed in SEEDS]
        for future in futures:
            future.result()


if __name__ == "__main__":
    main()
