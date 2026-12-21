"""Everyday products missing from the price file but sold on the site. Refreshes data/site_extra.json."""
import json, re, urllib.request
from datetime import date
from pathlib import Path
OUT = Path(__file__).resolve().parent.parent / "data" / "site_extra.json"
CODES = {"7296073751045": "0", "7296073754848": None}  # garlic net; packed carrots

def fetch(code):
    req = urllib.request.Request(f"https://www.shufersal.co.il/online/he/p/P_{code}", headers={"User-Agent": "Mozilla/5.0"})
    t = urllib.request.urlopen(req, timeout=25).read().decode("utf8", "ignore")
    price = re.search(r'"price" content="([\d.]+)"', t)[1]
    name = re.search(r'"productName":"([^"]+)"', t)[1]
    per = re.search(r'([\d.]+)&nbsp;ש"ח ל- ([^<]+)', t)
    return {"itemcode": code, "itemname": name, "itemprice": price, "per": per[2].strip() if per else "", "bisweighted": "1" if per and "ק" in per[2] else "0", "lastsaledatetime": f"{date.today()}T00:00:00", "source": "site"}

if __name__ == "__main__":
    d = {c: fetch(c) for c in CODES}
    OUT.write_text(json.dumps(d, ensure_ascii=False, indent=1)); print(d)
