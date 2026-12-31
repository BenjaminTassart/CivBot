"""Une seule collecte PPO par partie automatique, avec retour du rapport local."""
import csv
import json
import numpy as np
from stable_baselines3.common.callbacks import BaseCallback
from env.economic_score import OBJECTIVE, transition
from training.strategy import update_preferences


def scores(path, steps, *, rescore=False):
    """Relire le barème enregistré ou réévaluer un ancien essai pour une reprise hybride."""
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    # Sur un départ non constructible, la capitale peut être fondée au tour 2.
    start = rows[0]["turn"] if rows else 0
    if start not in (1, 2) or len(rows) != steps + 1 or [r["turn"] for r in rows] != list(range(start, start + steps + 1)):
        raise ValueError("Rapport incomplet ou tours incohérents")
    result = []
    for before, after in zip(rows, rows[1:]):
        version = after.get("objective", "legacy")
        if rescore:
            result.append(transition(before, after))
        elif version == OBJECTIVE:
            result.append(after["reward"])
        elif version == "legacy":
            # Seuls les anciens rapports contiennent une récompense avant correction.
            change = sum(after["empire"][k] - before["empire"][k]
                         for k in ("production", "science", "culture"))
            result.append(after["reward"] + np.clip(change * .05, -.5, .5))
        else:
            raise ValueError(f"Barème de récompense inconnu : {version}")
    if not np.isfinite(result).all():
        raise ValueError("Score non valide")
    return result


class Report(BaseCallback):
    def __init__(self, journal, steps):
        super().__init__()
        self.journal = journal
        self.steps = steps
        self.path = journal.path.with_suffix(".jsonl")
        self.decisions = []
        self.capital_choices = 0

    def record(self, **fields):
        with self.path.open("a", encoding="utf-8") as stream:
            print(json.dumps(dict(self.journal.last, **fields), ensure_ascii=False,
                             allow_nan=False), file=stream)

    def begin(self, items):
        self.items = items
        self.record(objective=OBJECTIVE)

    def transition(self, info, action, mask):
        options = [name for name,allowed in zip(self.items,mask) if allowed]
        self.capital_choices += int(len(options)>1)
        self.decisions.append(info["decisions"])
        self.record(from_turn=info["turn"] - 1, choice=self.items[action], options=options,
                    decisions=info["decisions"], order=info["action"], reward=info["reward"],
                    objective=info["objective"])

    def finish(self):
        rewards = scores(self.path, self.steps)
        self.score = float(sum(rewards))
        self.other_choices = sum(map(len,self.decisions))
        self.journal.write(f"Rapport traité {self.path} | score {OBJECTIVE} {self.score:.3f} | "
                           f"choix capitale {self.capital_choices} | autres choix {self.other_choices}")
        return rewards

    def evaluate(self, env, model, seed):
        obs,_ = env.reset(seed=seed)
        self.begin(env.items)
        for _ in range(self.steps):
            mask = env.action_masks()
            action,_ = model.predict(obs, action_masks=mask, deterministic=False)
            obs,_,_,_,info = env.step(action)
            self.transition(info, int(action.item()), mask)
        self.finish()

    def _on_rollout_start(self):
        self.begin(self.model.items)

    def _on_step(self):
        self.transition(self.locals["infos"][0], int(self.locals["actions"].item()),
                        self.locals["action_masks"][0])
        if self.n_calls == self.steps:
            rewards = self.finish()
            update_preferences(self.model,self.decisions,rewards)
            print(f"Rapport traité {self.path.resolve()} | entraînement en cours…")
        return True

    def compare(self, name, attempt, model, validation=False):
        path = self.path.with_name(name + ".csv")
        final = self.journal.last
        row = dict(essai=attempt, score=round(self.score, 3), tour=final["turn"],
                   **{k: final["empire"][k] for k in ("villes", "production", "science", "culture")},
                   rapport=self.path.name, modele=model.name,
                   phase="validation" if validation else "apprentissage",
                   choix_capitale=self.capital_choices, autres_choix=self.other_choices,
                   objectif=OBJECTIVE)
        with path.open("a", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(row), delimiter=";")
            if stream.tell() == 0:
                writer.writeheader()
            writer.writerow(row)
        print(f"Comparatif des essais : {path}", flush=True)
