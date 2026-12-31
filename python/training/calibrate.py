"""Calibrage de Bassin à partir des transitions observées de sessions solo complètes."""
import copy
import re
import json
from collections import defaultdict
from pathlib import Path
import numpy as np
import torch

from env.bassin import PROJECTS, DISTRICTS
from env.bassin_v2 import BasinV2Env
from env.online_rules import BUILDINGS,UNITS
from env.civ6_env import EMPIRE_ITEMS

METRICS=("production","culture","science","gold","food","villes","population")


def metrics(raw):
    e=raw["empire"]
    n=e["villes"]
    city=raw["cities"][0]
    return [e["production"]/n,e["culture"]/n,e["science"]/n,raw["gold_per_turn"]/n,
            max(0,city["food_surplus"]),n,city["population"]]


def observations(root):
    games=[]
    for p in sorted(Path(root).glob("partie_*.jsonl")):
        try:
            # Une ligne initiale + 60 transitions contiguës, sur le profil BOT.
            journal=p.with_suffix(".txt").read_text(encoding="utf-8")
            if "absence de barbares vérifiée" not in journal or "BILAN | 60 tours confirmés" not in journal:
                continue
            rows=[json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()]
            if len(rows)!=61 or rows[0]["turn"] not in (1,2):
                continue
            if any(row["turn"]!=rows[0]["turn"]+i or (i and row["from_turn"]!=row["turn"]-1)
                   for i,row in enumerate(rows)):
                continue
            if not np.isfinite([metrics(x) for x in rows]).all():
                continue
            games.append((p.name,rows))
        except (OSError,ValueError,TypeError,KeyError,IndexError,ZeroDivisionError):
            continue
    return games[-60:]


def costs(games):
    samples=defaultdict(list)
    for _,rows in games:
        for i,row in enumerate(rows[1:],1):
            order=row.get("order")
            if order not in EMPIRE_ITEMS or rows[i-1]["empire"]["chantier"]:
                continue
            j=EMPIRE_ITEMS.index(order)
            if j not in PROJECTS:
                continue
            base=PROJECTS[j][0]+(6*rows[i-1]["empire"]["villes"] if j==11 else 0)
            spent=0.
            for k in range(i,len(rows)):
                h=rows[k]["empire"]["chantier"]
                if h and h!=row["empire"]["chantier"]:
                    break
                spent+=rows[k-1]["cities"][0]["yields"]["production"]
                if not h:
                    samples[order].append(spent/base)
                    break
    # Les bonus, reports de production et coupes rendent cette mesure approximative.
    result={}
    for key,vals in samples.items():
        median=float(np.median(vals))
        result[key]=float(np.clip((len(vals)*median+4)/(len(vals)+4),.6,1.8))
    return result,{k:len(v) for k,v in samples.items()}


def phases(samples):
    return np.asarray(samples,dtype=float).reshape(-1,3,20,len(METRICS)).mean(axis=(0,2))


def simulate(profile,model,seeds):
    envs=[BasinV2Env(60,profile,version=model.observation_version) for _ in seeds]
    for e in envs:
        e.driver.preferences=model.preferences
    obs=[e.reset(seed=s)[0] for e,s in zip(envs,seeds)]
    results=[[] for _ in envs]
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(seeds[0])
        for _ in range(60):
            actions,_=model.predict(np.stack(obs),action_masks=np.stack([e.action_masks() for e in envs]),
                                    deterministic=False)
            for i,(e,a) in enumerate(zip(envs,actions)):
                obs[i],_,_,_,_=e.step(a)
                results[i].append(metrics(e.driver.snapshot()))
    return phases(results)


def split_starts(games,root):
    """Toutes les répétitions d'une même sauvegarde restent ensemble."""
    groups=defaultdict(list)
    for name,rows in games:
        text=(Path(root)/name).with_suffix(".txt").read_text(encoding="utf-8")
        match=re.search(r"CivBot_T1_[0-9a-f]+[.]Civ6Save",text,re.I)
        # Sans identifiant, regrouper les départs identiques par prudence.
        key=match.group().lower() if match else json.dumps(rows[0],sort_keys=True)
        groups[key].append((name,rows))
    starts=list(groups.values())
    hold=max(1,len(starts)//4) if len(starts)>1 else 0
    return starts[hold:],starts[:hold]


def target(groups):
    return np.mean([phases([[metrics(r) for r in rows[1:]] for _,rows in group])
                    for group in groups],axis=0)


def error(measured,expected):
    return float(np.mean(abs(measured-expected)/np.maximum(1,expected)))


def parameters(profile):
    return dict(economy=profile.get("economy",1),kind=profile.get("kind","standard"),rates=copy.deepcopy(profile.get("rates",{})),
                costs=copy.deepcopy(profile.get("costs",{})))


def start_kind(group):
    city=group[0][1][0]["cities"][0]
    return "fertile" if city["food_surplus"]>=3 else "standard"


def fit_profile(model,fit,before):
    goal=target(fit)
    candidate=parameters(before)
    candidate["economy"]=6
    # Mutualiser les estimations par carte, sans surpondérer une longue série.
    samples=defaultdict(list)
    counts=defaultdict(int)
    for group in fit:
        estimates,n=costs(group)
        for k,value in estimates.items():
            index=EMPIRE_ITEMS.index(k)
            if index in BUILDINGS or index in UNITS or index in DISTRICTS:
                continue
            samples[k].append(value)
            counts[k]+=n[k]
    candidate["costs"]={k:float(np.mean(v)) for k,v in samples.items()}
    seeds=range(7900,7924)
    # Comparer deux économies complètes lors de la validation, sans mélanger
    # des versions différentes selon la fertilité du départ.
    best=parameters(before)
    best["economy"]=6
    best["costs"]={k:v for k,v in best["costs"].items() if k=="UNIT_TRADER"}
    baseline=simulate(best,model,seeds)
    loss=error(baseline,goal)
    for _ in range(8):
        observed=simulate(candidate,model,seeds)
        current=error(observed,goal)
        if current<loss:
            best=copy.deepcopy(candidate)
            loss=current
        for i,key in enumerate(METRICS[:5]):
            rates=candidate["rates"].get(key,[1.,1.,1.])
            ratio=np.clip(goal[:,i]/np.maximum(.3,observed[:,i]),.5,1.6)
            candidate["rates"][key]=np.clip(rates*ratio**.45,.35,1.75).tolist()
    return best,loss,counts


def assess(model,profile,groups,seeds,measured=None):
    # Le type du départ est connu au tour 1. Aucun résultat ultérieur
    # de la carte de contrôle ne sert à choisir son profil.
    if measured is None:
        measured={}
    errors=[]
    for group in groups:
        kind=start_kind(group) if profile.get("starts") else "default"
        if kind not in measured:
            params=profile.get("starts",{}).get(kind,profile)
            measured[kind]=simulate(params,model,seeds)
        errors.append(error(measured[kind],target([group])))
    return float(np.mean(errors))


def calibrate(model,root=Path("logs/parties"),previous=None):
    games=observations(root)
    if not games:
        return previous or {"economy":6,"rates":{},"costs":{},"reports":[]}
    fit,check=split_starts(games,root)
    goal=target(fit)
    before=parameters(previous or {})
    if previous and previous.get("starts"):
        before["starts"]=copy.deepcopy(previous["starts"])
    buckets=defaultdict(list)
    for group in fit:
        buckets[start_kind(group)].append(group)
    counts=defaultdict(int)
    variants={}
    losses=[]
    for kind,subset in buckets.items():
        initial=parameters(before.get("starts",{}).get(kind,before))
        initial["kind"]=kind
        params,loss,n=fit_profile(model,subset,initial)
        variants[kind]=dict(params,kind=kind)
        losses.append(loss*len(subset))
        for key,num in n.items():
            counts[key]+=num
    best=parameters(next(iter(variants.values())))
    if len(variants)>1:
        best["starts"]=variants
    loss=sum(losses)/len(fit)
    result=dict(reports=[n for group in fit for n,_ in group],
                control=[n for group in check for n,_ in group],samples=dict(counts),
                fit_maps=len(fit),control_maps=len(check),metrics=METRICS,target=goal.tolist())
    if check:
        # Étendre le lot initial de 12 graines pour limiter la variance des
        # parties courtes. Conserver les mêmes tirages pour les deux versions.
        validation=range(8100,8208)
        cache_old,cache_new={},{}
        old=assess(model,before,check,validation,cache_old)
        new=assess(model,best,check,validation,cache_new)
        fit_old=assess(model,before,fit,validation,cache_old)
        fit_new=assess(model,best,fit,validation,cache_new)
        if new>old or fit_new>fit_old:
            result["rejected_profile"]=best
            best=before
        result.update(validation_seeds=len(validation),before=old,proposed=new,after=old if best==before else new,
                      fit_before=fit_old,fit_proposed=fit_new)
        print(f"Contrôle sur {len(check)} carte(s) | initial {old:.1%} | "
              f"proposé {new:.1%} | retenu {result['after']:.1%}",flush=True)
    elif previous:
        best=before
    if best==before:
        loss=assess(model,before,fit,range(7900,7924))
    result.update(best,fit_error=loss,changed=best!=before)
    return result
