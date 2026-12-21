"""Build today's price file for the app and refuse to publish it if it looks wrong.

    python3 pipeline/publish_prices.py [--out publish/prices.json]

Exit code 0: file written. 1: checks failed, the previous file is left as it is.
"""
import argparse, json, sys
from pathlib import Path
from export_app import ROOT, prices

MAX_ESTIMATED = 6          # ingredients taken from another branch
INDEX_RANGE = (0.85, 1.20)  # whole-catalogue price change allowed since the last file
JUMP = 2.5                  # one ingredient's cheapest unit price may move this much
MAX_JUMPS = 5


def unit_price(opts):
    """Cheapest price per gram, ml or unit (per kilo for loose goods)."""
    return min(o["price"] / (o["pack"] or 1000) for o in opts)


def problems(new, old=None):
    out = []
    est = [k for k, v in new["ingredients"].items() if v["estimated"]]
    if len(est) > MAX_ESTIMATED:
        out.append(f"{len(est)} ingredients from another branch: {est}")
    for k, v in new["ingredients"].items():
        if not v["options"] or any(o["price"] <= 0 for o in v["options"]):
            out.append(f"bad prices for {k}")
    if old and old.get("v") == new["v"]:
        shared = [k for k in new["ingredients"] if k in old["ingredients"]]
        ratios = {k: unit_price(new["ingredients"][k]["options"]) / unit_price(old["ingredients"][k]["options"]) for k in shared}
        index = sum(ratios.values()) / len(ratios)
        if not INDEX_RANGE[0] <= index <= INDEX_RANGE[1]:
            out.append(f"prices moved {index:.2f}x on average since {old['date']}")
        jumps = {k: round(r, 2) for k, r in ratios.items() if r > JUMP or r < 1 / JUMP}
        if len(jumps) > MAX_JUMPS:
            out.append(f"{len(jumps)} ingredients jumped: {jumps}")
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--out", default=str(ROOT / "publish" / "prices.json"))
    out = Path(a.parse_args().out)
    old = json.loads(out.read_text()) if out.exists() else None
    new = prices()
    bad = problems(new, old)
    if bad:
        print("NOT PUBLISHED:\n- " + "\n- ".join(bad), file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(new, ensure_ascii=False, separators=(",", ":")))
    tmp.replace(out)
    print(f"published {out} ({out.stat().st_size // 1024} KB, prices of {new['date']}, {new['file']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
