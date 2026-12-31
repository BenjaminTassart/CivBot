"""Barème commun au jeu, aux simulations et aux rapports."""

OBJECTIVE = "economy_v1"


def output(state):
    city = state["cities"][0]
    # La simulation de la capitale seule ne fournit pas de totaux d'empire.
    yields = state.get("empire") or city["yields"]
    # Pondérations d'entraînement, indépendantes du barème de score du jeu.
    # La nourriture excédentaire vaut moins que la croissance réalisée.
    return (yields["production"] + yields["science"] + .8*yields["culture"]
            + .45*state["gold_per_turn"] + 1.5*city["population"] + .35*min(6, city["food_surplus"]))


def reward(before,after,income,surplus):
    # Le terme différentiel se télescope. Produire tôt rapporte plus longtemps.
    return .12*(after-before)+.006*after-.04*max(0,-income)-.12*max(0,-surplus)


def transition(before, after):
    return float(reward(output(before), output(after), after["gold_per_turn"],
                        after["cities"][0]["food_surplus"]))
