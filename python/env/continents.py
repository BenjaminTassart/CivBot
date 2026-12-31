"""Monde cylindrique de Bassin. La graine détermine aussi les départs."""
from collections import deque
from functools import lru_cache

import numpy as np

from env import map_rules as rules
from env.valley import Valley,Tile,neighbors,disk,distance

W,H=84,54
SIZE=W*H
Y,X=np.indices((H,W))
LAT=np.abs((2*Y+1)/H-1)
POINTS=tuple((x-y//2,y) for y in range(H) for x in range(W))


def index(q,r):
    return r*W+(q+r//2)%W if 0<=r<H else -1


ADJ=tuple(tuple(i for i in (index(*n) for n in neighbors(p)) if i>=0) for p in POINTS)


def noise(rng,scale):
    """Champ continu périodique en longitude, interpolé entre noeuds."""
    nx=max(2,round(W/scale))
    ny=max(2,round(H/scale))
    z=rng.standard_normal((ny+1,nx))
    x=(X+.5*(Y%2))*nx/W
    y=Y*ny/H
    i,j=x.astype(int),y.astype(int)
    a,b=x-i,y-j
    a,b=a*a*(3-2*a),b*b*(3-2*b)
    def row(k):
        return z[k,i]*(1-a)+z[k,(i+1)%nx]*a
    return row(j)*(1-b)+row(j+1)*b


def components(mask):
    remaining=set(np.flatnonzero(mask).tolist())
    groups=[]
    while remaining:
        group=[remaining.pop()]
        for p in group:
            for n in ADJ[p]:
                if n in remaining:
                    group.append(n)
                    remaining.remove(n)
        groups.append(group)
    return sorted(groups,key=len,reverse=True)


def relief(rng,sea):
    # Deux ou trois bassins océaniques séparés par des plateaux irréguliers.
    for _ in range(24):
        count=int(rng.choice([2,2,3]))
        phase=rng.random()*2*np.pi
        lon=(X+.5*(Y%2)+2.8*noise(rng,14))*2*np.pi/W
        z=np.cos(lon*count+phase)+.63*noise(rng,12)+.36*noise(rng,5)+.22*noise(rng,2)
        z-=1.5*LAT**4
        z[[0,-1]]=-10
        level=np.quantile(z,sea)
        land=(z>level).ravel()
        parts=components(land)
        if len(parts)>1 and len(parts[0])<=.64*land.sum() and len(parts[1])>=.16*land.sum():
            return land,(z-level).ravel(),parts
    raise RuntimeError("Impossible de séparer les continents")


def water(land,elevation,rng):
    # Les petites étendues fermées deviennent des lacs. Le drainage suit
    # une distance strictement décroissante vers la mer ou un lac.
    lakes=set()
    for part in components(~land):
        if len(part)<=8 and all(W<=i<SIZE-W for i in part):
            lakes.update(part)
    coast=set()
    dist=[-1]*SIZE
    queue=deque()
    for p in np.flatnonzero(land).tolist():
        sea=[n for n in ADJ[p] if not land[n]]
        if sea:
            coast.update(sea)
            dist[p]=1
            queue.append(p)
    while queue:
        p=queue.popleft()
        for n in ADJ[p]:
            if land[n] and dist[n]<0:
                dist[n]=dist[p]+1
                queue.append(n)
    streams=[]
    river=set()
    sources=np.flatnonzero(np.asarray(dist)>=3)
    rng.shuffle(sources)
    for start in sources.tolist():
        if start in river or any(n in river for n in ADJ[start]):
            continue
        path=[start]
        while path[-1] not in river:
            p=path[-1]
            n=min((q for q in ADJ[p] if dist[q]<dist[p]),key=lambda q:elevation[q])
            path.append(n)
            if not land[n]:
                break
        streams.append(path)
        river.update(q for q in path if land[q])
        if len(river)>=land.sum()*.14:
            break
    return lakes,coast,river,streams


def spacing(a,b):
    x,y=POINTS[a]
    q,r=POINTS[b]
    return min(distance((x,y),(q+d,r)) for d in (-W,0,W))


def starts(cells,fresh,rng,fertile):
    # Le score tient compte de la couronne exploitable, de l'eau et du relief.
    scores=[]
    values=[rules.plot(t) if t.cost else (0,0,0) for t in cells]
    quality=[f*1.2+p+.35*g for f,p,g in values]
    for i,t in enumerate(cells):
        if not t.cost or not 6<=i//W<H-6 or t.terrain.startswith(("SNOW","TUNDRA","DESERT")):
            continue
        nearby=[q for q in ADJ[i] if cells[q].cost]
        if len(nearby)<4 or max(values[q][0] for q in nearby)<2:
            continue
        score=sum(sorted((quality[q] for q in nearby),reverse=True)[:4])
        score+=3*(i in fresh)+.3*len(nearby)+rng.uniform(0,3)
        scores.append((score,i))
    scores.sort(reverse=True)
    top=[i for _,i in scores if i in fresh and not cells[i].resource]
    if not top:
        raise RuntimeError("Aucun départ avec eau douce")
    pool=[i for i in top if (max(values[n][0] for n in ADJ[i])>=3)==fertile]
    options=(pool or top)[:24]
    chosen=[options[int(rng.integers(len(options)))]]
    for gap,target in ((12,8),(10,8),(8,8),(6,20),(5,20),(4,20)):
        if len(chosen)>=target:
            continue
        for _,i in scores:
            if all(spacing(i,j)>=gap for j in chosen):
                chosen.append(i)
                if len(chosen)==target:
                    break
    if len(chosen)<20:
        raise RuntimeError("Départs insuffisants")
    return chosen


@lru_cache(maxsize=24)
def generate(seed,fertile=False,sea=.62,temperature=0.,rainfall=0.,age=0.):
    if not .55<=sea<=.68 or max(abs(temperature),abs(rainfall),abs(age))>1:
        raise ValueError("Paramètres du monde hors limites")
    rng=np.random.default_rng(seed)
    land,height,parts=relief(rng,sea)
    lakes,coast,river,streams=water(land,height,rng)
    fresh=river|{n for p in lakes for n in ADJ[p] if land[n]}
    ridge=(1-np.abs(noise(rng,7))).ravel()+.18*height+.13*noise(rng,2).ravel()
    hills,peaks=np.quantile(ridge[land],[.66+.07*age,.92+.025*age])
    heat=(1-LAT+.1*noise(rng,8)+temperature*.11).ravel()
    wet=(noise(rng,9)+.36*noise(rng,3)+rainfall*.43).ravel()
    draws=rng.random((SIZE,4)).tolist()
    cells=[]
    places=rules.DATA["placements"]
    for i in range(SIZE):
        a,b,c,d=draws[i]
        feature=""
        if not land[i]:
            kind="lac" if i in lakes else "mer" if i in coast else "ocean"
            base="OCEAN" if kind=="ocean" else "COAST"
            if kind=="mer" and heat[i]>.55 and a<.1:
                feature="REEF"
        elif ridge[i]>=peaks and i not in river:
            cells.append(Tile("crete"))
            continue
        else:
            h=heat[i]
            w=wet[i]+.35*(i in fresh)
            hill=ridge[i]>=hills
            base=("SNOW" if h<.09 else "TUNDRA" if h<.24 else
                  "DESERT" if .4<h<.88 and w<-.62 else "PLAINS" if w<.28 else "GRASS")
            if base=="DESERT" and not hill:
                if i in river:
                    feature="FLOODPLAINS"
                elif a<.055:
                    feature="OASIS"
                    fresh.update(ADJ[i])
            elif base not in ("SNOW","DESERT"):
                if base=="GRASS" and not hill and w>1 and a<.25:
                    feature="MARSH"
                elif h>.72 and w>.15 and a<.52:
                    feature="JUNGLE"
                    base="PLAINS"
                elif a<.28+.14*w:
                    feature="FOREST"
            kind="colline" if hill else "bois" if feature=="FOREST" else "plaine"
            if hill:
                base+="_HILLS"
        choices=places.get("FEATURE_"+feature if feature else "TERRAIN_"+base,())
        res=choices[int(c*len(choices))] if choices and b<(.19 if not land[i] else .26) else ""
        cells.append(Tile(kind,res,terrain=base,feature=feature,river=i in river))
    positions=starts(cells,fresh,rng,fertile)
    # Données immuables uniquement. Une partie ne peut modifier la suivante.
    return (tuple((t.land,t.resource,t.terrain,t.feature,t.river) for t in cells),
            tuple(positions),tuple(map(tuple,streams)),tuple(map(len,parts)))


class Continents(Valley):
    detailed=True
    def __init__(self,seed,fertile=False,**options):
        self.seed=seed
        records,positions,streams,self.sizes=generate(seed,fertile,**options)
        self.origin=POINTS[positions[0]]
        ox,oy=self.origin
        coords=[self.wrap((q-ox,r-oy)) for q,r in POINTS]
        self.tiles={p:Tile(k,s,terrain=t,feature=f,river=v)
                    for p,(k,s,t,f,v) in zip(coords,records)}
        self.rivers=[[coords[i] for i in path] for path in streams]
        self.centers={(0,0)}
        self.reserved=set()
        self.rivals={coords[i] for i in positions[1:8]}
        self.partners={coords[i]:("ateliers","ecoles","arts")[n%3] for n,i in enumerate(positions[8:])}
        self.foreign=self.rivals|set(self.partners)
        self.excluded={q for p in self.foreign for q in self.area(p,1)}

    @staticmethod
    def wrap(p):
        q,r=p
        return ((q+r//2+W//2)%W-W//2-r//2,r)

    def around(self,p):
        return tuple(self.wrap(n) for n in neighbors(p))

    def area(self,p,r):
        return (self.wrap(n) for n in disk(p,r))

    @staticmethod
    def dist(a,b):
        q,r=b
        dx=q-a[0]
        dy=r-a[1]
        dx=(dx+dy//2+W//2)%W-W//2-dy//2
        return max(abs(dx),abs(dy),abs(dx+dy))

    def metadata(self):
        return dict(seed=self.seed,width=W,height=H,origin=self.origin,landmasses=self.sizes,
                    rivers=self.rivers,rivals=sorted(self.rivals),partners=list(self.partners.items()))
