"""Price files of several chains behind one interface: load(chain, store) -> (file name, items by code, promotions root).

Codes shorter than 8 digits are the chain's own (mostly loose produce). They get a chain prefix, like "cf:1519",
so that the same number in two chains never means the same product. The same goes for 7290000000xxx, which looks like a
barcode but is also numbered by each chain (…138 is cabbage at Shufersal and sweet potato at Rami Levi); there only
Shufersal's codes stay bare.
"""
import gzip, html, http.cookiejar, io, json, re, urllib.parse, urllib.request, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
import feed

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
UA = {"User-Agent": "Mozilla/5.0"}
PREFIX = {"shufersal": "sf", "carrefour": "cf", "ramilevi": "rl", "victory": "vi", "yohananof": "yo", "osherad": "oa"}
# The store whose prices each chain gets: the online shop where the chain publishes one (Shufersal, Carrefour, Victory),
# otherwise one large branch.
STORE = {"shufersal": 413, "carrefour": 471, "ramilevi": 1, "victory": 97, "yohananof": 17, "osherad": 26}
NAMES = {"shufersal": "שופרסל", "carrefour": "קרפור", "ramilevi": "רמי לוי", "victory": "ויקטורי", "yohananof": "יוחננוף", "osherad": "אושר עד"}
# Public user names (no password) of the shared portal where these chains publish by law.
PORTAL = {"ramilevi": "RamiLevi", "yohananof": "yohananof", "osherad": "osherad"}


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
    elif b[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(b))
        b = z.read(z.namelist()[0])
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        b = b.decode("utf-16").encode("utf8")
    return ET.fromstring(re.sub(rb'encoding="[^"]+"', b"", b, count=1))


def code(chain, c):
    own = len(c) < 8 or (chain != "shufersal" and re.fullmatch(r"7290000000\d{3}", c))
    return f"{PREFIX[chain]}:{c}" if own else c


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


def _newest(files, kind, store):
    """Newest file of one kind for one branch. Names end with -<branch>-<date>-<time>.gz; retired branches have old dates."""
    mine = [n for n in files if re.match(rf"{kind}\d", n) and int(n.split("-")[2]) == store]
    if not mine:
        raise RuntimeError(f"no {kind} file for branch {store}")
    return max(mine, key=lambda n: n.split("-", 3)[3])


class _Portal:
    """url.publishedprices.co.il: log in with the chain's public user name, list its files, download."""
    BASE = "https://url.publishedprices.co.il"

    def __init__(self, user):
        self.http = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        token = self._token(self._open("/login"))
        self.token = self._token(self._open("/login/user", {"username": user, "password": "", "csrftoken": token}))

    def _open(self, path, form=None):
        return self.http.open(self.BASE + path, urllib.parse.urlencode(form).encode() if form else None, timeout=120).read()

    @staticmethod
    def _token(page):
        return re.search(r'csrftoken" content="([^"]*)', page.decode("utf8", "ignore"))[1]

    def files(self):
        """The full files only. The whole listing of a large chain (8,000 names) takes the site minutes to build."""
        form = {"csrftoken": self.token, "sEcho": 1, "iDisplayStart": 0, "iDisplayLength": 100000, "cd": "/"}
        return [f["fname"] for kind in ("PriceFull", "PromoFull") for f in json.loads(self._open("/file/json/dir", {**form, "sSearch": kind}))["aaData"]]

    def get(self, name):
        return self._open("/file/d/" + name)


VICTORY = "https://laibcatalog.co.il/webapi/"


def _source(chain):
    """(file names, download function) of a chain."""
    if chain in PORTAL:
        p = _Portal(PORTAL[chain])
        return p.files(), p.get
    names = [f["fileName"] for f in json.loads(_get(VICTORY + "api/getfiles?edi=7290696200003"))]
    return names, lambda n: _get(VICTORY + "7290696200003/" + n)


def _cached(name, url):
    RAW.mkdir(parents=True, exist_ok=True)
    p = RAW / name
    if not p.exists():
        p.write_bytes(url() if callable(url) else _get(url))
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
    if chain in STORE:
        files, get = _source(chain)
        price, promo = _newest(files, "PriceFull", store), _newest(files, "PromoFull", store)
        it = _items(chain, _xml(_cached(price, lambda: get(price))))
        return price, it, _prefix_promos(chain, _xml(_cached(promo, lambda: get(promo))))
    raise ValueError(chain)
