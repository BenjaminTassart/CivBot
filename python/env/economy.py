"""Arbitrages économiques de Bassin. Une décision par achat ou affectation."""
from dataclasses import replace
from math import ceil
from env.civ6_env import EMPIRE_ITEMS,YIELDS
from env import map_rules as land, online_rules as rules

DATA=land.DATA
PARAM=DATA["economics"]


def amenities(world):
    # Une ressource de luxe ne sert qu'une fois, même avec plusieurs gisements.
    supply=set(world.luxuries)
    for t in world.towns:
        supply.add(land.resource(world.valley.tiles[t.pos]))
    def need(t):
        return ceil(t.pop/PARAM["CITY_POP_PER_AMENITY"])-t.amenities
    for t in world.towns:
        t.amenities=int(t is world.towns[0])
    for key in sorted(supply):
        for t in sorted(world.towns,key=need,reverse=True)[:DATA["luxuries"].get(key,0)]:
            t.amenities+=1
    for t in world.towns:
        score=-need(t)
        for low,high,growth,output in DATA["happiness"]:
            if (low is None or score>=low) and (high is None or score<=high):
                t.growth_factor=1+growth/100
                t.output_factor=1+output/100
                break


def route_yields(destination,policy,logistics=False):
    foreign=destination is None
    keys=["DISTRICT_CITY_CENTER"]
    if not foreign:
        keys.extend(EMPIRE_ITEMS[j] for j in destination.districts)
    result=[sum(DATA["trade"][key].get(name,(0,0))[foreign] for key in keys) for name in YIELDS]
    if logistics and not foreign:
        result[0]+=land.MOD["SURPLUS_LOGISTICS_TRADE_ROUTE_FOOD"]
    if policy=="POLICY_CARAVANSARIES":
        result[4]+=2
    return result


def capacity(world):
    return int("CIVIC_FOREIGN_TRADE" in world.known)+sum(land.capacity(t.built) for t in world.towns)


def trade_plan(world):
    """Le convoi construit la route. Les revenus commencent à la livraison."""
    if len(world.routes)>=capacity(world):
        return None
    taken={a for a,_,_ in world.routes}
    taken.update(u.home.pos for u in world.convoys if u.kind=="trade")
    candidates={}
    limit=PARAM["TRADE_ROUTE_BASE_RANGE"]
    for t in sorted(world.towns,key=lambda x:x.pop):
        if t.pos in taken:
            continue
        reachable=world.valley.paths(t.pos,limit)
        for end in [u.pos for u in world.towns if u is not t]+list(world.valley.partners):
            dest=next((x for x in world.towns if x.pos==end),None)
            if dest is None:
                # Ne jamais envoyer une unité sur le centre étranger.
                near=[p for p in world.valley.around(end) if p in reachable and p!=t.pos]
                if not near:
                    continue
                path=min((world.valley.route(reachable,p) for p in near),key=len)
            elif end in reachable:
                path=world.valley.route(reachable,end)
            else:
                continue
            if len(path)+int(dest is None)>limit:
                continue
            capital=dest is world.towns[0]
            key="FOREIGN" if dest is None else "CAPITAL" if capital else "DOMESTIC"
            yields=route_yields(dest,world.policy,capital and world.logistics)
            value=sum(x*y for x,y in zip(yields,(2,3,3,3,1)))-.15*len(path)-.15*t.pop
            if key not in candidates or candidates[key][0]<value:
                candidates[key]=(value,t,end,path)
    if candidates:
        labels=list(candidates)
        selected=world.choose("TRADE",labels,[candidates[k][0]*.2 for k in labels])
        return candidates[labels[selected]][1:]


def price(world,job):
    production=rules.production_cost(job,world.completed)
    if job==13:
        # Coût variable, cohérent avec la production des négociants du simulateur.
        production=world.trader_cost()
    divisor=PARAM["PURCHASE_DIVISOR"]
    return int(4*production//divisor)*divisor


def invest(world):
    # Même réserve que dans le programme de jeu. Aucun emprunt.
    budget=world.funds-100
    if budget<80:
        return
    offers={}
    for t in world.towns:
        for j in (1,3,4,9,10,12,13,20,21):
            if j in t.built or j==t.job:
                continue
            cost=price(world,j)
            if cost>budget:
                continue
            if j==12:
                if t.crew or t.improved>=4:
                    continue
            elif j==13:
                used=world.idle_traders+len(world.routes)+sum(u.kind=="trade" for u in world.convoys)+sum(u.job==13 for u in world.towns)
                if used>=capacity(world) or len(world.towns)<2:
                    continue
            elif not land.available(j,t.built,world.known,world.valley.tiles[t.pos].river):
                continue
            value={1:1.4 if t.pop+1>=t.housing else .1,3:.5,4:.9,9:.6,10:1.,
                   12:1 if t.improved==0 else .2,13:1.4,20:.7,21:1.1}[j]
            value+=.06*t.pop-.002*cost
            if j not in offers or value>offers[j][0]:
                offers[j]=(value,t,cost)
    if not offers:
        return
    jobs=list(offers)
    choice=world.choose("INVEST",["SAVE"]+[EMPIRE_ITEMS[j] for j in jobs],
                        [.7]+[offers[j][0] for j in jobs])
    if not choice:
        return
    j=jobs[choice-1]
    _,t,cost=offers[j]
    if j==13:
        if not world.send_trader():
            return
    elif j==12:
        t.crew=3+2*(world.policy=="POLICY_SERFDOM")
        world.completed[j]=world.completed.get(j,0)+1
    else:
        t.built.add(j)
        if j in (4,9,10,20):
            world.events.add({4:"bibliotheque",9:"marche",10:"usine",20:"theatre"}[j])
    world.funds-=cost
    world.spent+=cost
    world.purchases.append((world.turn,t.pos,EMPIRE_ITEMS[j],cost))


def worker_target(world,t,choices):
    best={}
    for pos in choices:
        tile=world.valley.tiles[pos]
        if tile.feature=="OASIS":
            continue
        tag="atelier" if tile.land in ("bois","colline") else "verger"
        upgraded=replace(tile,improvement=tag)
        name=land.improvement(upgraded)
        req=DATA["requirements"][name]
        if req and req not in world.known:
            continue
        if name=="FARM" and tile.terrain.startswith(("DESERT","SNOW","TUNDRA")) and tile.feature!="FLOODPLAINS":
            continue
        before=land.plot(tile,t.built,world.known)
        after=land.plot(upgraded,t.built,world.known)
        value=sum(w*(b-a) for a,b,w in zip(before,after,(1.6,2.,.7)))
        value+=2*(pos in t.plots)+DATA["housing"][name]*(t.pop+1>=t.housing)
        value+=2*(tile.resource in DATA["luxuries"] and tile.resource not in world.luxuries)
        value-=.25*world.valley.dist(pos,t.pos)
        if name not in best or value>best[name][0]:
            best[name]=(value,pos)
    if not best:
        return None
    labels=list(best)
    i=world.choose("IMPROVE",labels,[best[k][0] for k in labels])
    return best[labels[i]][1]
