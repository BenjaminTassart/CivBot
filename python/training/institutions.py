"""Expérience isolée sur les technologies, dogmes et cartes économiques de Bassin V2."""
from collections import Counter
from itertools import combinations
from math import isfinite
from statistics import mean

import torch

from env.bassin_v2 import BasinV2
from env.civ6_env import Civ6Env
from env.observations import V2
from training.benchmark import PROFILE, RESEARCH
from training.train_secondary import ScheduledEnv, TURNS


FAMILIES = {"T": "TECH", "D": "CIVIC", "C": "SLOT_ECONOMIC"}
COMBOS = tuple("".join(c) for n in (1, 2, 3) for c in combinations(FAMILIES, n))
PRIORITIES = {
    **RESEARCH,
    "SLOT_ECONOMIC_EXPAND": ("POLICY_COLONIZATION", "POLICY_URBAN_PLANNING"),
    "SLOT_ECONOMIC_WORK": ("POLICY_ILKUM", "POLICY_URBAN_PLANNING"),
    "SLOT_ECONOMIC_BASE": ("POLICY_URBAN_PLANNING",),
}


def variants(combo=None):
    return ["reference"] + [f"{mode}_{c}" for c in ((combo,) if combo else COMBOS)
                            for mode in ("regles", "argmax")]


def manual(labels, priorities):
    """Le premier élément peut être une priorité explicite et non un repli."""
    for name in priorities:
        if name in labels:
            return labels.index(name), False
    return 0, True


def selection(rows):
    # COMBOS fixe le départage par nombre de familles, puis par ordre T, D, C.
    results = []
    for c in COMBOS:
        gains = [mean(float(r["regles_"+c])-float(r[k]) for r in rows)
                 for k in ("reference", "argmax_"+c)]
        results.append(dict(combinaison=c, vs_reference=gains[0], vs_argmax=gains[1],
                            minimum=min(gains)))
    best = max(results, key=lambda x: x["minimum"])
    return (best["combinaison"] if best["minimum"] > 0 else None), results


class StudyWorld(BasinV2):
    """Le pilote habituel reste intact. Les décisions en cours sont suivies par partie."""
    def __init__(self, ppo, variant):
        super().__init__(TURNS, {"economy": PROFILE})
        self.preferences = ppo.preferences
        self.mode, _, self.combo = variant.partition("_")
        if variant not in variants():
            raise ValueError(f"Variante inconnue : {variant}")

    def start(self, rng):
        self.events_log = []
        self.pending = {}
        return super().start(rng)

    def choose(self, group, labels, priors):
        if group not in PRIORITIES:
            return super().choose(group, labels, priors)
        family = "T" if group == "TECH" else "D" if group == "CIVIC" else "C"
        mode = self.mode if family in self.combo else "tirage"
        if len(labels) == 1:
            i, reason = 0, "force"
        elif mode == "tirage":
            i, reason = super().choose(group, labels, priors), "tirage"
        else:
            self.rng.random()
            if mode == "regles":
                i, fallback = manual(labels, PRIORITIES[group])
                reason = "repli" if fallback else "priorite"
            else:
                scores = [p + self.preferences.get(group+"_"+k, 0.) for k, p in zip(labels, priors)]
                i, reason = scores.index(max(scores)), "argmax"
        if not 0 <= i < len(labels):
            raise ValueError(f"Choix illégal au tour {self.turn} : {group}")
        event = dict(tour=self.turn, famille=family, groupe=group, options=labels,
                     choix=labels[i], motif=reason, tour_effet=None)
        if family == "C":
            event.update(tour_effet=self.turn, precedente=self.policy,
                         changement=bool(self.policy and self.policy != labels[i]))
        else:
            if group in self.pending or group in self.focus:
                raise RuntimeError(f"Recherche interrompue : {group}")
            self.pending[group] = event
        self.events_log.append(event)
        return i

    def progress(self, tree, group, stock):
        remaining = super().progress(tree, group, stock)
        event = self.pending.get(group)
        if event:
            if event["choix"] in self.known:
                event["tour_effet"] = self.turn
                del self.pending[group]
            elif self.focus.get(group) != event["choix"]:
                raise RuntimeError(f"Recherche interrompue : {group}")
        return remaining


class StudyEnv(ScheduledEnv):
    def __init__(self, ppo, seeds, variant):
        Civ6Env.__init__(self, StudyWorld(ppo, variant), empire=True, version=V2)
        self.seeds = seeds
        self.index = 0


@torch.inference_mode()
def play(ppo, seed, variant):
    """Même tirage initial du PPO et du monde pour toutes les variantes d’une carte."""
    env = StudyEnv(ppo, [seed], variant)
    try:
        torch.manual_seed(seed)
        obs, _ = env.reset()
        score = 0.
        for turn in range(1, TURNS+1):
            action, _ = ppo.predict(obs, action_masks=env.action_masks(), deterministic=False)
            obs, reward, done, truncated, info = env.step(action)
            if truncated or done != (turn == TURNS) or not isfinite(reward):
                raise RuntimeError("Durée de partie inattendue")
            score += reward
        events = env.driver.events_log
        counts = Counter(e["famille"] for e in events if e["motif"] != "force")
        metrics = dict(graine=seed, graine_monde=info["world_seed"], variante=variant, score=score,
                       **env.empire, or_par_tour=info["economics"]["gold_per_turn"],
                       changements=sum(e.get("changement", False) for e in events),
                       **{"choix_"+f: counts[f] for f in FAMILIES})
        return metrics, events
    finally:
        env.close()
