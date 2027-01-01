"""Bassin V2. Modèle économique original, sans interface ni processus du jeu."""
from dataclasses import dataclass, field
import numpy as np
from env.bassin import Basin, BasinEnv, Town, PROJECTS, DISTRICTS, REQUIRES, GATES
from env.civ6_env import Civ6Env, EMPIRE_ITEMS, YIELDS
from env.manual import PRIORITIES, first_legal, productions_and_sites
from env.observations import V2
from env.valley import Valley
from env.continents import Continents
from env import map_rules as land
from env import economy as eco
from env import online_rules as rules

# Branche, prérequis, points, événement qui donne une réduction.
SCIENCE={
    "MINING":("",25,"mine"), "POTTERY":("",22,"verger"),
    "ANIMAL_HUSBANDRY":("",23,"fruit"), "WRITING":("POTTERY",34,"contact"),
    "IRRIGATION":("POTTERY",32,"verger"), "THE_WHEEL":("MINING",37,"mine"),
    "CURRENCY":("WRITING",52,"route"), "ENGINEERING":("THE_WHEEL",55,"bourg3"),
    "MASONRY":("MINING",28,"colline"), "APPRENTICESHIP":("CURRENCY",74,"mines2"),
    "EDUCATION":("WRITING",95,"bibliotheque"), "INDUSTRIALIZATION":("APPRENTICESHIP",125,"usine"),
    "ASTROLOGY":("",27,"rive"), "SAILING":("",23,"lac"), "SHIPBUILDING":("SAILING",58,"port")}
CULTURE={
    "CODE_OF_LAWS":("",12,""), "CRAFTSMANSHIP":("CODE_OF_LAWS",24,"amenagements2"),
    "FOREIGN_TRADE":("CODE_OF_LAWS",28,"contact"), "EARLY_EMPIRE":("FOREIGN_TRADE",37,"habitants6"),
    "STATE_WORKFORCE":("CRAFTSMANSHIP",33,"quartier"),
    "POLITICAL_PHILOSOPHY":("STATE_WORKFORCE",54,"bourg3"),
    "GAMES_RECREATION":("EARLY_EMPIRE",51,"fete"), "DEFENSIVE_TACTICS":("GAMES_RECREATION",57,"route"),
    "FEUDALISM":("DEFENSIVE_TACTICS",83,"vergers3"), "GUILDS":("FEUDALISM",100,"marche"),
    "DRAMA_POETRY":("EARLY_EMPIRE",52,"theatre"), "CIVIL_SERVICE":("POLITICAL_PHILOSOPHY",70,"habitants12")}


@dataclass
class Borough(Town):
    pos: tuple=(0,0)
    plots: list=field(default_factory=list)
    districts: dict=field(default_factory=dict)
    governor: str=""
    amenities: int=0
    housing: int=0
    target: tuple | None=None
    cost: float=0
    improved_housing: float=0
    growth_factor: float=1.
    output_factor: float=1.


@dataclass
class Trip:
    kind: str
    home: Borough
    dest: tuple
    path: list
    pm: int=0


class BasinV2(Basin):
    def __init__(self,horizon,profile=None,*,manual_institutions=True):
        super().__init__(horizon)
        self.settings=profile or {"economy":6}
        self.profile=self.settings
        self.secondary=productions_and_sites
        self.manual_institutions=manual_institutions

    def choose(self,group,labels,priors):
        if not self.manual_institutions or group not in PRIORITIES or len(labels)==1:
            return super().choose(group,labels,priors)
        # Comme dans regles_TDC, préserver le flux aléatoire des autres familles
        # sans attribuer un gradient de politique à une décision imposée.
        self.rng.random()
        return first_legal(labels,PRIORITIES[group])

    def start(self,rng):
        self.rng=np.random.default_rng(int(rng.integers(2**32)))
        self.globe=self.settings.get("economy",1)>=5
        self.economic=self.settings.get("economy",1)>=6
        if not self.globe:
            self.valley=Valley(rng)
        self.weather=rng.choice([-1,0,1],size=self.horizon//5+2)
        variants=self.settings.get("starts",{})
        self.profile=self.settings
        if variants:
            keys=sorted(variants)
            self.profile=variants[keys[int(rng.integers(len(keys)))]]
        if self.globe:
            seed=int(rng.integers(2**63))
            self.valley=Continents(seed,self.profile.get("kind")=="fertile",**self.settings.get("climate",{}))
        self.online=self.profile.get("economy",1)>=3
        self.detailed=self.valley.detailed=self.profile.get("economy",1)>=4
        self.science=SCIENCE
        if self.detailed:
            if not self.globe:
                land.terrain_map(self.valley,self.profile.get("kind")=="fertile",rng)
            self.science=dict(SCIENCE,CELESTIAL_NAVIGATION=("SAILING",land.DATA["navigation"],""))
        self.completed={}
        self.spent=0
        self.purchases=[]
        self.luxuries=set()
        self.idle_traders=0
        self.net_income=0.
        if self.economic:
            tech=land.DATA["extra_tech"]
            self.science.update(ARCHERY=("ANIMAL_HUSBANDRY",tech["TECH_ARCHERY"],""),
                                HORSEBACK_RIDING=("ARCHERY",tech["TECH_HORSEBACK_RIDING"],""),
                                CONSTRUCTION=("HORSEBACK_RIDING",tech["TECH_CONSTRUCTION"],""))
        self.logistics=False
        self.towns=[Borough(int(self.fresh_water((0,0))),0,0)]
        if self.detailed:
            self.towns[0].built.add(2)  # Départ antique de Trajan
        self.convoys=[]
        self.routes=[]
        self.envoys={p:0 for p in self.valley.partners}
        self.turn=1
        self.funds=self.lab=self.council=self.faith=0
        self.known=set()
        self.events=set()
        self.boosts=set()
        self.focus={}
        self.policy=self.pantheon=""
        self.decisions=[]
        self.new_policy=True
        self.prepare()
        return self.snapshot()

    def legacy_yields(self,t,zone,used):
        tiles=[(q,*self.valley.tiles[q].yields()) for q in zone if q not in used]
        tiles.sort(key=lambda a:a[1]*(1.25 if t.pop<3 else .85)+a[2],reverse=True)
        food=1.0
        prod=4.5 if t is self.towns[0] else 1.0
        for q,f,p in tiles[:t.pop]:
            used.add(q)
            t.plots.append(q)
            food+=f
            prod+=p
            tile=self.valley.tiles[q]
            self.events.update([tile.land,tile.resource])
            food+=.5*(tile.resource=="fruit" and "TECH_ANIMAL_HUSBANDRY" in self.known)
            food+=.5*(tile.improvement=="verger" and "TECH_IRRIGATION" in self.known)
            prod+=.5*(tile.improvement=="atelier" and "TECH_MINING" in self.known)
            prod+=.5*(tile.land=="colline" and "TECH_MASONRY" in self.known)
            if self.pantheon=="sources" and tile.land=="rive":
                food+=1
            if self.pantheon=="artisans" and tile.improvement:
                prod+=.6
        food+=float(self.weather[(self.turn-1)//5])*(.25 if t.water else .6)
        values=[food,prod,.5*t.pop+2*(t is self.towns[0]),.75*t.pop+2.5*(t is self.towns[0]),
                1+t.pop+3*(t is self.towns[0])]
        for j in t.built:
            for k,v in enumerate(PROJECTS[j][1:]):
                values[k]+=v*(.55 if j in DISTRICTS else 1)
        return values

    def worked_yields(self,t,zone,used):
        values=land.city(t,t is self.towns[0])
        center=land.plot(self.valley.tiles[t.pos])
        values[0]+=max(land.POP["YIELD_FOOD_CITY_TERRAIN_REPLACE"],center[0])
        values[1]+=max(land.POP["YIELD_PRODUCTION_CITY_TERRAIN_REPLACE"],center[1])
        values[4]+=center[2]
        water=[q for q in self.valley.area(t.pos,2) if q in self.valley.tiles and self.valley.tiles[q].land in ("lac","mer","ocean")
               and q not in self.valley.excluded
               and not self.valley.tiles[q].district and q not in self.valley.reserved]
        tiles=[(q,*land.plot(self.valley.tiles[q],t.built,self.known)) for q in zone+water if q not in used]
        weight=1.35 if self.profile.get("kind")=="fertile" else (1.1 if t.pop>1 else .95)
        tiles.sort(key=lambda a:a[1]*weight+a[2]+a[3]*.4,reverse=True)
        for q,f,p,g in tiles[:t.pop]:
            used.add(q)
            t.plots.append(q)
            tile=self.valley.tiles[q]
            self.events.update([tile.land,tile.resource])
            values[0]+=f
            values[1]+=p
            values[4]+=g
        return values

    def prepare(self):
        # Chaque citoyen ne travaille qu'une case et chaque case n'a qu'un titulaire.
        used=set()
        self.rates_now=[]
        self.adjacencies={}
        if self.economic:
            eco.amenities(self)
        # Le profil historique reste rejouable pour les comparaisons.
        smooth=self.profile.get("economy",1)>=2
        phase=max(0.,min(2.,(self.turn-11.5)/20))
        left=min(1,int(phase))
        rates={}
        for name,factors in self.profile.get("rates",{}).items():
            rates[name]=(factors[left]+(phase-left)*(factors[left+1]-factors[left])
                         if smooth else factors[min(2,(self.turn-1)//20)])
        for t in self.towns:
            t.plots=[]
            zone=self.valley.zone(t.pos)
            t.housing=3+2*t.water+2*(1 in t.built)+(3 in t.built)+t.improved//2
            if self.online:
                t.housing=(5 if t.water else 2)+(t is self.towns[0])+2*(1 in t.built)
                if self.globe and not t.water and any(n in self.valley.tiles and self.valley.tiles[n].land=="mer"
                                                      for n in self.valley.around(t.pos)):
                    t.housing+=1
                t.housing+=(19 in t.built)+(21 in t.built)+(int(t.improved_housing) if self.detailed else t.improved//2)
            if not self.economic:
                t.amenities=1+(17 in t.built)+("CIVIC_GAMES_RECREATION" in self.known)
                t.amenities+=sum(self.valley.tiles[p].resource in ("fete","COTTON","SALT","FURS","SPICES") for p in zone)
            values=self.worked_yields(t,zone,used) if self.detailed else self.legacy_yields(t,zone,used)
            for j,q in t.districts.items():
                bonus=self.valley.adjacency(q,j)
                self.adjacencies[q]=bonus
                values[{14:3,15:4,16:1,17:2,18:4}[j]]+=bonus
            for a,b,until in self.routes:
                if self.economic:
                    if a==t.pos:
                        target=next((city for city in self.towns if city.pos==b),None)
                        bonus=eco.route_yields(target,self.policy,self.logistics and target is self.towns[0])
                        values=[x+y for x,y in zip(values,bonus)]
                    continue
                if a==t.pos:
                    values[0]+=1
                    if self.logistics and b==self.towns[0].pos:
                        values[0]+=land.MOD["SURPLUS_LOGISTICS_TRADE_ROUTE_FOOD"]
                    values[1]+=1+(not self.online and self.policy=="POLICY_CARAVANSARIES")
                    if self.online and self.policy=="POLICY_CARAVANSARIES":
                        values[4]+=2
                    values[4]+=self.valley.dist(a,b)*.5
                if b==t.pos:
                    values[4]+=2
            for pos,n in self.envoys.items():
                if n:
                    k={"ecoles":3,"arts":2,"ateliers":1}[self.valley.partners[pos]]
                    values[k]+=(t is self.towns[0])+.5*(n>=3)+.5*(n>=6)
            values[1]+=(self.policy=="POLICY_URBAN_PLANNING")+(t.governor=="atelier")*2
            if not self.detailed:
                values[1]+=.5*(18 in t.built and "TECH_SHIPBUILDING" in self.known)
                values[4]+=(18 in t.built and "TECH_SAILING" in self.known)
                values[2]+=(17 in t.built and "CIVIC_DRAMA_POETRY" in self.known)
                values[2]+=.5*("CIVIC_CIVIL_SERVICE" in self.known and bool(t.governor))
                values[4]+=.5*("CIVIC_GUILDS" in self.known)*len(t.districts)
                values[1]+=.5*("TECH_INDUSTRIALIZATION" in self.known)*t.improved
            values[3]+=(t.governor=="savoir")*t.pop*.45
            values[2]+=(self.pantheon=="memoire")*.75
            values[4]+=(self.policy=="POLICY_GOD_KING")
            morale=t.output_factor if self.economic else max(.65,1-.08*max(0,t.pop//2-t.amenities))
            for k,name in enumerate(YIELDS):
                if k:
                    values[k]*=morale
                factor=rates.get(name,1.)
                if k==0:
                    values[k]=2*t.pop+(values[k]-2*t.pop)*factor
                else:
                    values[k]*=factor
            self.rates_now.append(values)
        self.totals=[sum(col) for col in zip(*self.rates_now)]
        self.legal=self.options(self.towns[0])

    def fresh_water(self,q):
        tile=self.valley.tiles[q]
        return tile.river or tile.land=="rive" or tile.feature=="OASIS" or (self.online and any(
            n in self.valley.tiles and (self.valley.tiles[n].land=="lac" or self.valley.tiles[n].feature=="OASIS")
            for n in self.valley.around(q)))

    def sites_for(self,t):
        parent=self.valley.paths(t.pos,7)
        occupied=self.valley.centers | set(self.valley.partners) | self.valley.rivals | {u.dest for u in self.convoys if u.kind=="pioneer"}
        candidates=[]
        for q in parent:
            tile=self.valley.tiles[q]
            if tile.district or q in self.valley.reserved or any(self.valley.dist(q,b)<4 for b in occupied):
                continue
            fresh=int(self.fresh_water(q))
            near=[self.valley.tiles[x] for x in self.valley.around(q) if x in self.valley.tiles and self.valley.tiles[x].cost]
            if len(near)<3:
                continue
            f,p=map(sum,zip(*(land.plot(a)[:2] if self.detailed else a.yields() for a in near)))
            path=self.valley.route(parent,q)
            label=("FRESH" if fresh else "DRY")+("_NEAR" if len(path)<=3 else "_FAR")
            label+=("_PROD" if p>=6 else "_LOW")+("_FOOD" if f>=9 else "_LEAN")
            score=.14*(f+p)+fresh-.23*sum(self.valley.tiles[x].cost for x in path)
            candidates.append((score,label,q,path))
        return sorted(candidates,reverse=True)[:6]

    def options(self,t):
        if t.job:
            return [0]
        busy={u.dest for u in self.convoys}
        busy.update(p for u in self.towns for p in u.plots if u is not t)
        projects=[]
        if self.detailed and t is self.towns[0]:
            projects.extend(j for j in (6,7) if j not in self.completed)
        for j in PROJECTS:
            if j in t.built:
                continue
            if self.detailed:
                center=self.valley.tiles[t.pos]
                if j not in (11,12,13) and not land.available(j,t.built,self.known,center.river or center.land=="rive"):
                    continue
                if j==13:
                    capacity=int("CIVIC_FOREIGN_TRADE" in self.known)+sum(land.capacity(x.built) for x in self.towns)
                    traders=len(self.routes)+sum(u.kind=="trade" for u in self.convoys)+sum(x.job==13 for x in self.towns)
                    if traders+self.idle_traders>=capacity:
                        continue
            elif (j in GATES and GATES[j] not in self.known) or (j in REQUIRES and REQUIRES[j] not in t.built):
                continue
            if j in DISTRICTS and (len(t.districts)>=(rules.district_limit(t.pop) if self.online else 1+t.pop//3) or
                                   self.valley.district(t.pos,j,busy) is None):
                continue
            if j==11 and (t.pop<2 or len(self.towns)>=12 or
                          sum(u.kind=="pioneer" for u in self.convoys)+sum(u.job==11 for u in self.towns)>=2):
                continue
            if j==12 and (t.improved>=4 or t.crew):
                continue
            if j==13 and (len(self.towns)<2 or any(a==t.pos for a,_,_ in self.routes)
                          or any(u.kind=="trade" and u.home is t for u in self.convoys)):
                continue
            projects.append(j)
        return projects or [0]

    def trader_cost(self):
        return PROJECTS[13][0]*self.profile.get("costs",{}).get("UNIT_TRADER",1.)

    def send_trader(self):
        plan=eco.trade_plan(self)
        if not plan:
            return False
        origin,end,path=plan
        self.convoys.append(Trip("trade",origin,end,path))
        return True

    def project_cost(self,j):
        """Même coût pour comparer les projets et lancer le chantier."""
        if self.detailed and j in DISTRICTS:
            return land.district_cost(j,self.known,self.towns)
        if self.detailed and j in (6,7):
            return rules.online(land.DATA["opening"][EMPIRE_ITEMS[j]])
        fixed=rules.production_cost(j,self.completed) if self.online else None
        if fixed is not None:
            return fixed
        base=PROJECTS[j][0]
        if j==11:
            base+=6*len(self.towns)
        return base*self.profile.get("costs",{}).get(EMPIRE_ITEMS[j],1.)

    def assign(self,t,j):
        if not j:
            t.job=0
            return
        # La remise de quartier dépend des chantiers déjà en cours.
        t.cost=self.project_cost(j)
        t.job=j
        if j in DISTRICTS:
            blocked={p for u in self.towns if u is not t for p in u.plots}
            blocked.update(u.dest for u in self.convoys)
            t.target=self.valley.district(t.pos,j,blocked)
            self.valley.reserved.add(t.target)

    def secondary_choice(self,t,group,options,labels,priors):
        if self.secondary is None or len(labels)==1:
            return self.choose(group,labels,priors)
        index=self.secondary(self,t,group,options,labels,priors)
        if not 0<=index<len(options):
            raise ValueError(f"Choix secondaire illégal pour {group}")
        return index

    def finish(self,t):
        j=t.job
        t.work=min(8,t.work-t.cost)
        t.job=0
        if self.detailed and j in (6,7):
            self.completed[j]=1
            return
        if j==11:
            choices=self.sites_for(t)
            if not choices:
                t.work+=t.cost*.5
                return
            i=self.secondary_choice(t,"SITE",choices,[s[1] for s in choices],[s[0] for s in choices])
            _,_,q,path=choices[i]
            self.valley.reserved.add(q)
            self.convoys.append(Trip("pioneer",t,q,path))
            # Le bot choisit Surplus logistiques, qui ne dispense pas de payer l'habitant.
            if self.detailed or t.governor!="intendance":
                t.pop=max(1,t.pop-1)
        elif j==12:
            t.crew=(3+2*(self.policy=="POLICY_SERFDOM") if self.online
                    else 2+int("CIVIC_FEUDALISM" in self.known))
        elif j==13:
            if self.economic:
                if not self.send_trader():
                    self.idle_traders+=1
                return
            parent=self.valley.paths(t.pos,15 if self.globe else None)
            choices=[u.pos for u in self.towns if u is not t and u.pos in parent]
            if choices:
                end=max(choices,key=lambda p:self.valley.dist(t.pos,p)+4*(p==(0,0)))
                self.convoys.append(Trip("trade",t,end,self.valley.route(parent,end)))
        else:
            t.built.add(j)
            if j in DISTRICTS:
                self.valley.reserved.remove(t.target)
                self.valley.tiles[t.target].district=j
                t.districts[j]=t.target
                t.target=None
                self.events.add("quartier")
            event={4:"bibliotheque",9:"marche",10:"usine",17:"theatre",18:"port"}.get(j)
            if event:
                self.events.add(event)
        if self.online and j in rules.UNITS:
            self.completed[j]=self.completed.get(j,0)+1

    def travel(self):
        for t in self.towns:
            if not t.crew or any(u.kind=="worker" and u.home is t for u in self.convoys):
                continue
            parent=self.valley.paths(t.pos,3)
            choices=[q for q in self.valley.zone(t.pos) if q in parent and not self.valley.tiles[q].improvement
                     and all(u.dest!=q for u in self.convoys)]
            if self.economic:
                q=eco.worker_target(self,t,choices)
                if q is None:
                    continue
            elif not choices:
                t.crew=0
                continue
            else:
                q=max(choices,key=lambda p:(p in t.plots,bool(self.valley.tiles[p].resource),-self.valley.dist(t.pos,p)))
            self.convoys.append(Trip("worker",t,q,self.valley.route(parent,q)))
        for u in self.convoys.copy():
            u.pm=self.valley.move(u.path,road=u.kind=="trade")
            if u.path or (not u.pm and u.kind!="trade"):
                continue
            self.convoys.remove(u)
            tile=self.valley.tiles[u.dest]
            if u.kind=="pioneer":
                self.valley.reserved.remove(u.dest)
                self.valley.centers.add(u.dest)
                self.towns.append(Borough(int(self.fresh_water(u.dest)),0,0,pos=u.dest))
                if self.detailed:
                    self.towns[-1].built.add(2)
            elif u.kind=="trade":
                duration=rules.online(eco.PARAM["TRADE_ROUTE_TURN_DURATION_BASE"]) if self.economic else 16
                self.routes.append((u.home.pos,u.dest,self.turn+duration))
                self.events.add("route")
            else:
                u.home.crew-=1
                u.home.improved+=1
                tile.improvement="atelier" if tile.land in ("bois","colline") or tile.resource=="minerai" else "verger"
                if self.detailed:
                    u.home.improved_housing+=land.DATA["housing"][land.improvement(tile)]
                    if tile.resource in land.DATA["luxuries"]:
                        self.luxuries.add(tile.resource)
                self.events.add("mine" if tile.improvement=="atelier" else "verger")
                if sum(t.improved for t in self.towns)>=2:
                    self.events.add("amenagements2")
                count=sum(x.improvement==tile.improvement for x in self.valley.tiles.values())
                if tile.improvement=="atelier" and count>=2:
                    self.events.add("mines2")
                if tile.improvement=="verger" and count>=3:
                    self.events.add("vergers3")
        if self.economic:
            self.idle_traders+=sum(r[2]<=self.turn for r in self.routes)
        self.routes=[r for r in self.routes if r[2]>self.turn]
        while self.idle_traders and self.send_trader():
            self.idle_traders-=1

    def progress(self,tree,group,stock):
        prefix=group+"_"
        options=[prefix+k for k,(req,_,_) in tree.items() if prefix+k not in self.known and
                 (not req or prefix+req in self.known) and
                 (k!="CELESTIAL_NAVIGATION" or "TECH_ASTROLOGY" in self.known) and
                 (k!="CONSTRUCTION" or "TECH_MASONRY" in self.known)]
        if not options:
            return 0
        if group not in self.focus:
            priors=[.65 if tree[name[len(prefix):]][2] in self.events else 0 for name in options]
            self.focus[group]=options[self.choose(group,options,priors)]
        key=self.focus[group]
        _,cost,trigger=tree[key[len(prefix):]]
        if self.online:
            table=rules.TECH if group=="TECH" else rules.CIVIC
            cost=rules.online(table.get(key[len(prefix):],cost))
            if key in ("TECH_MINING","TECH_POTTERY","TECH_ANIMAL_HUSBANDRY"):
                trigger=""
        if trigger and trigger in self.events:
            cost*=.6 if self.online else .7
            self.boosts.add(key)
        if stock>=cost:
            self.known.add(key)
            del self.focus[group]
            if group=="CIVIC":
                self.new_policy=True
            return stock-cost
        return stock

    def institutions(self):
        if self.new_policy:
            self.new_policy=False
            policies=["POLICY_URBAN_PLANNING","POLICY_GOD_KING"]
            for key,card in [("CRAFTSMANSHIP","ILKUM"),("EARLY_EMPIRE","COLONIZATION"),
                             ("FOREIGN_TRADE","CARAVANSARIES"),("FEUDALISM","SERFDOM")]:
                if "CIVIC_"+key in self.known:
                    policies.append("POLICY_"+card)
            context="EXPAND" if any(t.job==11 for t in self.towns) else (
                "WORK" if any(t.job==12 for t in self.towns) else "BASE")
            self.policy=policies[self.choose("SLOT_ECONOMIC_"+context,policies,[0]*len(policies))]
        self.faith+=1+(self.policy=="POLICY_GOD_KING")+("TECH_ASTROLOGY" in self.known)
        if self.faith>=18 and not self.pantheon:
            tiles=[self.valley.tiles[q] for t in self.towns for q in t.plots]
            self.pantheon="sources" if sum(x.land=="rive" for x in tiles)>=2 else (
                "artisans" if any(t.improved for t in self.towns) else "memoire")
        titles=sum(k in self.known for k in ("CIVIC_EARLY_EMPIRE","CIVIC_STATE_WORKFORCE","CIVIC_GUILDS"))
        if self.detailed and titles>=2:
            self.logistics=True
            titles-=1
        for i,role in enumerate(("intendance","savoir","atelier")[:titles]):
            if i<len(self.towns) and not self.towns[i].governor:
                self.towns[i].governor=role
        contacts=[p for p in self.envoys if any(self.valley.dist(p,t.pos)<=5 for t in self.towns)]
        if contacts:
            self.events.add("contact")
            if self.turn%6==0:
                target=min(contacts,key=lambda p:(self.envoys[p],self.valley.dist(p,(0,0))))
                self.envoys[target]+=1

    def advance(self,turn,action):
        if turn!=self.turn or action not in self.legal:
            raise ValueError("Tour ou projet invalide")
        self.decisions=[]
        if not self.towns[0].job:
            self.assign(self.towns[0],action)
        for t in self.towns[1:]:
            if not t.job:
                options=self.options(t)
                priors=[1.5 if j==11 and len(self.towns)<5 else .6 if j==12 and not t.improved else 0 for j in options]
                i=self.secondary_choice(t,"CITY_NEW" if t.pop<3 else "CITY_GROWN",options,
                                        [EMPIRE_ITEMS[j] for j in options],priors)
                self.assign(t,options[i])
        self.institutions()
        if self.economic:
            eco.invest(self)
        self.funds+=self.totals[4]
        self.net_income+=self.totals[4]
        self.lab+=self.totals[3]
        self.council+=self.totals[2]
        for t,values in zip(self.towns,self.rates_now):
            surplus=values[0]-2*t.pop
            if self.online:
                ratio=rules.growth_ratio(t.pop,t.housing)
                ratio*=t.growth_factor
                if self.logistics and t is self.towns[0]:
                    ratio*=1+land.MOD["SURPLUS_LOGISTICS_EXTRA_GROWTH"]/100
                threshold=rules.growth_cost(t.pop)
            else:
                ratio=1 if t.pop<t.housing else .25
                threshold=10+4*t.pop
                if self.profile.get("economy",1)>=2:
                    threshold=7+4*(t.pop-1)+.5*(t.pop-1)**2
            t.reserve+=surplus*(1 if surplus<0 else ratio)
            if ratio and t.reserve>=threshold:
                t.reserve-=threshold
                t.pop+=1
            if t.reserve< -8 and t.pop>1:
                t.pop-=1
                t.reserve=0
            if not t.job:
                continue
            extra=(t.job==11 and self.policy=="POLICY_COLONIZATION") or (
                t.job==12 and self.policy in ("POLICY_ILKUM","POLICY_SERFDOM"))
            bonus=rules.production_bonus(t.job,self.policy) if self.online else .35*extra
            t.work+=values[1]*(1+bonus)
            if t.work>=t.cost:
                self.finish(t)
        if self.funds>=85 and not self.detailed:
            busy=[u for u in self.towns if u.job]
            if busy:
                min(busy,key=lambda u:u.work).work+=10
                self.funds-=85
        self.travel()
        if len(self.towns)>=3:
            self.events.add("bourg3")
        for size in (6,12):
            if sum(t.pop for t in self.towns)>=size:
                self.events.add("habitants"+str(size))
        self.lab=self.progress(self.science,"TECH",self.lab)
        self.council=self.progress(CULTURE,"CIVIC",self.council)
        self.turn+=1
        self.prepare()
        return self.snapshot()

    def trace(self):
        terrain={"terrain":[(q,t.land,t.resource) for q,t in self.valley.tiles.items()]} if self.turn==2 else {}
        if self.globe and self.turn==2:
            terrain.update(monde=self.valley.metadata(),
                           couches=[(q,t.terrain,t.feature) for q,t in self.valley.tiles.items()])
        if self.economic:
            terrain.update(tresor=self.funds,depenses=self.spent,or_net=self.totals[4],
                           achats=[a for a in self.purchases if a[0]==self.turn-1],
                           rendements=self.rates_now,luxes=sorted(self.luxuries),capacite=eco.capacity(self))
        return dict(**terrain,depart=self.profile.get("kind","standard"),
                    bourgs=[dict(position=t.pos,population=t.pop,citoyens=t.plots,logements=t.housing,
                    activites=t.amenities,gouverneur=t.governor,quartiers=t.districts,
                    chantier=EMPIRE_ITEMS[t.job],travail=t.work,cout=t.cost) for t in self.towns],
                    trajets=[dict(type=u.kind,reste=u.path,pm=u.pm) for u in self.convoys],
                    amenagements=[(q,t.improvement) for q,t in self.valley.tiles.items() if t.improvement],
                    partenaires=list(self.valley.partners.items()),
                    voisinage=[(k,v) for k,v in self.adjacencies.items()],routes=self.routes,
                    pantheon=self.pantheon,politique=self.policy,emissaires=list(self.envoys.items()),
                    recherches=self.focus,acquis=sorted(self.known),accelerations=sorted(self.boosts))

    def snapshot(self):
        t=self.towns[0]
        ring=[]
        for pos in self.valley.around(t.pos):
            tile=self.valley.tiles.get(pos)
            if tile is not None:
                ring.append(land.plot(tile,t.built,self.known) if self.detailed else (*tile.yields(),0))
        neighbors=[len(ring), *(sum(tile[i] for tile in ring) for i in range(3))]
        return dict(turn=self.turn,action_mask=[int(i in self.legal) for i in range(len(EMPIRE_ITEMS))],
                    n_actions=len(EMPIRE_ITEMS),gold_per_turn=self.totals[4],finished=self.turn>self.horizon,
                    cities=[dict(population=t.pop,food_surplus=self.rates_now[0][0]-2*t.pop,
                                 buildings=[EMPIRE_ITEMS[i] for i in sorted(t.built) if EMPIRE_ITEMS[i].startswith("BUILDING_")],
                                 neighbors=neighbors,
                                 yields=dict(zip(YIELDS,self.rates_now[0])))],
                    empire=dict(villes=len(self.towns),colons=sum(u.kind=="pioneer" for u in self.convoys),
                                batisseurs=sum(t.crew>0 for t in self.towns),production=self.totals[1],
                                culture=self.totals[2],science=self.totals[3]),
                    civics_unlocked={"CIVIC_"+k:"CIVIC_"+k in self.known for k in CULTURE},
                    unlocks=sorted(self.known))


class BasinV2Env(BasinEnv):
    def __init__(self,horizon=60,profile=None,*,version=V2,manual_institutions=True):
        driver=BasinV2(horizon,profile,manual_institutions=manual_institutions)
        Civ6Env.__init__(self,driver,empire=True,version=version)

    def step(self,action):
        result=super().step(action)
        if self.driver.globe:
            result[-1]["world_seed"]=self.driver.valley.seed
            result[-1]["start_kind"]=self.driver.profile.get("kind","standard")
        if self.driver.economic:
            b=self.driver
            result[-1]["economics"]=dict(population=sum(t.pop for t in b.towns),
                gold_per_turn=b.totals[4],balance=b.funds,spent=b.spent,trade=len(b.routes),
                improvements=sum(t.improved for t in b.towns),purchases=len(b.purchases))
        return result
