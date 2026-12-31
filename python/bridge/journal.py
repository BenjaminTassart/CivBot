"""Journal lisible pendant le jeu, conservé même si une session est interrompue."""
from collections import Counter
from datetime import datetime
from pathlib import Path
from env.economic_score import OBJECTIVE


class Journal:
    def __init__(self, profile, steps, folder="logs/parties"):
        root = Path(folder)
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / datetime.now().strftime("partie_%Y%m%d_%H%M%S_%f.txt")
        self.last = None
        self.orders = Counter()
        self.goals = []
        self.turns = 0
        self.pending_cards = set()
        self.write(f"CivBot | {profile} | {steps} tours demandés | barème {OBJECTIVE}")
        print(f"Journal {self.path.resolve()}", flush=True)

    def write(self, text):
        if text.strip().startswith("Cartes demandees "):
            self.pending_cards = set(text.strip().removeprefix("Cartes demandees ").split(","))
        with self.path.open("a", encoding="utf-8") as f:
            print(text, file=f, flush=True)

    def observe(self, data):
        turn = data["turn"]
        if self.last and self.last["turn"] == turn:
            return
        e = data["empire"]
        self.write(f"\nTour {turn} | villes {e['villes']} | population capitale "
                   f"{data['cities'][0]['population']} | guerriers {e['guerriers']} | colons {e['colons']} "
                   f"| production {e['production']:.1f} | science {e['science']:.1f} | culture {e['culture']:.1f}")
        for detail in data.get("details", []):
            if detail:
                self.write("  Observé : " + detail)
        if self.pending_cards:
            active = {s.split()[-1] for s in data.get("details", []) if s.startswith("Carte ")}
            missing = self.pending_cards - active
            self.write("  Cartes non confirmées : " + ", ".join(sorted(missing)) if missing
                       else "  Cartes demandées confirmées dans le gouvernement")
            self.pending_cards.clear()
        if self.last:
            old = self.last["empire"]
            for key in ("villes","guerriers","colons"):
                if old[key] != e[key]:
                    self.write(f"  Variation {key} {e[key]-old[key]:+d}")
            for name in sorted(set(data["unlocks"]) - set(self.last["unlocks"])):
                self.write(f"  Eurêka obtenu {name[7:]}" if name.startswith("EUREKA_") else f"  Débloqué {name}")
            if old["chantier"] and old["chantier"] != e["chantier"]:
                self.write("  Chantier précédent terminé ou interrompu")
        for t, label, ok in [
            (25,"culture ≥ 20", e["culture"] >= 20),
            (30,"au moins 4 villes", e["villes"] >= 4),
            (44,"Féodalité avant T45", bool(data["civics_unlocked"]["CIVIC_FEUDALISM"])),
            (55,"production > 250", e["production"] > 250),
            (60,"science > 200", e["science"] > 200),
            (60,"production > 450 et science > 250", e["production"] > 450 and e["science"] > 250)]:
            if turn == t:
                goal = f"T{t} {label} — " + ("atteint" if ok else "non atteint")
                self.goals.append(goal)
                self.write("  " + goal)
        self.last = data

    def summary(self):
        self.write(f"\nBILAN | {self.turns} tours confirmés")
        for item, count in self.orders.items():
            self.write(f"  {item} × {count}")
        for goal in self.goals:
            self.write("  " + goal)
        self.write("Fin du journal. Les ordres et les résultats observés sont indiqués séparément.")
