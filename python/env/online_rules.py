"""Paramètres du profil BOT, Gathering Storm en ligne. Sources dans README."""

# Coûts standard de la base Gameplay, avant le multiplicateur de vitesse.
BUILDINGS = {1:65, 2:60, 3:80, 4:90, 9:120, 10:195, 19:120, 20:150, 21:250}
UNITS = {11:(80,30), 12:(50,4)}
TECH = dict(POTTERY=25, ANIMAL_HUSBANDRY=25, MINING=25, SAILING=50,
            ASTROLOGY=50, IRRIGATION=50, WRITING=50, MASONRY=80, THE_WHEEL=80,
            CURRENCY=120, SHIPBUILDING=200, ENGINEERING=200, APPRENTICESHIP=300,
            EDUCATION=390, INDUSTRIALIZATION=930)
CIVIC = dict(CODE_OF_LAWS=20, CRAFTSMANSHIP=40, FOREIGN_TRADE=40,
             STATE_WORKFORCE=70, EARLY_EMPIRE=70, GAMES_RECREATION=110,
             POLITICAL_PHILOSOPHY=110, DRAMA_POETRY=110, DEFENSIVE_TACTICS=175,
             FEUDALISM=300, CIVIL_SERVICE=300, GUILDS=420)


def online(cost):
    return int(cost*50/100)


def production_cost(job,completed):
    if job in UNITS:
        base,step=UNITS[job]
        return online(base+step*completed.get(job,0))
    if job in BUILDINGS:
        return online(BUILDINGS[job])
    # Les quartiers et le négociant suivent des progressions distinctes.
    return None


def production_bonus(job,policy):
    if job==11 and policy=="POLICY_COLONIZATION":
        return .50
    if job==12 and policy=="POLICY_ILKUM":
        return .30
    return 0.


def growth_cost(population):
    n=population-1
    return online(15+8*n+n**1.5)


def growth_ratio(population,housing):
    room=housing-population
    if room>=2:
        return 1.
    if room==1:
        return .5
    return .25 if room>=-4 else 0.


def district_limit(population):
    return 1+(population-1)//3
