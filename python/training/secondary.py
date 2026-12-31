"""Correction contextuelle des productions et des sites de Bassin V2, profil 6."""
from dataclasses import dataclass
import math

import torch
from torch import nn

from env import map_rules, online_rules
from env.civ6_env import EMPIRE_ITEMS
from training.benchmark import manual_choice


FORMAT = "productions_sites_v1"
PROJECTS = torch.eye(len(EMPIRE_ITEMS)).tolist()
WIDTH = 10 + len(EMPIRE_ITEMS)


def network():
    model = nn.Sequential(nn.Linear(WIDTH, 16), nn.Tanh(), nn.Linear(16, 1))
    nn.init.zeros_(model[-1].weight)
    nn.init.zeros_(model[-1].bias)
    return model


def features(world, town, group, options):
    """Les sites de même libellé peuvent avoir des rendements différents."""
    turn = world.turn / world.horizon
    rows = []
    if group == "SITE":
        tiles = world.valley.tiles
        for _, _, q, path in options:
            near = [tiles[x] for x in world.valley.around(q) if x in tiles and tiles[x].cost]
            food, prod = map(sum, zip(*(map_rules.plot(a)[:2] for a in near)))
            cost = sum(tiles[x].cost for x in path)
            rows.append([turn, 1., 0., 0., 0., float(world.fresh_water(q)), food/12,
                         prod/12, len(path)/7, cost/14] + [0.]*len(EMPIRE_ITEMS))
    else:
        rate = next(y[1] for t, y in zip(world.towns, world.rates_now) if t is town)
        for job in options:
            remaining = max(0., world.project_cost(job) - town.work)
            speed = rate * (1 + online_rules.production_bonus(job, world.policy))
            duration = min(60, math.ceil(remaining / max(.01, speed)))
            rows.append([turn, 0., town.pop/10, remaining/100, duration/60,
                         0., 0., 0., 0., 0.] + PROJECTS[job])
    return torch.tensor(rows, dtype=torch.float32)


@dataclass
class Decision:
    turn: int
    log_prob: torch.Tensor
    squares: float
    count: int


class Choice:
    """Un historique par environnement, un même réseau pour tout le lot."""
    def __init__(self, mode, model=None, scale=1.):
        if mode not in ("regles", "argmax", "v1", "train"):
            raise ValueError(f"Mode de choix inconnu : {mode}")
        if (mode in ("v1", "train")) != (model is not None):
            raise ValueError("Réseau incohérent avec le mode de choix")
        self.mode, self.model, self.scale = mode, model, scale
        self.history = []

    def __call__(self, world, town, group, options, labels, priors):
        # Même consommation du générateur que Basin.choose dans les quatre modes.
        draw = world.rng.random()
        if self.mode == "regles":
            return manual_choice(world, group, labels, priors)
        scores = [p + world.preferences.get(group+"_"+k, 0.) for k, p in zip(labels, priors)]
        if self.mode == "argmax":
            return scores.index(max(scores))
        correction = self.model(features(world, town, group, options)).flatten()
        logits = torch.tensor(scores, dtype=torch.float64) + self.scale * correction.double()
        if self.mode == "v1":
            return int(logits.argmax())
        logp = logits.log_softmax(0)
        selected = len(scores)-1
        for i, p in enumerate(logp.detach().exp().tolist()):
            draw -= p
            if draw <= 0:
                selected = i
                break
        squares = correction.detach().square().sum().item()
        self.history.append(Decision(world.turn-1, logp[selected], squares, len(scores)))
        return selected


def advantages(rewards):
    """Rendements actualisés et référence au même tour des autres parties."""
    r = torch.as_tensor(rewards, dtype=torch.float64).detach()
    if r.ndim != 2 or len(r) < 2:
        raise ValueError("La référence exige plusieurs parties")
    returns = torch.empty_like(r)
    future = 0.
    for t in reversed(range(r.shape[1])):
        future = r[:, t] + .97 * future
        returns[:, t] = future
    baseline = (returns.sum(dim=0) - returns) / (len(r)-1)
    return torch.tanh((returns-baseline)/4)


def loss(histories, rewards):
    a = advantages(rewards)
    if len(histories) != len(a):
        raise ValueError("Historiques et parties désalignés")
    terms = [-a[i, d.turn] * d.log_prob / len(history)
             for i, history in enumerate(histories) for d in history]
    if not terms:
        return torch.zeros((), requires_grad=True)
    return torch.stack(terms).sum() / len(a)


def update(model, optimizer, histories, rewards):
    decisions = [d for history in histories for d in history]
    rms = math.sqrt(sum(d.squares for d in decisions) / max(1, sum(d.count for d in decisions)))
    optimizer.zero_grad(set_to_none=True)
    objective = loss(histories, rewards)
    objective.backward()
    nn.utils.clip_grad_norm_(model.parameters(), 1., error_if_nonfinite=True)
    optimizer.step()
    for history in histories:
        history.clear()
    return dict(perte=objective.item(), norme_rms=rms, decisions=len(decisions))
