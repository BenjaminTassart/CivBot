"""Extrait les paramètres numériques nécessaires à Bassin, sans modifier le cache."""
import argparse
import json
from pathlib import Path
import sqlite3

from env.civ6_env import EMPIRE_ITEMS
from env.online_rules import BUILDINGS

DATA=Path(__file__).resolve().parents[1]/"env"/"map_data.json"
CACHE=Path.home()/"AppData/Local/Firaxis Games/Sid Meier's Civilization VI/Cache/DebugGameplay.sqlite"


def extract(db):
    result={}
    yields={}
    for category,names in {
        "Terrain":"GRASS GRASS_HILLS PLAINS PLAINS_HILLS COAST OCEAN DESERT DESERT_HILLS TUNDRA TUNDRA_HILLS SNOW SNOW_HILLS",
        "Feature":"FOREST MARSH JUNGLE OASIS REEF FLOODPLAINS",
        "Resource":"RICE WHEAT MAIZE STONE COTTON DEER SHEEP HORSES FISH CRABS WHALES BANANAS COPPER SPICES SALT FURS",
        "Improvement":"FARM MINE QUARRY PLANTATION CAMP PASTURE LUMBER_MILL",
        "Building":"PALACE "+" ".join(EMPIRE_ITEMS[i][9:] for i in BUILDINGS)
    }.items():
        for name in names.split():
            key=category.upper()+"_"+name
            rows=db.execute(f"SELECT YieldType,YieldChange FROM {category}_YieldChanges WHERE {category}Type=?",(key,))
            yields[key]={k[6:].lower():v for k,v in rows if v}
    result["yields"]=yields
    result["trade"]={}
    for district,key,domestic,foreign in db.execute(
        "SELECT DistrictType,YieldType,YieldChangeAsDomesticDestination,YieldChangeAsInternationalDestination FROM District_TradeRouteYields"):
        if district=="DISTRICT_CITY_CENTER" or district in EMPIRE_ITEMS:
            result["trade"].setdefault(district,{})[key[6:].lower()]=[domestic,foreign]
    result["happiness"]=[list(row) for row in db.execute(
        "SELECT MinimumAmenityScore,MaximumAmenityScore,GrowthModifier,NonFoodYieldModifier FROM Happinesses ORDER BY MinimumAmenityScore")]
    result["luxuries"]={k[9:]:n for k,n in db.execute(
        "SELECT ResourceType,Happiness FROM Resources WHERE Happiness>0") if k in yields}
    result["requirements"]={k[12:]:tech for k,tech in db.execute(
        "SELECT ImprovementType,PrereqTech FROM Improvements") if k in yields}
    result["economics"]={k:int(v) for k,v in db.execute(
        "SELECT Name,Value FROM GlobalParameters WHERE Name IN ('CITY_POP_PER_AMENITY','TRADE_ROUTE_BASE_RANGE','TRADE_ROUTE_TURN_DURATION_BASE','PURCHASE_DIVISOR')")}
    result["extra_tech"]={k:v for k,v in db.execute(
        "SELECT TechnologyType,Cost FROM Technologies WHERE TechnologyType IN ('TECH_ARCHERY','TECH_HORSEBACK_RIDING','TECH_CONSTRUCTION')")}
    result["placements"]={}
    for kind in ("Terrain","Feature"):
        for resource,place in db.execute(f"SELECT ResourceType,{kind}Type FROM Resource_Valid{kind}s ORDER BY 1,2"):
            if resource in yields and place in yields:
                result["placements"].setdefault(place,[]).append(resource[9:])
    result["housing"]={k[12:]:h/n for k,h,n in db.execute(
        "SELECT ImprovementType,Housing,TilesRequired FROM Improvements") if k in yields and n}
    result["opening"]={k:cost for k,cost in db.execute(
        "SELECT UnitType,Cost FROM Units WHERE UnitType IN ('UNIT_SCOUT','UNIT_SLINGER')")}
    requirements={}
    for i in list(BUILDINGS)+list(range(14,19)):
        kind="Building" if i in BUILDINGS else "District"
        key=EMPIRE_ITEMS[i]
        req,policy,expense=db.execute(f"SELECT PrereqTech,PrereqCivic,Maintenance FROM {kind}s WHERE {kind}Type=?",(key,)).fetchone()
        prereqs=[r for r in (req,policy) if r]
        if i in BUILDINGS:
            district,river=db.execute("SELECT PrereqDistrict,RequiresAdjacentRiver FROM Buildings WHERE BuildingType=?",(key,)).fetchone()
            if district!="DISTRICT_CITY_CENTER":
                prereqs.append(district)
            prereqs.extend(r[0] for r in db.execute("SELECT PrereqBuilding FROM BuildingPrereqs WHERE Building=?",(key,)))
            if river:
                prereqs.append("RIVER")
        requirements[key]=dict(requires=prereqs,maintenance=expense)
    result["projects"]=requirements
    result["districts"]={}
    for i in range(14,19):
        key=EMPIRE_ITEMS[i]
        base,model,discount=db.execute("SELECT Cost,CostProgressionModel,CostProgressionParam1 FROM Districts WHERE DistrictType=?",(key,)).fetchone()
        if model!="COST_PROGRESSION_NUM_UNDER_AVG_PLUS_TECH":
            raise ValueError(f"Progression inconnue pour {key}")
        result["districts"][key]=[base,discount]
    result["unlock"]=[r[0] for r in db.execute("SELECT COALESCE(PrereqTech,PrereqCivic) FROM Districts WHERE RequiresPopulation=1 AND TraitType IS NULL ORDER BY DistrictType")]
    result["tree_size"]=[db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("Technologies","Civics")]
    result["navigation"]=db.execute("SELECT Cost FROM Technologies WHERE TechnologyType='TECH_CELESTIAL_NAVIGATION'").fetchone()[0]
    result["modifiers"]={}
    for key in ("WATERMILL_ADDRICEFOOD","WATERMILL_ADDWHEATYIELD","WATERMILL_ADDMAIZEYIELD",
                "LIGHTHOUSE_COAST_FOOD","MONUMENT_CULTURE_AT_FULL_LOYALTY",
                "MARKET_TRADE_ROUTE_CAPACITY","LIGHTHOUSE_TRADE_ROUTE_CAPACITY",
                "SURPLUS_LOGISTICS_EXTRA_GROWTH","SURPLUS_LOGISTICS_TRADE_ROUTE_FOOD"):
        result["modifiers"][key]=int(db.execute("SELECT Value FROM ModifierArguments WHERE ModifierId=? AND Name='Amount'",(key,)).fetchone()[0])
    result["adjacency"]={}
    for key in ("District_Gold","District_Science","District_Culture","District_Production","Mountains_Science1",
                "Harbor_Gold","Harbor_City_Gold","River_Gold","Minel_HalfProduction","Quarry_Production"):
        result["adjacency"][key]=list(db.execute("SELECT YieldChange,TilesRequired FROM Adjacency_YieldChanges WHERE ID=?",(key,)).fetchone())
    result["population"]={k:v for k,v in db.execute("SELECT Name,CAST(Value AS INTEGER) FROM GlobalParameters WHERE Name IN ('SCIENCE_PERCENTAGE_YIELD_PER_POP','CULTURE_PERCENTAGE_YIELD_PER_POP','YIELD_FOOD_CITY_TERRAIN_REPLACE','YIELD_PRODUCTION_CITY_TERRAIN_REPLACE')")}
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",type=Path,default=CACHE)
    parser.add_argument("--export",type=Path)
    args=parser.parse_args()
    with sqlite3.connect(":memory:") as db:
        db.deserialize(args.db.read_bytes())
        data=extract(db)
    if args.export:
        args.export.write_text(json.dumps(data,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    elif data!=json.loads(DATA.read_text(encoding="utf-8")):
        raise SystemExit("Le cache diffère du profil. Comparer un export séparé.")
    print("Paramètres vérifiés",len(data["yields"]),"sources de rendement",len(data["projects"]),"projets")
