"""Vérification locale du cache Gameplay de la dernière partie, sans lancer Civ VI."""
import argparse
from pathlib import Path
import sqlite3

from env import online_rules as rules
from env.civ6_env import EMPIRE_ITEMS


def verify(db):
    checks=[]
    def compare(key,expected,query):
        row=db.execute(query,(key,)).fetchone()
        checks.append((key,expected,row))

    compare("GAMESPEED_ONLINE",(50,),"SELECT CostMultiplier FROM GameSpeeds WHERE GameSpeedType=?")
    for key,value in dict(CITY_GROWTH_THRESHOLD=15,CITY_GROWTH_MULTIPLIER=8,
                          CITY_GROWTH_EXPONENT=1.5,CITY_FOOD_CONSUMPTION_PER_POPULATION=2,
                          CITY_HOUSING_LEFT_50PCT_GROWTH=1,CITY_HOUSING_LEFT_25PCT_GROWTH=0,
                          CITY_HOUSING_LEFT_ZERO_GROWTH=-4,DISTRICT_POPULATION_REQUIRED_PER=3).items():
        compare(key,(value,),"SELECT CAST(Value AS REAL) FROM GlobalParameters WHERE Name=?")
    for index,cost in rules.BUILDINGS.items():
        compare(EMPIRE_ITEMS[index],(cost,),"SELECT Cost FROM Buildings WHERE BuildingType=?")
    for index,(base,step) in rules.UNITS.items():
        compare(EMPIRE_ITEMS[index],(base,step,"COST_PROGRESSION_PREVIOUS_COPIES"),
                "SELECT Cost,CostProgressionParam1,CostProgressionModel FROM Units WHERE UnitType=?")
    compare("UNIT_BUILDER",(3,),"SELECT BuildCharges FROM Units WHERE UnitType=?")
    for key,cost in rules.TECH.items():
        compare("TECH_"+key,(cost,),"SELECT Cost FROM Technologies WHERE TechnologyType=?")
    for key,cost in rules.CIVIC.items():
        compare("CIVIC_"+key,(cost,),"SELECT Cost FROM Civics WHERE CivicType=?")
    for key,value in dict(COLONIZATION_SETTLERPRODUCTION=50,ILKUM_BUILDERPRODUCTION=30,
                          SERFDOM_BUILDERCHARGES=2,CARAVANSARIES_TRADEROUTEGOLD=2).items():
        compare(key,(value,),"SELECT CAST(Value AS REAL) FROM ModifierArguments WHERE ModifierId=? AND Name='Amount'")
    return checks


if __name__=="__main__":
    cache=Path.home()/"AppData/Local/Firaxis Games/Sid Meier's Civilization VI/Cache"
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=cache/"DebugGameplay.sqlite")
    args=parser.parse_args()
    try:
        db=sqlite3.connect(":memory:")
        db.deserialize(args.db.read_bytes())
        checks=verify(db)
    except (OSError,sqlite3.Error) as exc:
        raise SystemExit(f"Lecture du cache impossible — {exc}") from None
    finally:
        db.close()
    failures=[item for item in checks if item[1]!=item[2]]
    for key,expected,found in failures:
        print(f"{key} | attendu {expected} | cache {found}")
    print(f"{len(checks)-len(failures)}/{len(checks)} contrôles conformes")
    raise SystemExit(int(bool(failures)))
