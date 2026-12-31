"""Règles de production et de fondation communes à Bassin V2 et aux témoins."""


def first_legal(labels, priorities):
    return next((labels.index(item) for item in priorities if item in labels), 0)


def production(labels, turn, cities):
    """Expansion en début de partie, puis commerce, science et production."""
    expansion = ("UNIT_SETTLER",) if turn <= 38 and cities < 6 else ()
    return first_legal(labels, expansion + (
        "UNIT_TRADER", "BUILDING_GRANARY", "UNIT_BUILDER", "DISTRICT_CAMPUS",
        "BUILDING_LIBRARY", "DISTRICT_COMMERCIAL_HUB", "BUILDING_MARKET",
        "DISTRICT_INDUSTRIAL_ZONE", "BUILDING_WORKSHOP", "BUILDING_UNIVERSITY",
        "BUILDING_WATER_MILL", "DISTRICT_THEATER", "BUILDING_AMPHITHEATER"))


def manual_index(world, group, labels, priors):
    if group == "SITE":
        return max(range(len(priors)), key=priors.__getitem__)
    if group in ("CITY_NEW", "CITY_GROWN"):
        return production(labels, world.turn, len(world.towns))
    raise ValueError(f"Groupe hors des règles de production et fondation : {group}")


def productions_and_sites(world, town, group, options, labels, priors):
    """Choix non forcé sans mise à jour des préférences apprises."""
    # Même consommation du générateur que le témoin « règles » du lot 5.
    world.rng.random()
    return manual_index(world, group, labels, priors)
