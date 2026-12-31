"""Objectif commun aux simulations économiques et aux essais hybrides."""


def output(empire,city,income):
    # Pondérations d'entraînement, indépendantes du barème de score du jeu.
    # La nourriture excédentaire vaut moins que la croissance réalisée.
    return (empire["production"]+empire["science"]+.8*empire["culture"]
            +.45*income+1.5*city.population+.35*min(6,city.food_surplus))


def reward(before,after,income,surplus):
    # Le terme différentiel se télescope. Produire tôt rapporte plus longtemps.
    return .12*(after-before)+.006*after-.04*max(0,-income)-.12*max(0,-surplus)
