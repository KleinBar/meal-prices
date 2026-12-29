"""Build today's price file for the app and refuse to publish it if it looks wrong.

    python3 pipeline/publish_prices.py [--out publish/prices.json]

Exit code 0: file written. 1: checks failed, the previous file is left as it is.
"""
import argparse, json, re, sys
from pathlib import Path
from datetime import date
from export_app import ROOT, VERSION, chain_prices
from chains import STORE

MAX_ESTIMATED = 6          # ingredients taken from another branch
INDEX_RANGE = (0.85, 1.20)  # whole-catalogue price change allowed since the last file
JUMP = 2.5                  # one ingredient's cheapest unit price may move this much
MAX_JUMPS = 5
MAX_AGE_DAYS = 5          # a chain whose download fails keeps its old prices this long
DEEP = 0.4                # a promotion under this share of the shelf price must say its price in its own text


def unit_price(opts):
    """Cheapest price per gram, ml or unit (per kilo for loose goods)."""
    return min(o["price"] / (o["pack"] or 1000) for o in opts)


def problems(new, old=None):
    """Checks one chain's section against the same chain's previous section."""
    out = []
    est = [k for k, v in new["ingredients"].items() if v["estimated"]]
    if len(est) > MAX_ESTIMATED:
        out.append(f"{len(est)} ingredients from another branch: {est}")
    for k, v in new["ingredients"].items():
        if not v["options"] or any(o["price"] <= 0 for o in v["options"]):
            out.append(f"bad prices for {k}")
    if old:
        shared = [k for k in new["ingredients"] if k in old["ingredients"]]
        ratios = {k: unit_price(new["ingredients"][k]["options"]) / unit_price(old["ingredients"][k]["options"]) for k in shared}
        index = sum(ratios.values()) / len(ratios)
        if not INDEX_RANGE[0] <= index <= INDEX_RANGE[1]:
            out.append(f"prices moved {index:.2f}x on average since {old['date']}")
        jumps = {k: round(r, 2) for k, r in ratios.items() if r > JUMP or r < 1 / JUMP}
        if len(jumps) > MAX_JUMPS:
            out.append(f"{len(jumps)} ingredients jumped: {jumps}")
    return out


def drop_doubtful(new):
    """Leaves out promotions so cheap that they look like a misread file, unless their text states the price. Too dear is better than too cheap."""
    if not new.get("promos"):
        return []
    shelf = {o["code"]: (o["price"], o["pack"]) for v in new["ingredients"].values() for o in v["options"]}
    bad = []
    for p in new["promos"]:
        own = [shelf[c] for c in p["codes"] if c in shelf]
        one = p["price"] / p["qty"]
        said = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", p["text"])}
        # A promotion on a whole bag was written per kilo, so its text states the price of a kilo.
        ways = {p["price"], one} | {one * 1000 / pack for _, pack in own if pack}
        if own and one < DEEP * min(price for price, _ in own) and not any(abs(w - n) < 0.02 for w in ways for n in said):
            bad.append(p)
    new["promos"] = [p for p in new["promos"] if p not in bad]
    return [p["text"] for p in bad]


def fill_gaps(new, old):
    """An ingredient off the shelf today keeps its last known price, marked as an estimate."""
    gaps = [k for k, v in new["ingredients"].items() if not v["options"] and old and old["ingredients"].get(k, {}).get("options")]
    for k in gaps:
        new["ingredients"][k] = {**old["ingredients"][k], "estimated": True}
    return gaps


def build(old, chains, fetch=None):
    """New file content: [chains] downloaded and checked, every other chain copied from [old] as it is.

    A chain that fails keeps its previous section for MAX_AGE_DAYS. Returns (content or None, messages)."""
    fetch = fetch or chain_prices
    old_chains = old.get("chains", {}) if old.get("v") == VERSION else {}
    new = {k: v for k, v in old_chains.items() if k not in chains}
    notes = []
    for chain in chains:
        try:
            c = fetch(chain)
            gaps = fill_gaps(c, old_chains.get(chain))
            if gaps:
                notes.append(f"{chain}: last known price used for {gaps}")
            doubtful = drop_doubtful(c)
            if doubtful:
                notes.append(f"{chain}: promotions left out, far too cheap: {doubtful}")
            bad = problems(c, old_chains.get(chain))
        except Exception as e:  # the chain's site is down or blocks us: keep its last prices, if recent
            c, bad = None, [f"download failed: {e}"]
        if not bad:
            new[chain] = c
            continue
        notes.append(f"{chain}: NOT UPDATED: " + "; ".join(bad))
        prev = old_chains.get(chain)
        if prev and (date.today() - date.fromisoformat(prev["date"])).days <= MAX_AGE_DAYS:
            new[chain] = prev
            notes.append(f"{chain}: kept prices of {prev['date']}")
    if not new:
        return None, notes + ["no chain passed"]
    order = [k for k in STORE if k in new] + [k for k in new if k not in STORE]
    return {"v": VERSION, "date": max(new[k]["date"] for k in order), "chains": {k: new[k] for k in order}}, notes


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--out", default=str(ROOT / "publish" / "prices.json"))
    a.add_argument("--chains", default=",".join(STORE), help="chains to download; the others are copied from the current file")
    args = a.parse_args()
    out = Path(args.out)
    old = json.loads(out.read_text()) if out.exists() else {}
    new, notes = build(old, [c for c in args.chains.split(",") if c])
    for n in notes:
        print(n, file=sys.stderr)
    if new is None:
        print("NOT PUBLISHED", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(new, ensure_ascii=False, separators=(",", ":")))
    tmp.replace(out)
    print(f"published {out} ({out.stat().st_size // 1024} KB): " + ", ".join(f"{k} {v['date']}" for k, v in new["chains"].items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
