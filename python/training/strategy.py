"""Transfert de la politique de capitale et apprentissage des décisions de l'empire."""
from collections import defaultdict
import math
from pathlib import Path
import shutil

import torch
from sb3_contrib import MaskablePPO
from env.civ6_env import ITEMS, EMPIRE_ITEMS
from env.economic_score import OBJECTIVE


def empire_model(path, env, steps, seed):
    old = MaskablePPO.load(path, device="cpu", n_steps=steps, batch_size=steps,
                           n_envs=getattr(env, "num_envs", 1)) if path else None
    if old and tuple(old.items) == EMPIRE_ITEMS:
        old.set_env(env)
        if getattr(old, "objective", None) != OBJECTIVE:
            # Les rendements de référence par tour dépendent du barème.
            old.baselines = {}
            old.objective = OBJECTIVE
        return old
    if old and tuple(old.items) != ITEMS:
        raise ValueError("Catalogue incompatible avec le transfert")
    model = MaskablePPO("MlpPolicy", env, n_steps=steps, batch_size=steps, n_epochs=6,
                        gamma=.97, gae_lambda=.96, ent_coef=.02, learning_rate=.001,
                        seed=seed, device="cpu")
    model.items = EMPIRE_ITEMS
    model.objective = OBJECTIVE
    model.preferences = {}
    model.baselines = {}
    if old:
        # Les anciennes observations et actions sont les préfixes des nouvelles.
        with torch.no_grad():
            state = model.policy.state_dict()
            for key, tensor in old.policy.state_dict().items():
                target = state[key]
                if len(target.shape)!=len(tensor.shape) or any(a>b for a,b in zip(tensor.shape,target.shape)):
                    raise ValueError(f"Couche incompatible : {key}")
                target[tuple(slice(0,n) for n in tensor.shape)].copy_(tensor)
            model.policy.load_state_dict(state)
            # L'ancien classifieur était très certain sur un catalogue beaucoup plus
            # étroit. Réduire ses logits sans perdre le classement qu'il a appris.
            model.policy.action_net.weight[:len(ITEMS)].mul_(.12)
            model.policy.action_net.bias[:len(ITEMS)].mul_(.12)
        model.num_timesteps = old.num_timesteps
    # Une préférence initiale évite que l'élargissement du catalogue n'étouffe l'expansion.
    with torch.no_grad():
        for name, bias in (("UNIT_SETTLER", 1.8), ("UNIT_BUILDER", .85), ("DISTRICT_CAMPUS", .5)):
            model.policy.action_net.bias[EMPIRE_ITEMS.index(name)] = bias
    return model


def update_preferences(model, decisions, rewards):
    """Gradient de log-probabilité pondéré par le rendement futur relatif au même tour."""
    gradients = defaultdict(float)
    future = 0.
    for i in reversed(range(len(rewards))):
        future = float(rewards[i]) + .97 * future
        key = str(i)
        reference = model.baselines.get(key, 0.)
        advantage = math.tanh((future-reference)/4)
        model.baselines[key] = .8*reference + .2*future if key in model.baselines else future
        for d in decisions[i]:
            for j,(label,prob) in enumerate(zip(d["choices"],d["probabilities"])):
                gradients[d["group"]+"_"+label] += advantage*((j==d["selected"])-prob)
    for key,gradient in gradients.items():
        delta = max(-.25, min(.25, .12*gradient))
        model.preferences[key] = max(-4., min(4., model.preferences.get(key,0.)+delta))


class Validation:
    """Comparer des modèles figés par groupes de trois essais sur le même départ."""
    def __init__(self):
        self.scores = []
        self.best = -math.inf
        self.previous = None

    def add(self, path, score, series, journal):
        self.scores.append(score)
        if len(self.scores)<3:
            return
        mean = sum(self.scores)/len(self.scores)
        self.scores.clear()
        root = Path(path).parent / "best"
        root.mkdir(exist_ok=True)
        improved = mean > self.best
        if improved:
            tmp = root / (series+".tmp.zip")
            shutil.copyfile(path, tmp)
            tmp.replace(root / (series+".zip"))
            self.best = mean
        trend = "référence initiale" if self.previous is None else f"écart précédent {mean-self.previous:+.3f}"
        self.previous = mean
        summary = (f"Validation sur 3 essais | {OBJECTIVE} | moyenne {mean:.3f} | {trend} | "
                   f"meilleure moyenne {self.best:.3f} | {path.name}")
        journal.write(summary)
        print(summary, flush=True)
        with (root / (series+".txt")).open("a", encoding="utf-8") as log:
            print(summary, file=log)
