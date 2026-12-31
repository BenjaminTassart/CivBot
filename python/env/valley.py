"""Carte axiale de Bassin. Les chemins minimisent les tours puis les PM dépensés."""
from dataclasses import dataclass
from heapq import heappop, heappush
from functools import lru_cache
from env import map_rules


@lru_cache(maxsize=8192)
def neighbors(p):
    q,r=p
    return ((q+1,r),(q,r+1),(q-1,r+1),(q-1,r),(q,r-1),(q+1,r-1))


def distance(a,b):
    x,y=a[0]-b[0],a[1]-b[1]
    return max(abs(x),abs(y),abs(x+y))


@lru_cache(maxsize=4096)
def disk(p,r):
    return tuple((p[0]+x,p[1]+y) for x in range(-r,r+1)
                 for y in range(max(-r,-x-r),min(r,r-x)+1))


# Vivres, travail, coût du mouvement. Les crêtes et l'eau sont infranchissables.
LAND={"plaine":(2,1,1),"bois":(1,2,2),"rive":(3,0,1),"colline":(0,3,2),
      "crete":(0,0,0),"lac":(2,0,0),"mer":(1,0,0),"ocean":(1,0,0)}


@dataclass
class Tile:
    land: str
    resource: str=""
    improvement: str=""
    district: int=0
    road: bool=False
    terrain: str=""
    feature: str=""
    river: bool=False

    @property
    def cost(self):
        cost=LAND[self.land][2]
        if cost and self.feature in ("FOREST","JUNGLE","MARSH") and self.land!="bois":
            cost+=1
        return 1 if self.road and cost else cost

    def yields(self):
        f,p,_=LAND[self.land]
        return (f+(self.resource=="fruit")+(self.improvement=="verger"),
                p+(self.resource=="minerai")+(self.improvement=="atelier"))


class Valley:
    detailed=False
    around=staticmethod(neighbors)
    area=staticmethod(disk)
    dist=staticmethod(distance)
    rivals=frozenset()
    foreign=frozenset()
    excluded=frozenset()
    def __init__(self,rng,radius=12):
        points=disk((0,0),radius)
        types=rng.choice(["plaine","bois","rive","colline","crete","lac"],len(points),p=[.35,.2,.17,.14,.08,.06])
        resources=rng.choice(["","fruit","minerai","fete"],len(points),p=[.74,.1,.1,.06])
        self.tiles={p:Tile(str(t),str(r) if LAND[t][2] else "")
                    for p,t,r in zip(points,types,resources)}
        self.tiles[0,0]=Tile("rive")
        self.tiles[1,0]=Tile("plaine","fruit")
        self.tiles[-1,0]=Tile("bois","minerai")
        self.centers={(0,0)}
        self.reserved=set()
        self.partners={}
        reach=self.paths((0,0))
        for target,kind in [((8,0),"ateliers"),((-8,7),"ecoles"),((0,-8),"arts")]:
            legal=[p for p in reach if distance(p,(0,0))>=5 and p not in self.partners]
            if legal:
                self.partners[min(legal,key=lambda p:distance(p,target))]=kind

    def paths(self,start,limit=None):
        # État (tour, PM déjà dépensés sur ce tour). Un reste de PM inutilisable est perdu.
        best={start:(0,0)}
        parent={start:None}
        heap=[(0,0,start)]
        while heap:
            turn,spent,p=heappop(heap)
            if (turn,spent)!=best[p]:
                continue
            for q in self.around(p):
                tile=self.tiles.get(q)
                if not tile or not tile.cost or q in self.foreign or (limit and self.dist(start,q)>limit):
                    continue
                cost=min(2,tile.cost)
                step=(turn,spent+cost) if spent+cost<=2 else (turn+1,cost)
                if step<best.get(q,(999,0)):
                    best[q]=step
                    parent[q]=p
                    heappush(heap,(*step,q))
        return parent

    @staticmethod
    def route(parent,end):
        path=[]
        while parent[end] is not None:
            path.append(end)
            end=parent[end]
        return path[::-1]

    def move(self,path,road=False):
        pm=2
        while path and min(2,self.tiles[path[0]].cost)<=pm:
            tile=self.tiles[path.pop(0)]
            pm-=min(2,tile.cost)
            if road:
                tile.road=True
        return pm

    def zone(self,p):
        return [q for q in self.area(p,2) if q in self.tiles and self.tiles[q].cost and q not in self.excluded
                and q not in self.centers and q not in self.partners and q not in self.reserved
                and not self.tiles[q].district]

    def adjacency(self,p,j):
        if self.detailed:
            return map_rules.adjacency(self,p,j,self.around(p))
        around=[self.tiles[q] for q in neighbors(p) if q in self.tiles]
        preferred={14:("crete","bois"),15:("rive",),16:("colline",),
                   17:("plaine",),18:("lac",)}[j]
        return (sum(t.land in preferred for t in around)
                +sum(bool(t.district) for t in around)//2
                +sum(t.improvement=="atelier" for t in around)*(j==16))

    def district(self,p,j,blocked):
        if self.detailed and j==18:
            sites=[q for q in self.area(p,2) if q in self.tiles and self.tiles[q].land in ("lac","mer")
                   and not self.tiles[q].resource and q not in self.excluded
                   and not self.tiles[q].district and q not in self.reserved and q not in blocked
                   and any(n in self.tiles and self.tiles[n].cost for n in self.around(q))]
            return max(sites,key=lambda q:self.adjacency(q,j),default=None)
        choices=[q for q in self.zone(p) if not self.tiles[q].resource and
                 not self.tiles[q].improvement and q not in blocked]
        if j==18:
            choices=[q for q in choices if self.adjacency(q,j)>0 and
                     any(x in self.tiles and self.tiles[x].land=="lac" for x in neighbors(q))]
        def rank(q):
            tile=self.tiles[q]
            yields=map_rules.plot(tile) if self.detailed else tile.yields()
            return 2*self.adjacency(q,j)-sum(yields)
        return max(choices,key=rank,default=None)
