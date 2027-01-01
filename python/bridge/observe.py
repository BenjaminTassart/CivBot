"""Comparaison passive. Les événements bruts permettent de reconstruire les deux CSV."""
import csv
from datetime import datetime, timezone
import json
from pathlib import Path

from env import manual


FAMILIES = ("TECH", "CIVIC", "PRODUCTION", "SITE", "ECONOMIC")
VERSION = "bassin-v2-observation-1"
LUA = Path(__file__).with_suffix(".lua")


def literal(value):
    """Sérialiser uniquement les paramètres de l'observateur, sans code du journal."""
    if isinstance(value, dict):
        return "{" + ",".join(f"[{literal(k)}]={literal(v)}" for k, v in value.items()) + "}"
    if isinstance(value, (tuple, list)):
        return "{" + ",".join(map(literal, value)) + "}"
    return json.dumps(value, allow_nan=False)


def replay(d):
    options = d["options"]
    if not options:
        return None, None
    if d["family"] == "SITE":
        sites = d["candidates"]
        if any("cost" not in c for c in sites):
            return None, None
        if d.get("previous") in options:
            return d["previous"], None
        scores = [.14*(c["food"] + c["production"]) + c["fresh"]
                  - .23*sum(step["cost"] for step in c["path"]) for c in sites]
        return options[manual.manual_index(None, "SITE", options, scores)], None
    if d["family"] == "PRODUCTION":
        priorities = manual.production_priorities(d["relative"], d["cities"])
    elif d["family"] == "ECONOMIC":
        if d.get("reason") == "composition_incomplete":
            return None, None
        priorities = manual.PRIORITIES[d["group"]]
    else:
        priorities = manual.RESEARCH[d["family"]]
    i, fallback = manual.priority_choice(options, priorities)
    return options[i], fallback


def outcome(row, state, later):
    """Les preuves portent sur la cible envoyée par le bot, jamais sur la suggestion."""
    if row["family"] == "PRODUCTION":
        if row["tile"] is not None:
            if state.get("tile") is None:
                return None
            if state["tile"] != row["tile"]:
                return "divergence" if later else None
        if state.get("complete"):
            return "acheve"
        if state.get("expected") is None:
            return None
        if state.get("hash") == state["expected"]:
            return "en_cours"
        if later and state.get("hash") is not None:
            if not state["hash"] or row["confirmed"]:
                return "fin_non_prouvee"
            return "divergence"
        return None
    if row["family"] == "SITE":
        if state.get("city") is not None:
            return "acheve"
        if state.get("position") == row["target"] and row["action"] == "MOVE_TO":
            return "en_cours"
        return None
    if row["family"] == "ECONOMIC":
        observed = {s["slot"]: s.get("card") for s in state.get("slots", [])}
        card = observed.get(row["entity"])
        if card is None or state.get("government") is None:
            return None
        if card == row["target"] and row["government"] == state["government"]:
            return "confirme" if row["action"] else "conservee"
        return "divergence" if later else None
    if state.get("complete"):
        return "acheve"
    if state.get("active") == row["target"]:
        return "en_cours"
    if later and state.get("active"):
        return "interrompu" if row["confirmed"] else "divergence"
    if later and state.get("index") == -1 and row["confirmed"]:
        return "interrompu"


def write_csv(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter=";")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                             for k, v in row.items()})


def summary(family, rows):
    def ratio(a, b):
        return round(a / b, 5) if b else None
    n = len(rows)
    comparable = [r for r in rows if r["match"] is not None]
    same = sum(r["match"] for r in comparable)
    priorities = [r for r in comparable if r["fallback"] is not None]
    fallback = sum(r["fallback"] for r in priorities)
    sent = sum(bool(r["action"]) for r in rows)
    confirmed = sum(r["confirmed"] for r in rows)
    different = sum(r["status"] in ("divergence", "interrompu", "refuse") for r in rows)
    blocked = sum(r["blocked"] for r in rows)
    unknown = sum(r["status"] in ("inconnu", "demande", "en_cours", "fin_non_prouvee", "a_verifier") for r in rows)
    return dict(family=family, decisions=n, comparable=len(comparable), excluded=n-len(comparable),
                matches=same, match_rate=ratio(same, len(comparable)), fallbacks=fallback,
                priority_cases=len(priorities), fallback_rate=ratio(fallback, len(priorities)),
                forced=sum(r["count"] == 1 for r in rows),
                empty=sum(not r["count"] for r in rows)-blocked, blocked=blocked,
                sent=sent, unsent=n-sent, confirmed=confirmed,
                confirmed_rate=ratio(confirmed, sent), divergences=different, divergence_rate=ratio(different, n),
                unresolved=unknown, unresolved_rate=ratio(unknown, n))


class Observer:
    def __init__(self, path, save, attempt=1):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(exist_ok=False)
        self.meta = dict(game=self.path.stem, save=save, attempt=attempt, version=VERSION)
        self.source = LUA.read_text(encoding="utf-8")
        self.rules = dict(manual.PRIORITIES, PRODUCTION=manual.PRODUCTION, EXPAND=manual.production_priorities(1, 1))
        self.destinations = {}
        self.preview = {}
        self.first_free = {}
        self.unlocked = {}
        self.pending = {}
        self.rows = {}
        self.keys = {}
        self.start = None
        self.errors = 0
        self.buffer = ""
        self.log(dict(event="start", rules=self.rules))

    def log(self, event):
        with self.path.open("a", encoding="utf-8") as stream:
            print(json.dumps(dict(self.meta, time=datetime.now(timezone.utc).isoformat(), **event),
                             allow_nan=False, ensure_ascii=False), file=stream)

    def prefix(self, mode):
        if self.buffer:
            self.errors += 1
            self.log(dict(event="error", phase=self.mode, detail="trame incomplète"))
        self.mode = mode
        self.buffer = ""
        self.samples = []
        watch = [dict(id=i, family=r["family"], entity=r["entity"], target=r["target"])
                 for i, r in self.pending.items()]
        return (f"local auditRules={literal(self.rules)}\nlocal auditWatch={literal(watch)}\n"
                f"local auditDest={literal(self.destinations)}\n"
                f"local auditStart={self.start or 1}\n" + self.source + "\n")

    def receive(self, message):
        try:
            if message.startswith("error|"):
                raise ValueError("lecture Lua impossible")
            offset, length, part = message.split("|", 2)
            if int(offset) != len(self.buffer) + 1:
                raise ValueError("fragment manquant")
            self.buffer += part
            if len(self.buffer) < int(length):
                return
            event = json.loads(self.buffer)
            self.buffer = ""
            event["phase"] = self.mode
            if event["event"] == "observation" and self.mode != "explore":
                self.samples.append(event)
            else:
                self.record(event)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            self.buffer = ""
            self.errors += 1
            self.log(dict(event="error", phase=self.mode, detail=str(exc), fragment=message[:120]))

    def stable(self, turn):
        self.start = self.start or turn
        for event in self.samples:
            if event["turn"] == turn:
                self.record(event)
        self.samples = []

    def record(self, e):
        kind = e["event"]
        relative = e["turn"] - (self.start or e["turn"]) + 1
        e["relative"] = relative
        if kind in ("preview", "decision", "order"):
            key = (e["turn"], e["player"], e["family"], e["entity"])
            if kind == "preview":
                self.preview[key] = e
                return
            if kind == "decision":
                self.keys.setdefault(key, len(self.keys) + 1)
                if key in self.preview:
                    prior = self.preview.pop(key)
                    e["before_invest"] = prior
                    e["revised"] = prior["options"] != e["options"] or prior.get("lua") != e.get("lua")
                    if e["revised"]:
                        e["revision_context"] = "apres_investissement_et_reservations"
                if e["family"] == "SITE":
                    if "lua" in e:
                        self.destinations[str(e["entity"])] = e["lua"]
                    for j, prev in list(self.pending.items()):
                        if prev["family"] == "SITE" and prev["entity"] == e["entity"] and prev["target"] != e.get("bot"):
                            prev.update(status="interrompu", reason="nouvelle_cible")
                            self.pending.pop(j)
                            self.log(dict(event="redirect", id=j, turn=e["turn"], target=e.get("bot")))
            e["id"] = self.keys[key]
        i = e["id"]
        if kind == "decision":
            python, fallback = replay(e)
            same = None if python is None else python == e.get("lua") and fallback == e.get("fallback")
            e.update(python=python, python_fallback=fallback, match=same)
            previous = self.rows.get(i, {})
            before = e.get("before", {})
            if "policies" in e:
                self.unlocked[i] = e["policies"]
            if len(e["options"]) > 1:
                self.first_free.setdefault(e["family"], i)
            blocked = e.get("reason") in ("payant", "deja_modifie", "gouvernement_en_transition", "indisponible")
            tile = (e.get("tiles") or {}).get(e.get("bot"))
            self.rows[i] = dict(self.meta, source=self.path.name, id=i, turn=e["turn"], relative=relative,
                                player=e["player"], family=e["family"], entity=e["entity"],
                                count=len(e["options"]), options=e["options"], lua=e.get("lua"), python=python,
                                match=same, fallback=fallback, bot=e.get("bot"), action=None, target=None,
                                attempts=previous.get("attempts", 0), status="inconnu", confirmed=False,
                                delay=None, observed=None, reason=e.get("reason"), evidence=None, tile=tile,
                                revised=e.get("revised"), government=before.get("government"),
                                gold_before=before.get("gold"), gold_after=None, blocked=blocked,
                                first_free=self.first_free.get(e["family"]) == i, new_policies=None)
        elif kind == "order":
            r = self.rows[i]
            r.update(action=e.get("action"), target=e.get("target"), reason=e.get("reason") or r["reason"])
            r["attempts"] += int(bool(r["action"]))
            e["number"] = r["attempts"]
            if e.get("result") is False:
                r["status"] = "refuse"
                self.pending.pop(i, None)
            elif r["action"]:
                r["status"] = "demande"
                self.pending[i] = r
            elif r["family"] == "ECONOMIC" and r["target"] and r["reason"] != "gouvernement_en_transition":
                r["status"] = "a_verifier"
                self.pending[i] = r
            else:
                r["status"] = "sans_ordre"
        elif kind == "observation":
            r = self.pending[i]
            state = e["state"] or {}
            if "gold" in state:
                r["gold_after"] = state["gold"]
            if "policies" in state and i in self.unlocked:
                r["new_policies"] = sorted(set(state["policies"]) - set(self.unlocked[i]))
                e["new_policies"] = r["new_policies"]
            delay = e["turn"] - r["turn"]
            status = outcome(r, state, delay > 0)
            if status:
                r["status"] = status
                if status in ("en_cours", "acheve", "confirme") and not r["confirmed"]:
                    r.update(confirmed=True, delay=delay)
                if status != "en_cours":
                    self.pending.pop(i)
            r.update(observed=e["turn"], evidence=state)
            e["status"] = r["status"]
        self.log(e)

    def export(self):
        rows = list(self.rows.values())
        if rows:
            write_csv(self.path.with_suffix(".csv"), rows)
        write_csv(self.path.with_suffix(".familles.csv"),
                  [summary(f, [r for r in rows if r["family"] == f]) for f in FAMILIES])
        self.log(dict(event="end", errors=self.errors, decisions=len(rows)))
