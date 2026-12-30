import csv,re
from pathlib import Path
from collections import Counter
root=Path.home()/"AppData/Local/Firaxis Games/Sid Meier's Civilization VI/Logs"
states={}
for line in (root/"Lua.log").read_text(encoding="utf-8",errors="replace").splitlines():
    m=re.match(r"InGame: CIVRL\|true\|(\d+,[^|]+)\|",line)
    if m:
        row=list(map(float,m[1].split(",")))
        states.setdefault(int(row[0]),row)
table={}
for row in csv.reader((root/"City_BuildQueue.csv").open(encoding="utf-8-sig"),skipinitialspace=True):
    if len(row)>5 and row[1]=="LOC_CITY_NAME_TEOTIHUACAN" and int(row[0])<=60:
        table[int(row[0])]=row
print(Counter(v[3] for v in table.values()),Counter(v[3] for v in table.values() if float(v[4])>=float(v[5])))
print(set(range(1,61))-states.keys())
out=["Teotihuacan | Ancienne version | Tours 1 à 60","Reconstitution depuis Lua.log et City_BuildQueue.csv. Les rendements concernent la capitale seule. Les tours correspondent aux écritures du jeu, avant les nouveaux plafonds. Ce relevé ne mesure pas les performances de Rome en vitesse En ligne.",""]
for item,count in Counter(v[3] for v in table.values()).items():
    done=sum(1 for v in table.values() if v[3]==item and float(v[4])>=float(v[5]))
    out.append(f"{item} — {count} tours de production, {done} achèvements")
out+=["","Tour | Population | Production | Culture | Science | Féodalité | Chantier et progression"]
for turn in range(1,61):
    s=states.get(turn)
    r=table.get(turn)
    if s:
        out.append(f"{turn:02} | {s[1]:.0f} | {s[7]:.1f} | {s[8]:.1f} | {s[9]:.1f} | {'oui' if s[4] else 'non'} | "+(f"{r[3]} {r[4]}/{r[5]}" if r else "non enregistré"))
Path("bilan_initial_T60.txt").write_text("\n".join(out),encoding="utf-8")
