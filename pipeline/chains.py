"""Price files of several chains behind one interface: load(chain, store) -> (file name, items by code, promotions root).

Codes shorter than 8 digits are the chain's own (mostly loose produce). They get a chain prefix, like "cf:1519",
so that the same number in two chains never means the same product.
"""
import gzip, html, json, re, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
import feed

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
UA = {"User-Agent": "Mozilla/5.0"}
PREFIX = {"shufersal": "sf", "carrefour": "cf"}
# The store whose prices each chain gets: the online shop, so prices can be checked on the chain's site.
STORE = {"shufersal": 413, "carrefour": 471}
NAMES = {"shufersal": "שופרסל", "carrefour": "קרפור"}


def _get(url, tries=3):
    """Some chain sites are slow from abroad: wait longer and try again before giving up."""
    import time
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                return r.read()
        except Exception:
            if n == tries - 1:
                raise
            time.sleep(10 * (n + 1))


def _xml(b):
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        b = b.decode("utf-16").encode("utf8")
    return ET.fromstring(re.sub(rb'encoding="[^"]+"', b"", b, count=1))


def code(chain, c):
    return c if len(c) >= 8 else f"{PREFIX[chain]}:{c}"


def _items(chain, root):
    out = {}
    for e in root.iter():
        if e.tag.lower() == "item":
            d = {c.tag.lower(): (c.text or "").strip() for c in e if len(c) == 0}
            if d.get("itemcode"):
                d["itemcode"] = code(chain, d["itemcode"])
                out[d["itemcode"]] = d
    return out


def _prefix_promos(chain, root):
    for e in root.iter():
        if e.tag.lower() == "itemcode" and e.text:
            e.text = code(chain, e.text.strip())
    return root


def _carrefour_files(store, days_back=3):
    """Newest price and promotion files of one branch, looking back a few days (the listing is per day)."""
    from datetime import date, timedelta
    for d in range(days_back):
        day = (date.today() - timedelta(days=d)).strftime("%Y%m%d")
        page = html.unescape(_get(f"https://prices.carrefour.co.il/?date={day}").decode("utf8", "ignore"))
        m = re.search(r"const files = (\[.*?\]);", page, re.S)
        files = [f["name"] for f in json.loads(m[1])] if m else []
        mine = lambda kind: sorted(n for n in files if n.startswith(kind) and n.split("-")[2] == f"{store:03d}")
        if mine("PriceFull") and mine("PromoFull"):
            return day, mine("PriceFull")[-1], mine("PromoFull")[-1]
    raise RuntimeError(f"no Carrefour files for branch {store}")


def _cached(name, url):
    RAW.mkdir(parents=True, exist_ok=True)
    p = RAW / name
    if not p.exists():
        p.write_bytes(_get(url))
    return p.read_bytes()


def load(chain, store=None):
    store = store or STORE[chain]
    if chain == "shufersal":
        name, it = feed.items(store)
        _, promos = feed.fetch(feed.CAT_PROMO_FULL, store)
        return name, it, promos
    if chain == "carrefour":
        day, price, promo = _carrefour_files(store)
        base = f"https://prices.carrefour.co.il/{day}/"
        it = _items(chain, _xml(_cached(price, base + price)))
        return price, it, _prefix_promos(chain, _xml(_cached(promo, base + promo)))
    raise ValueError(chain)
