"""Vue locale et autonome d'une trajectoire de test de Bassin."""
import json
from pathlib import Path


def export(run):
    rows=[json.loads(line) for line in (run/"exemple.jsonl").read_text(encoding="utf-8").splitlines()]
    if not rows or "monde" not in rows[0]:
        raise ValueError("Trace Continents attendue")
    first=rows[0]
    meta=first["monde"]
    meta["seed"]=str(meta["seed"])
    for row in rows:
        for key in ("decisions","partenaires","recherches","acquis","accelerations","trajets","voisinage"):
            row.pop(key,None)
    template=Path(__file__).with_name("atlas.html").read_text(encoding="utf-8")
    page=template.replace("/*DATA*/",json.dumps(rows,ensure_ascii=False,separators=(",",":")).replace("</","<\\/"))
    (run/"atlas.html").write_text(page,encoding="utf-8")


if __name__=="__main__":
    import sys
    export(Path(sys.argv[1]))
