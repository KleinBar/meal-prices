"""Write the app's data: recipes and prices bundled in the app, and the daily price file it downloads."""
import json, re
from pathlib import Path
from pricing import Store, load

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "app" / "assets" / "data.json"
VERSION = 1  # bump when the price file's shape changes; the app ignores versions it does not know


def file_date(name):
    """The day the chain published the price file, from its name (…-YYYYMMDD-HHMMSS.gz)."""
    d = re.search(r"-(\d{4})(\d{2})(\d{2})-\d{4,6}\.gz$", name)
    return f"{d[1]}-{d[2]}-{d[3]}"


def prices(store_id=413, fallback_id=1):
    """Today's products, prices and promotions for every ingredient. Missing ones come from the fallback store, marked."""
    s, fb = Store(store_id), Store(fallback_id)
    ing, used = {}, set()
    for k in s.ing:
        src, est = (s, False) if any(True for _ in s._options(k)) else (fb, True)
        opts = [{"code": c, "name": i["itemname"], "price": float(i["itemprice"]), "pack": p} for c, i, p in src._options(k)]
        if not opts:
            raise SystemExit(f"no product for {k}")
        if not est:
            used |= {o["code"] for o in opts}
        ing[k] = {"estimated": est, "options": opts}
    promos = [{"text": p["text"], "codes": sorted(p["codes"] & used), "qty": p["qty"], "price": p["price"]} for p in s.promos if p["codes"] & used]
    return {"v": VERSION, "store": "שופרסל", "date": file_date(s.file), "file": s.file, "ingredients": ing, "promos": promos}


def export():
    p, defs = prices(), load("ingredients")
    ing = {k: {"name": d["name"], "unit": d["unit"], "dept": d["dept"], "measures": d["measures"], **p["ingredients"][k]} for k, d in defs.items()}
    data = {**p, "ingredients": ing, "recipes": load("recipes")}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False))
    # Reference totals so the Dart engine can be checked against this one.
    full = Store(413, fallback=Store(1)); r = load("recipes"); ref = []
    for i in range(30):
        combo = [r[(i * 7 + j * 11) % len(r)] for j in range(1 + i % 6)]; people = 1 + i % 7
        ref.append({"ids": [x["id"] for x in combo], "people": people, "total": full.basket(combo, people)["total"]})
    (ROOT / "app" / "test" / "reference.json").write_text(json.dumps(ref))
    print(len(ing), "ingredients", len(data["promos"]), "promos", OUT.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    export()
