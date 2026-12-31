"""Transfert de la politique de capitale et apprentissage des décisions de l'empire."""
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import shutil

import torch
from sb3_contrib import MaskablePPO
from env.civ6_env import ITEMS, EMPIRE_ITEMS
from env.economic_score import OBJECTIVE
from env.observations import BASE, EXTRA, V1, V2, size


def observation_version(model):
    """Seules les dimensions historiques exactes autorisent une archive sans version."""
    items = tuple(getattr(model, "items", ()))
    if items not in (ITEMS, EMPIRE_ITEMS):
        raise ValueError("Catalogue incompatible avec le transfert")
    version = getattr(model, "observation_version", V1)
    expected = size(version, len(items), items == EMPIRE_ITEMS)
    if model.observation_space.shape != (expected,) or getattr(model.action_space, "n", None) != len(items):
        raise ValueError(f"Observations ou actions incompatibles avec le format {version} "
                         f"({expected} observations attendues).")
    return version


def transfer_policy(source, target):
    """Initialiser un nouveau réseau en décalant le masque et les colonnes d'empire."""
    old, new = observation_version(source), observation_version(target)
    if old != new and (old, new) != (V1, V2):
        raise ValueError(f"Transfert d'observations incompatible : {old} vers {new}")
    state = target.policy.state_dict()
    if state.keys() != source.policy.state_dict().keys():
        raise ValueError("Architecture PPO incompatible avec le transfert")
    for key, tensor in source.policy.state_dict().items():
        dest = state[key]
        if old != new and key in ("mlp_extractor.policy_net.0.weight", "mlp_extractor.value_net.0.weight"):
            tensor = torch.cat((tensor[:, :BASE], tensor.new_zeros((len(tensor), EXTRA)),
                                tensor[:, BASE:]), dim=1)
        if tensor.ndim != dest.ndim or any(a>b for a,b in zip(tensor.shape, dest.shape)):
            raise ValueError(f"Couche incompatible : {key}")
        dest[tuple(slice(0,n) for n in tensor.shape)].copy_(tensor)
    target.policy.load_state_dict(state)
    target.num_timesteps = source.num_timesteps


def empire_model(path, env, steps, seed, *, frozen=False, upgrade=False):
    version = env.get_attr("observation_version")[0] if hasattr(env, "num_envs") else env.observation_version
    old = MaskablePPO.load(path, device="cpu", n_steps=steps, batch_size=steps,
                           n_envs=getattr(env, "num_envs", 1)) if path else None
    native = observation_version(old) if old else None
    empire = old is not None and tuple(old.items) == EMPIRE_ITEMS
    if empire:
        if frozen:
            # Une référence déjà entraînée doit être évaluée avec son propre encodage.
            env.set_observations(native)
            version = native
        if native != version and not upgrade:
            raise ValueError(f"Chargement incompatible : observations {native}, environnement {version}. "
                             "Utiliser le format d'origine pour évaluer ou transférer les poids pour entraîner.")
    if empire and native == version:
        old.observation_version = version
        old.set_env(env)
        if getattr(old, "objective", None) != OBJECTIVE:
            # Les rendements de référence par tour dépendent du barème.
            old.baselines = {}
            old.objective = OBJECTIVE
        return old
    model = MaskablePPO("MlpPolicy", env, n_steps=steps, batch_size=steps, n_epochs=6,
                        gamma=.97, gae_lambda=.96, ent_coef=.02, learning_rate=.001,
                        seed=seed, device="cpu")
    model.items = EMPIRE_ITEMS
    model.observation_version = version
    model.objective = OBJECTIVE
    model.preferences = {}
    model.baselines = {}
    if old:
        transfer_policy(old, model)
        if empire:
            print(f"Transfert des poids vers les observations {version}, optimiseur réinitialisé.")
            model.preferences = old.preferences.copy()
            if getattr(old, "objective", None) == OBJECTIVE:
                model.baselines = old.baselines.copy()
            return model
        with torch.no_grad():
            # L'ancien classifieur était très certain sur un catalogue beaucoup plus
            # étroit. Réduire ses logits sans perdre le classement qu'il a appris.
            model.policy.action_net.weight[:len(ITEMS)].mul_(.12)
            model.policy.action_net.bias[:len(ITEMS)].mul_(.12)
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
    def __init__(self, steps=60, seed=42, objective=OBJECTIVE):
        self.settings = dict(steps=steps, seed=seed, objective=objective)
        self.scores = []
        self.best = -math.inf
        self.previous = None
        self.group = None

    def champion(self, folder, identity):
        """Retourner le modèle à reprendre et la meilleure moyenne comparable, si elle existe."""
        context = dict(self.settings, identity=identity)
        root = folder / "best"
        candidates = []
        for record in root.glob("*.json"):
            try:
                data = json.loads(record.read_text(encoding="utf-8"))
                if data["context"]["objective"] != self.settings["objective"]:
                    continue
                if not math.isfinite(data["score"]):
                    continue
                # Hors contexte, seule la date départage les archives validées.
                score = data["score"] if data["context"] == context else -math.inf
                candidates.append((score, record.stat().st_mtime_ns,
                                   record.with_suffix(".zip"), data["sha256"]))
            except (OSError, ValueError, TypeError, KeyError):
                continue
        for score, _, archive, digest in sorted(candidates, reverse=True):
            try:
                if hashlib.sha256(archive.read_bytes()).hexdigest() == digest:
                    return archive, score
            except OSError:
                continue
        return self._historical_champion(root), -math.inf

    def _historical_champion(self, root):
        # Avant les fiches JSON, le journal seul attestait les trois validations.
        markers = ("Validation sur 3 essais | moyenne ",
                   f"Validation sur 3 essais | {self.settings['objective']} | moyenne ")
        archives = []
        for log in root.glob("CivBot_T1_*.txt"):
            archive = log.with_suffix(".zip")
            if log.with_suffix(".json").exists() or not archive.is_file():
                continue
            try:
                with log.open(encoding="utf-8") as stream:
                    first = stream.readline()
                if first.startswith(markers) and " | champion " not in first:
                    archives.append((archive.stat().st_mtime_ns, archive))
            except (OSError, UnicodeError):
                continue
        return max(archives)[1] if archives else None

    def add(self, path, score, series, journal, *, identity=None):
        identity = identity or series
        group = (Path(path), series, identity)
        if self.scores and group != self.group:
            raise ValueError("Changement de modèle ou de départ pendant une validation")
        if self.group is None or group[1:] != self.group[1:]:
            self.previous = None
        self.group = group
        if not math.isfinite(score):
            raise ValueError("Score de validation non valide")
        self.scores.append(score)
        if len(self.scores)<3:
            return
        mean = sum(self.scores)/len(self.scores)
        self.scores.clear()
        root = Path(path).parent / "best"
        root.mkdir(exist_ok=True)
        champion, self.best = self.champion(root.parent, identity)
        if self.previous is not None:
            trend = f"écart précédent {mean-self.previous:+.3f}"
        elif math.isfinite(self.best):
            trend = f"écart au record enregistré {mean-self.best:+.3f}"
        else:
            trend = "référence initiale"
        if mean > self.best:
            champion = root / (series+".zip")
            tmp = root / (series+".tmp.zip")
            shutil.copyfile(path, tmp)
            # L'empreinte lie la moyenne à la copie figée, même en cas d'interruption.
            data = dict(context=dict(self.settings, identity=identity), score=mean,
                        sha256=hashlib.sha256(tmp.read_bytes()).hexdigest())
            record = root / (series+".tmp")
            record.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(champion)
            record.replace(champion.with_suffix(".json"))
            self.best = mean
        self.previous = mean
        summary = (f"Validation sur 3 essais | {self.settings['objective']} | moyenne {mean:.3f} | {trend} | "
                   f"meilleure moyenne {self.best:.3f} | {path.name} | champion {champion.name}")
        journal.write(summary)
        print(summary, flush=True)
        with (root / (series+".txt")).open("a", encoding="utf-8") as log:
            print(summary, file=log)
        return champion
