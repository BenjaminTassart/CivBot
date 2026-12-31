"""Adaptation des données Gameplay à la carte simplifiée de Bassin."""
import json
from pathlib import Path
from env.civ6_env import EMPIRE_ITEMS,YIELDS

DATA=json.loads(Path(__file__).with_name("map_data.json").read_text(encoding="utf-8"))
MOD=DATA["modifiers"]
POP=DATA["population"]
TERRAIN={"plaine":"PLAINS","bois":"PLAINS","rive":"GRASS","colline":"PLAINS_HILLS","lac":"COAST"}
MILL={"RICE":"WATERMILL_ADDRICEFOOD","WHEAT":"WATERMILL_ADDWHEATYIELD","MAIZE":"WATERMILL_ADDMAIZEYIELD"}
SOURCES={k:tuple(v.get(name,0) for name in YIELDS) for k,v in DATA["yields"].items()}


def resource(tile):
    if tile.resource=="fruit":
        return "RICE" if tile.land=="rive" else "WHEAT"
    if tile.resource=="minerai":
        return "STONE"
    if tile.resource=="fete":
        return "COTTON"
    return tile.resource


def terrain_map(valley,fertile,rng):
    """Conserver les reliefs de Bassin et éviter le blé en forêt ou sur colline."""
    for pos,t in valley.tiles.items():
        if t.land=="crete":
            continue
        t.terrain=TERRAIN[t.land]
        if t.land=="bois":
            t.feature="FOREST"
            t.terrain="GRASS" if fertile else "PLAINS"
            t.resource="DEER" if t.resource else ""
        elif t.land=="colline":
            t.terrain="GRASS_HILLS" if fertile or t.resource=="minerai" else "PLAINS_HILLS"
            if t.resource and t.resource!="minerai":
                t.resource="SHEEP"
        elif t.land=="plaine" and t.resource=="minerai":
            t.terrain="GRASS"
        elif t.resource=="fete" and rng.random()<.25:
            t.resource="MAIZE"
    # Deux archétypes déduits des rapports, sans reproduire les cartes.
    center=valley.tiles[0,0]
    center.terrain="PLAINS_HILLS" if fertile else "GRASS"
    if fertile:
        rice=valley.tiles[1,0]
        rice.terrain, rice.feature, rice.resource="GRASS","MARSH","RICE"
    else:
        valley.tiles[-1,0].terrain="PLAINS_HILLS"
        valley.tiles[-1,0].resource=""


def improvement(tile):
    if not tile.improvement:
        return ""
    return {"STONE":"QUARRY","COTTON":"PLANTATION","DEER":"CAMP","SHEEP":"PASTURE",
            "SPICES":"PLANTATION","BANANAS":"PLANTATION","FURS":"CAMP","HORSES":"PASTURE",
            "COPPER":"MINE","SALT":"MINE"}.get(
        resource(tile),"LUMBER_MILL" if tile.land=="bois" else
        "MINE" if tile.improvement=="atelier" else "FARM")


def plot(tile,built=(),known=()):
    if tile.district or tile.land=="crete":
        return 0,0,0
    f,p,_,_,g=SOURCES["TERRAIN_"+(tile.terrain or TERRAIN[tile.land])]
    res=resource(tile)
    work=improvement(tile)
    feature=tile.feature or ("FOREST" if tile.land=="bois" else "")
    if feature and not (feature=="MARSH" and work=="FARM"):
        y=SOURCES["FEATURE_"+feature]
        f+=y[0]
        p+=y[1]
    if res:
        y=SOURCES["RESOURCE_"+res]
        f+=y[0]
        p+=y[1]
        g+=y[4]
    if work:
        y=SOURCES["IMPROVEMENT_"+work]
        f+=y[0]
        p+=y[1]
        g+=y[4]
        if work=="MINE":
            p+=int("TECH_APPRENTICESHIP" in known)+int("TECH_INDUSTRIALIZATION" in known)
        if work=="PLANTATION" and "CIVIC_FEUDALISM" in known:
            f+=1
    if 3 in built and res in MILL:
        f+=MOD[MILL[res]]
    if 19 in built and tile.land in ("lac","mer"):
        f+=MOD["LIGHTHOUSE_COAST_FOOD"]
    return f,p,g


def available(job,built,known,river):
    for key in DATA["projects"][EMPIRE_ITEMS[job]]["requires"]:
        if key=="RIVER":
            if not river:
                return False
        elif key.startswith(("TECH_","CIVIC_")):
            if key not in known:
                return False
        elif EMPIRE_ITEMS.index(key) not in built:
            return False
    return True


def city(t,capital):
    values=[0,0,t.pop*POP["CULTURE_PERCENTAGE_YIELD_PER_POP"]/100,
            t.pop*POP["SCIENCE_PERCENTAGE_YIELD_PER_POP"]/100,0]
    if capital:
        values=[x+y for x,y in zip(values,SOURCES["BUILDING_PALACE"])]
    for j in t.built:
        key=EMPIRE_ITEMS[j]
        if key in SOURCES:
            values=[x+y for x,y in zip(values,SOURCES[key])]
        values[4]-=DATA["projects"][key]["maintenance"]
    if 2 in t.built:  # Bassin ne simule pas encore les révoltes.
        values[2]+=MOD["MONUMENT_CULTURE_AT_FULL_LOYALTY"]
    return values


def capacity(built):
    if 9 in built:
        return MOD["MARKET_TRADE_ROUTE_CAPACITY"]
    return MOD["LIGHTHOUSE_TRADE_ROUTE_CAPACITY"] if 19 in built else 0


def district_cost(job,known,towns):
    base,discount=DATA["districts"][EMPIRE_ITEMS[job]]
    nt,nc=DATA["tree_size"]
    progress=max(100*sum(k.startswith("TECH_") for k in known)//nt,
                 100*sum(k.startswith("CIVIC_") for k in known)//nc)
    price=base*(100+9*min(100,progress))//100
    unlocked=sum(k in known for k in DATA["unlock"])
    finished=sum(len(t.districts) for t in towns)
    placed=sum((job in t.districts)+(t.job==job) for t in towns)
    if unlocked and finished>=unlocked and placed*unlocked<finished:
        price=price*(100-discount)//100
    return price//2


def adjacency(valley,q,j,around):
    def bonus(key,n):
        amount,required=DATA["adjacency"][key]
        return n//required*amount
    centers=sum(p in valley.centers for p in around)
    tiles=[valley.tiles[p] for p in around if p in valley.tiles]
    key={14:"Science",15:"Gold",16:"Production",17:"Culture",18:"Gold"}[j]
    result=bonus("District_"+key,centers+sum(bool(t.district) for t in tiles))
    if j==14:
        result+=bonus("Mountains_Science1",sum(t.land=="crete" for t in tiles))
    elif j==15:
        result+=bonus("River_Gold",int(valley.tiles[q].land=="rive" or valley.tiles[q].river))
        result+=bonus("Harbor_Gold",sum(t.district==18 for t in tiles))
    elif j==16:
        result+=bonus("Quarry_Production",sum(improvement(t)=="QUARRY" for t in tiles))
        result+=bonus("Minel_HalfProduction",sum(improvement(t)=="MINE" for t in tiles))
    elif j==18:
        result+=bonus("Harbor_City_Gold",centers)
    return result
