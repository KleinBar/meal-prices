"""Fail when a chain's prices are old, so that someone hears about it. Runs after the daily job: GitHub mails the owner about a failed run.

    python3 pipeline/check_fresh.py docs/prices.json
"""
import json, sys
from datetime import date

from chains import STORE

MAX_DAYS = 1  # yesterday's prices are fine: some chains publish late in the day


def stale(prices, today=None):
    """Chains whose prices are older than MAX_DAYS, with the date they are from."""
    today = today or date.today()
    return {k: v["date"] for k, v in prices["chains"].items() if (today - date.fromisoformat(v["date"])).days > MAX_DAYS}


def missing(prices):
    """Chains that are not in the file at all: the daily job drops a chain whose prices are too old."""
    return [k for k in STORE if k not in prices["chains"]]


if __name__ == "__main__":
    prices = json.load(open(sys.argv[1]))
    old, gone = stale(prices), missing(prices)
    for k, d in old.items():
        print(f"::error::{k}: prices are from {d}")
    for k in gone:
        print(f"::error::{k}: no prices in the file")
    sys.exit(1 if old or gone else 0)
