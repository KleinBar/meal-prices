"""Write the app's data: recipes and prices bundled in the app, and the daily price file it downloads."""
import json, re
from pathlib import Path
from pricing import Store, load
from chains import NAMES, STORE

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "app" / "assets" / "data.json"
VERSION = 2  # 2: several chains. Bump when the shape changes; the app ignores versions it does not know
FALLBACK = {"shufersal": 1, "ramilevi": 29, "victory": 88, "yohananof": 19, "osherad": 5}  # where a missing product's price is taken from, marked as an estimate
LAST_RESORT = {"ramilevi", "victory", "yohananof", "osherad"}  # sell too few of our products in some weeks: then Shufersal online's price, also an estimate


def open_store(chain):
    """The chain's store, with the stores that stand in for what it does not sell. Those lend shelf prices, not promotions."""
    last = Store(STORE["shufersal"], chain="shufersal") if chain in LAST_RESORT else None
    fb = Store(FALLBACK[chain], chain=chain, fallback=last) if chain in FALLBACK else None
    for s in (last, fb):
        if s:
            s.promos = []
    return Store(STORE[chain], chain=chain, fallback=fb)


def file_date(name):
    """The day the chain published the price file, from its name (…-YYYYMMDD-HHMMSS.gz)."""
    d = re.search(r"-(\d{4})(\d{2})(\d{2})-\d{4,6}\.gz$", name)
    return f"{d[1]}-{d[2]}-{d[3]}"


def chain_prices(chain):
    """One chain's products, prices and promotions. An ingredient it does not sell today gets no options."""
    s = open_store(chain)
    ing, used = {}, set()
    for k in s.ing:
        src = s
        while src and not any(True for _ in src._options(k)):
            src = src.fallback
        est = src is not s
        opts = [{"code": c, "name": i["itemname"], "price": float(i["itemprice"]), "pack": p} for c, i, p in (src._options(k) if src else [])]
        if opts and not est:
            used |= {o["code"] for o in opts}
        ing[k] = {"estimated": est, "options": opts}
    promos = [{"text": p["text"], "codes": sorted(p["codes"] & used), "qty": p["qty"], "price": p["price"], "until": p["until"], **({"max": p["max"]} if p.get("max") else {})}
              for p in s.promos if p["codes"] & used]
    return {"name": NAMES[chain], "date": file_date(s.file), "file": s.file, "ingredients": ing, "promos": promos}


def prices(chains=tuple(STORE)):
    out = {c: chain_prices(c) for c in chains}
    return {"v": VERSION, "date": max(c["date"] for c in out.values()), "chains": out}


def export():
    from publish_prices import drop_doubtful  # here, because that file imports this one
    from calories import shown  # and this one is not part of the public price job
    p, defs, table = prices(), load("ingredients"), load("calories")
    left_out = {c: drop_doubtful(v) for c, v in p["chains"].items()}  # the same promotions the daily file leaves out
    gone = [f"{c}: {k}" for c, v in p["chains"].items() for k, i in v["ingredients"].items() if not i["options"]]
    if gone:
        raise SystemExit(f"no product for {gone}")
    data = {**p, "ingredients": {k: {"name": d["name"], "unit": d["unit"], "dept": d["dept"], "measures": d["measures"]} for k, d in defs.items()},
            "names": load("names"), "recipes": [{**r, "kcal": shown(r, table)} for r in load("recipes")]}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False))
    # Reference totals per chain, so the Dart engine can be checked against this one.
    r, ref = load("recipes"), []
    for chain in STORE:
        full = open_store(chain)
        full.promos = [x for x in full.promos if x["text"] not in left_out[chain]]
        for i in range(30):
            combo = [r[(i * 7 + j * 11) % len(r)] for j in range(1 + i % 6)]; people = 1 + i % 7
            ref.append({"chain": chain, "ids": [x["id"] for x in combo], "people": people, "total": full.basket(combo, people)["total"]})
    (ROOT / "app" / "test" / "reference.json").write_text(json.dumps(ref))
    print({c: (len(v["promos"]), v["date"]) for c, v in data["chains"].items()}, OUT.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    export()
