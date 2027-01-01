"""Règles communes à Bassin V2 et aux témoins expérimentaux."""


RESEARCH = {
    "TECH": ("TECH_POTTERY", "TECH_MINING", "TECH_WRITING", "TECH_CURRENCY",
             "TECH_ANIMAL_HUSBANDRY", "TECH_IRRIGATION", "TECH_APPRENTICESHIP"),
    "CIVIC": ("CIVIC_CODE_OF_LAWS", "CIVIC_FOREIGN_TRADE", "CIVIC_EARLY_EMPIRE",
              "CIVIC_CRAFTSMANSHIP", "CIVIC_STATE_WORKFORCE", "CIVIC_POLITICAL_PHILOSOPHY"),
}
PRIORITIES = {
    **RESEARCH,
    "SLOT_ECONOMIC_EXPAND": ("POLICY_COLONIZATION", "POLICY_URBAN_PLANNING"),
    "SLOT_ECONOMIC_WORK": ("POLICY_ILKUM", "POLICY_URBAN_PLANNING"),
    "SLOT_ECONOMIC_BASE": ("POLICY_URBAN_PLANNING",),
}


def priority_choice(labels, priorities):
    """Renvoie l’indice et indique si aucune priorité explicite ne convenait."""
    for name in priorities:
        if name in labels:
            return labels.index(name), False
    return 0, True


def first_legal(labels, priorities):
    return priority_choice(labels, priorities)[0]


PRODUCTION = (
        "UNIT_TRADER", "BUILDING_GRANARY", "UNIT_BUILDER", "DISTRICT_CAMPUS",
        "BUILDING_LIBRARY", "DISTRICT_COMMERCIAL_HUB", "BUILDING_MARKET",
        "DISTRICT_INDUSTRIAL_ZONE", "BUILDING_WORKSHOP", "BUILDING_UNIVERSITY",
        "BUILDING_WATER_MILL", "DISTRICT_THEATER", "BUILDING_AMPHITHEATER")


def production_priorities(turn, cities):
    expansion = ("UNIT_SETTLER",) if turn <= 38 and cities < 6 else ()
    return expansion + PRODUCTION


def production(labels, turn, cities):
    """Expansion en début de partie, puis commerce, science et production."""
    return first_legal(labels, production_priorities(turn, cities))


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
