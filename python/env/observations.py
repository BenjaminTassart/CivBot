"""Encodage commun à la capitale simulée et à FireTuner."""
from math import hypot

V1 = "v1"
V2 = "v2"
BUILDINGS = ("BUILDING_GRANARY", "BUILDING_MONUMENT", "BUILDING_WATER_MILL",
             "BUILDING_LIBRARY", "BUILDING_ANCIENT_WALLS", "BUILDING_MARKET",
             "BUILDING_WORKSHOP", "BUILDING_LIGHTHOUSE", "BUILDING_AMPHITHEATER",
             "BUILDING_UNIVERSITY")
YIELDS = ("food", "production", "culture", "science", "gold")
EMPIRE = ("villes", "production", "science", "culture", "colons", "batisseurs")
BASE = 10
EXTRA = 1 + len(BUILDINGS) + 4  # temps restant, bâtiments, nombre de cases et trois totaux


def size(version, actions, empire):
    if version not in (V1, V2):
        raise ValueError(f"Format d'observation inconnu : {version}")
    return BASE + (EXTRA if version == V2 else 0) + actions + (7 if empire else 0)


def scale(value, reference):
    """Conserver le signe et la progression au-delà des valeurs courantes."""
    return value / hypot(reference, value)


def encode(raw, empire, elapsed, horizon, version):
    city = raw["cities"][0]
    rates = city["yields"]
    guilds = float(raw.get("civics_unlocked", {}).get("CIVIC_GUILDS", False))
    if version == V1:
        # Relecture exacte des archives historiques et témoin du comparatif.
        values = [raw["turn"]/250, city["population"]/15, city["food_surplus"]/6,
                  raw["gold_per_turn"]/20, guilds]
        values.extend(rates[k]/15 for k in YIELDS)
    else:
        # Échelles arrondies à partir des distributions de 32 parties de 60 tours.
        values = [elapsed/horizon, scale(city["population"], 8), scale(city["food_surplus"], 7),
                  scale(raw["gold_per_turn"], 24), guilds]
        values.extend(scale(rates[k], s) for k, s in zip(YIELDS, (21, 19, 7, 8, 10)))
        values.append((horizon-elapsed)/horizon)
        built = city.get("buildings", ())
        values.extend(float(name in built) for name in BUILDINGS)
        count, food, production, gold = city.get("neighbors", (0, 0, 0, 0))
        values.extend((count/6, scale(food, 14), scale(production, 16), scale(gold, 4)))
    values.extend(raw["action_mask"])
    if empire:
        totals = raw["empire"]
        if version == V1:
            values.extend(totals.get(k, 0)/s for k, s in zip(EMPIRE, (10, 150, 100, 80, 3, 5)))
        else:
            values.extend(scale(totals.get(k, 0), s) for k, s in zip(EMPIRE, (8, 70, 22, 26, 2, 4)))
        values.append(float("TECH_CURRENCY" in raw.get("unlocks", ())))
    return values
