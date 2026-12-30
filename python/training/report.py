"""Une seule collecte PPO par partie automatique, avec retour du rapport local."""
import json
import numpy as np
from stable_baselines3.common.callbacks import BaseCallback
from env.civ6_env import ITEMS


def scores(path, steps):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    if len(rows) != steps + 1 or [r["turn"] for r in rows] != list(range(1, steps + 2)):
        raise ValueError("Rapport incomplet ou tours incohérents")
    result = []
    for before, after in zip(rows, rows[1:]):
        change = sum(after["empire"][k] - before["empire"][k]
                     for k in ("production", "science", "culture"))
        result.append(after["reward"] + np.clip(change * .05, -.5, .5))
    if not np.isfinite(result).all():
        raise ValueError("Score non valide")
    return result


class Report(BaseCallback):
    def __init__(self, journal, steps):
        super().__init__()
        self.journal = journal
        self.steps = steps
        self.path = journal.path.with_suffix(".jsonl")

    def record(self, **fields):
        with self.path.open("a", encoding="utf-8") as stream:
            print(json.dumps(dict(self.journal.last, **fields), ensure_ascii=False,
                             allow_nan=False), file=stream)

    def _on_rollout_start(self):
        self.record()

    def _on_step(self):
        info = self.locals["infos"][0]
        self.record(from_turn=info["turn"] - 1, choice=ITEMS[int(self.locals["actions"].item())],
                    order=info["action"], reward=info["reward"])
        if self.n_calls == self.steps:
            rewards = scores(self.path, self.steps)
            # SB3 ajoute la dernière transition juste après ce rappel, puis calcule
            # les avantages sur la collecte complète avec les poids d'origine.
            self.model.rollout_buffer.rewards[:-1, 0] = rewards[:-1]
            self.locals["rewards"][0] = rewards[-1]
            self.journal.write(f"Rapport traité {self.path} | score ajusté {sum(rewards):.3f}")
            print(f"Rapport traité {self.path.resolve()} | entraînement en cours…")
        return True
