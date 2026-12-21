"""Download and parse Shufersal's public price files (published under the Israeli food law)."""
import gzip, html, json, re, sys, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
BASE = "https://prices.shufersal.co.il/FileObject/UpdateCategory?catID={cat}&storeId={store}"
CAT_PRICE_FULL, CAT_PROMO_FULL, CAT_STORES = 2, 4, 5


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read()


def fetch(cat, store):
    """Return (file name, xml root) of the newest file in a category."""
    page = html.unescape(_get(BASE.format(cat=cat, store=store)).decode("utf8", "ignore"))
    links = re.findall(r'href="(https?://[^"]+\.gz[^"]*)"', page)
    if not links:
        raise RuntimeError(f"no file for category {cat}, store {store}")
    name = lambda u: re.sub(r"\?.*", "", u).split("/")[-1]
    url = max(links, key=name)
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / name(url)
    if not path.exists():
        path.write_bytes(_get(url))
    return path.name, ET.fromstring(gzip.decompress(path.read_bytes()))


def rows(root, tag):
    for e in root.iter():
        if e.tag.lower() == tag:
            yield {c.tag.lower(): (c.text or "").strip() for c in e if len(c) == 0}


def items(store):
    name, root = fetch(CAT_PRICE_FULL, store)
    return name, {i["itemcode"]: i for i in rows(root, "item")}


if __name__ == "__main__":
    _, root = fetch(CAT_STORES, 0)
    for s in rows(root, "store"):
        print(s.get("storeid"), s.get("storename"), "|", s.get("city"), "|", s.get("subchainname"))
