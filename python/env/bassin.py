"""Bassin : réseau de bourgs soumis à des cycles de crue, sans moteur graphique.

Les identifiants de CivBot sont les clés de transfert, pas les règles du simulateur.
"""
from dataclasses import dataclass, field
import math
import numpy as np
from env.civ6_env import Civ6Env, EMPIRE_ITEMS, YIELDS

# Coût en journées d'atelier, puis rendement en vivres, travail, culture, savoir, revenu.
# Les trois emplacements militaires du réseau restent masqués.
PROJECTS = {
    1: (24, 2,0,0,0,0), 2: (23, 0,0,2,0,0), 3: (34, 1,2,0,0,0),
    4: (28, 0,0,0,3,0), 9: (29, 0,1,0,0,5), 10: (39, 0,4,0,0,0),
    11: (30, 0,0,0,0,0), 12: (21, 0,0,0,0,0), 13: (26, 0,1,0,0,3),
    14: (34, 0,0,0,4,0), 15: (36, 0,1,0,0,5), 16: (44, 0,5,0,0,0),
    17: (36, 0,0,4,0,0), 18: (34, 1,1,0,0,3), 19: (25, 2,0,0,0,2),
    20: (32, 0,0,3,0,0), 21: (55, 0,0,0,6,0),
}
REQUIRES = {4:14, 9:15, 10:16, 19:18, 20:17, 21:4}
DISTRICTS = {14,15,16,17,18}
LAB = ("TECH_MINING", "TECH_POTTERY", "TECH_WRITING", "TECH_CURRENCY",
       "TECH_ENGINEERING", "TECH_APPRENTICESHIP", "TECH_EDUCATION")
COUNCIL = ("CIVIC_EARLY_EMPIRE", "CIVIC_CRAFTSMANSHIP", "CIVIC_POLITICAL_PHILOSOPHY",
           "CIVIC_FEUDALISM", "CIVIC_GUILDS")
GATES = {3:LAB[1], 14:LAB[2], 15:LAB[3], 18:LAB[4], 16:LAB[5], 21:LAB[6],
         17:COUNCIL[2]}


@dataclass
class Town:
    water: int
    soil: int
    stone: int
    pop: int = 1
    reserve: float = 0
    job: int = 0
    work: float = 0
    built: set = field(default_factory=set)
    crew: int = 0
    improved: int = 0


class Basin:
    def __init__(self, horizon):
        self.horizon = horizon
        self.preferences = {}

    def start(self, rng):
        # Cartes et météo indépendantes des tirages de la politique.
        self.rng = np.random.default_rng(int(rng.integers(2**32)))
        self.weather = rng.choice([-1,0,1], size=self.horizon//5+2)
        self.sites = [(int(rng.integers(2)),int(rng.integers(3)),int(rng.integers(3)),
                       int(rng.integers(2,6))) for _ in range(13)]
        self.towns = [Town(1,int(rng.integers(2)),int(rng.integers(2)))]
        self.convoys = []
        self.turn = 1
        self.funds = self.lab = self.council = 0
        self.known = set()
        self.policy = ""
        self.decisions = []
        return self.snapshot()

    def choose(self, group, labels, priors):
        if len(labels)==1:
            return 0
        logits = [self.preferences.get(group+"_"+k,0)+p for k,p in zip(labels,priors)]
        peak = max(logits)
        weights = [math.exp(x-peak) for x in logits]
        total = sum(weights)
        probs = [x/total for x in weights]
        draw = self.rng.random()
        for i,p in enumerate(probs):
            draw -= p
            if draw <= 0:
                break
        self.decisions.append(dict(group=group, choices=labels, probabilities=probs, selected=i))
        return i

    def rates(self, t):
        capital = t is self.towns[0]
        rain = self.weather[(self.turn-1)//5]
        pantry = 2 + t.soil + t.improved*.4 + (max(0,rain) if t.water else rain)
        work = (4 if capital else 1.5) + t.stone + .85*t.pop + t.improved
        values = [float(2*t.pop+pantry-.38*(t.pop-1)), work, .55*t.pop+2*capital,
                  .65*t.pop+2.5*capital, 1+t.pop+3*capital]
        for j in t.built:
            for i,b in enumerate(PROJECTS[j][1:]):
                values[i] += b
        values[1] += (self.policy=="POLICY_URBAN_PLANNING") + .5*(LAB[0] in self.known)
        values[3] += (LAB[6] in self.known) * t.pop*.3
        values[2] += (COUNCIL[4] in self.known) * t.pop*.25
        return values

    def options(self,t):
        if t.job:
            return [0]
        traveling = len(self.convoys)+sum(u.job==11 for u in self.towns)
        workers = sum(bool(u.crew) or u.job==12 for u in self.towns)
        result = []
        for j in PROJECTS:
            if j in t.built or (j in GATES and GATES[j] not in self.known):
                continue
            if j in REQUIRES and REQUIRES[j] not in t.built:
                continue
            if j in DISTRICTS and len(t.built & DISTRICTS)>=1+t.pop//3:
                continue
            if j==11 and (t.pop<2 or traveling>=2 or len(self.sites)<=traveling):
                continue
            if j==12 and (workers>=max(2,len(self.towns)) or t.crew or t.improved>=3):
                continue
            if j==13 and len(self.towns)<2:
                continue
            if j==18 and not t.water:
                continue
            result.append(j)
        return result or [0]

    def snapshot(self):
        t = self.towns[0]
        rates = [self.rates(u) for u in self.towns]
        total = [sum(col) for col in zip(*rates)]
        legal = self.options(t)
        return dict(turn=self.turn, action_mask=[int(i in legal) for i in range(len(EMPIRE_ITEMS))],
                    n_actions=len(EMPIRE_ITEMS), gold_per_turn=total[4], finished=self.turn>self.horizon,
                    cities=[dict(population=t.pop, food_surplus=rates[0][0]-2*t.pop,
                                 yields=dict(zip(YIELDS,rates[0])))],
                    empire=dict(villes=len(self.towns), colons=len(self.convoys),
                                batisseurs=sum(u.crew>0 for u in self.towns),
                                production=total[1], culture=total[2], science=total[3]),
                    civics_unlocked={k:k in self.known for k in COUNCIL}, unlocks=sorted(self.known))

    def depart(self):
        sites = self.sites[:6]
        labels = [("FRESH" if w else "DRY")+("_NEAR" if d<=3 else "_FAR")+
                  ("_PROD" if p else "_LOW")+("_FOOD" if f else "_LEAN") for w,f,p,d in sites]
        i = self.choose("SITE",labels,[.5*w+.35*(f+p)-.25*d for w,f,p,d in sites])
        water,food,stone,delay = self.sites.pop(i)
        self.convoys.append((self.turn+delay,Town(water,food,stone)))

    def discover(self, pool, group, stock, price):
        if stock<price:
            return stock
        options = [k for k in pool if k not in self.known][:3]
        if options:
            self.known.add(options[self.choose(group,options,[0]*len(options))])
            stock -= price
        return stock

    def advance(self, turn, action):
        if turn!=self.turn or action not in self.options(self.towns[0]):
            raise ValueError("Tour ou projet invalide")
        self.decisions = []
        self.towns[0].job=action
        for t in self.towns[1:]:
            if not t.job:
                options=self.options(t)
                priorities=[1.5 if j==11 and len(self.towns)<5 else .7 if j==12 else 0 for j in options]
                t.job=options[self.choose("CITY_NEW" if t.pop<3 else "CITY_GROWN",
                                          [EMPIRE_ITEMS[j] for j in options],priorities)]
        if turn%8==1:
            context = "EXPAND" if any(t.job==11 for t in self.towns) else (
                "WORK" if any(t.job==12 for t in self.towns) else "BASE")
            policies=["POLICY_URBAN_PLANNING","POLICY_COLONIZATION","POLICY_ILKUM"]
            self.policy=policies[self.choose("SLOT_ECONOMIC_"+context,policies,[0,0,0])]
        for t in self.towns:
            food,prod,culture,science,income=self.rates(t)
            self.funds+=income
            self.lab+=science
            self.council+=culture
            t.reserve+=food-2*t.pop
            if t.reserve>=10+4*t.pop:
                t.reserve-=10+4*t.pop
                t.pop+=1
            if t.crew:
                t.crew-=1
                if not t.crew:
                    t.improved+=1
            j=t.job
            if not j:
                continue
            bonus = (j==11 and self.policy=="POLICY_COLONIZATION") or (j==12 and self.policy=="POLICY_ILKUM")
            t.work+=prod*(1+.35*bonus)
            cost=PROJECTS[j][0]
            if j==11:
                cost+=6*(len(self.towns)+len(self.convoys))-5*(COUNCIL[0] in self.known)
            if t.work>=cost:
                t.job=0
                t.work=min(t.work-cost,prod)
                if j==11:
                    t.pop-=1
                    self.depart()
                elif j==12:
                    t.crew=2 if COUNCIL[1] in self.known else 3
                else:
                    t.built.add(j)
        # La caisse commune finance les chantiers les moins avancés.
        if self.funds>=60:
            busy=[u for u in self.towns if u.job]
            if busy:
                min(busy,key=lambda u:u.work).work+=12
                self.funds-=60
        self.lab=self.discover(LAB,"TECH",self.lab,27+19*len(self.known.intersection(LAB)))
        self.council=self.discover(COUNCIL,"CIVIC",self.council,33+30*len(self.known.intersection(COUNCIL)))
        self.turn+=1
        self.towns.extend(t for due,t in self.convoys if due==self.turn)
        self.convoys=[pair for pair in self.convoys if pair[0]>self.turn]
        return self.snapshot()

    def close(self):
        pass


class BasinEnv(Civ6Env):
    def __init__(self,horizon=60):
        super().__init__(Basin(horizon),empire=True)

    def step(self,action):
        before=self.empire
        obs,base,_,end,info=super().step(action)
        delta=sum(self.empire[k]-before[k] for k in ("production","science","culture"))
        # Fin réelle de l'épisode simulé, sans extrapolation de valeur au tour suivant.
        reward=base if self.economic_score else base+max(-.5,min(.5,delta*.05))
        info.update(reward=reward,empire=self.empire,choice=EMPIRE_ITEMS[int(action)],
                    free=sum(self.state.action_mask)>1)
        return obs,reward,end,False,info
