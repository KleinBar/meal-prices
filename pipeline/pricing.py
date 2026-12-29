"""Turn ingredient amounts into a real basket: whole packs, live prices, shelf promotions."""
import json, math, re
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from feed import CAT_PROMO_FULL, fetch, items

DATA = Path(__file__).resolve().parent.parent / "data"
ONLINE = 413
STALE_DAYS = 14          # not sold for this long: treat as not on the shelf
DAY_STARTS = 8           # a promotion ending before this hour is over that day (Shufersal ends them at 02:59)
WEIGHT_STEP = 100        # loose produce and meat are bought in 100 g steps


def load(name):
    return json.loads((DATA / f"{name}.json").read_text())


def last_day(end):
    """Last shopping day of a promotion that ends at `end` (…T02:59 means the evening before), as YYYY-MM-DD."""
    return str((datetime.fromisoformat(end[:19]) - timedelta(hours=DAY_STARTS)).date())


def kilos_price(qty, price, per_kilo, text):
    """What `qty` kilos cost in a promotion on loose goods. A chain sometimes writes the price of one kilo there instead
    ("3 kg for 70" as 2.8 kg, 23.33); then the per-kilo field repeats the same number. 0 when nothing tells which it is."""
    if qty <= 1 or abs(price - per_kilo) > 0.02:
        return price
    said = re.search(r"(\d+(?:\.\d+)?)\s*(?:קג|ק\"ג|ק)?\s*ב\s*-?\s*(\d+(?:\.\d+)?)", text)
    if said:
        n, total = float(said[1]), float(said[2])
        if abs(price - total) < 0.02:
            return price
        if n and abs(price - total / n) < 0.02:
            return round(price * qty, 2)
    return 0


LIMIT = re.compile(r"(?:מוגבל\s*ל?\s*ק?|מוג'?|(?:^|\s)מו(?=\d)|עד)\s*-?\s*(\d+)(?!\d|\s*%|[./]\d)\s*(מימוש)?")


def most(text, qty, weighted, redemptions="", max_qty=""):
    """How much of a product a promotion covers at most, in its own units (kilos for loose goods), or None. The chains write it in the
    text ("מוגבל ל3", "מו3", "מוג 3", "עד3ק"), and for packs some also fill in a field. In the fields of loose goods the unit is not the same everywhere."""
    number = lambda v: float(v) if re.fullmatch(r"\d+(\.\d+)?", v or "") else 0
    found = []
    said = LIMIT.search(text)
    if said and float(said[1]):
        n = float(said[1])
        found.append(n * qty if said[2] or n < qty else n)
    if not weighted:
        found += [v for v in (number(redemptions) * qty, number(max_qty)) if v >= qty]
    return min(found, default=None)


def parse_promos(root, today):
    """Plain shelf promotions only: everyone, no coupon, no minimum spend, valid today."""
    out, t = [], lambda e, x: (e.findtext(x) or "").strip()
    for p in root.iter("Promotion"):
        if t(p, "AdditionalIsCoupon") != "0" or not t(p, "ClubID").startswith("0"):
            continue
        try:
            until = last_day(t(p, "PromotionEndDateTime"))
        except ValueError:   # no readable end: we cannot tell when to stop showing it
            continue
        if not t(p, "PromotionStartDateTime")[:10] <= str(today) <= until:
            continue
        if t(p, "PromotionDays"):
            continue
        for g in p.iter("Group"):
            if float(t(g, "MinPurchaseAmount") or 0) > 0:
                continue
            codes, terms, limits = set(), set(), set()
            for x in g.iter("PromotionItem"):
                if t(x, "RewardType") in ("1", "3", "10") and t(x, "DiscountedPrice") and t(x, "MinQty"):
                    codes.add(t(x, "ItemCode"))
                    qty, price, loose = float(t(x, "MinQty")), float(t(x, "DiscountedPrice")), t(x, "bIsWeighted") == "1"
                    if qty < 0.1 and loose:
                        qty, price = 0.1, round(price / 10, 4)   # "from 10 grams": the price is per kilo
                    elif loose:
                        price = kilos_price(qty, price, float(t(x, "DiscountedPricePerMida") or 0), t(p, "PromotionDescription"))
                    terms.add((qty, price))
                    limits.add(most(t(p, "PromotionDescription"), qty, loose, t(p, "RedemptionLimit"), t(x, "MaxQty")))
            if codes and len(terms) == 1:
                (qty, price), = terms
                if qty > 0 and price > 0:
                    out.append({"id": t(p, "PromotionID"), "text": t(p, "PromotionDescription"),
                                "codes": codes, "qty": qty, "price": price, "until": until, "max": min(limits - {None}, default=None)})
    return out


def bag_promos(promos, bags):
    """A per-kilo promotion on a product sold by the bag becomes a price for one bag; one that needs more than a bag is left out."""
    out = []
    for p in promos:
        own = p["codes"] & bags.keys()
        if p["codes"] - own:
            out.append({**p, "codes": p["codes"] - own})
        top = p.get("max")
        out += [{**p, "codes": {c}, "qty": 1.0, "price": round(p["price"] / p["qty"] * bags[c] / 1000, 2), "max": top and max(1.0, top * 1000 // bags[c])}
                for c in sorted(own) if p["qty"] <= bags[c] / 1000]
    return out


class Store:
    def __init__(self, store_id, today=None, catalog=None, promos=None, fallback=None, chain="shufersal"):
        self.id, self.today, self.fallback, self.chain = store_id, today or date.today(), fallback, chain
        if catalog is None and chain != "shufersal":
            import chains
            self.file, catalog, root = chains.load(chain, store_id)
            promos = parse_promos(root, self.today)
        elif catalog is None:
            self.file, catalog = items(store_id)
            if store_id == ONLINE:
                catalog = {**load("site_extra"), **catalog}
            promos = parse_promos(fetch(CAT_PROMO_FULL, store_id)[1], self.today)
        self.catalog, self.promos = catalog, promos or []
        newest = max(i["lastsaledatetime"][:10] for i in catalog.values())
        self.cutoff = str((datetime.fromisoformat(newest) - timedelta(days=STALE_DAYS)).date())
        self.ing, self._memo = load("ingredients"), {}
        self.promos = bag_promos(self.promos, {c: b["bag"] for i in self.ing.values() for c, b in i["products"].items()
                                               if isinstance(b, dict) and self.catalog.get(c, {}).get("bisweighted") == "1"})

    def _options(self, key):
        for code, pack in self.ing[key]["products"].items():
            i = self.catalog.get(code)
            if i and i["lastsaledatetime"][:10] >= self.cutoff:
                if isinstance(pack, dict):   # priced per kilo but sold only as a whole bag: pay for the bag
                    pack = pack["bag"]
                    if i.get("bisweighted") == "1":
                        i = {**i, "itemprice": str(round(float(i["itemprice"]) * pack / 1000, 2))}
                yield code, i, pack

    def line(self, key, amount):
        """Cheapest way to buy at least `amount` of one ingredient."""
        memo = (key, round(amount, 3))
        if memo not in self._memo:
            self._memo[memo] = self._line(key, amount)
        return dict(self._memo[memo])

    def _line(self, key, amount):
        best = None
        for code, i, pack in self._options(key):
            price = float(i["itemprice"])
            if pack is None:
                qty = math.ceil(round(amount / WEIGHT_STEP, 6)) * WEIGHT_STEP / 1000   # kg
                bought = qty * 1000
            else:
                qty = math.ceil(round(amount / pack, 6))
                bought = qty * pack
            row = {"key": key, "code": code, "name": i["itemname"], "qty": qty, "weighted": pack is None,
                   "unit_price": price, "shelf": round(qty * price, 2), "need": amount, "bought": bought}
            row["total"] = round(row["shelf"] - sum(d for _, d in self._discounts([row])), 2)
            if best is None or (row["total"], bought) < (best["total"], best["bought"]):
                best = row
        if best is None and self.fallback:
            best = {**self.fallback.line(key, amount), "estimated": True}
        if best is None:
            raise LookupError(f"no product for {key} in store {self.id}")
        return best

    def _discounts(self, lines):
        """Apply promotions, mixing products inside one promotion; each line is discounted once."""
        found = []
        for p in self.promos:
            rows = [l for l in lines if l["code"] in p["codes"] and not l.get("estimated")]
            n = sum(l["qty"] for l in rows)
            if not rows or n + 1e-9 < p["qty"]:
                continue
            top = min(n, p.get("max") or n)   # what is over the limit costs the shelf price
            if rows[0]["weighted"]:
                saving = sum(l["shelf"] for l in rows) * top / n - top * p["price"] / p["qty"]
            else:
                units = sorted((l["unit_price"] for l in rows for _ in range(int(l["qty"]))), reverse=True)
                sets = int(top // p["qty"])
                saving = sum(units[: int(sets * p["qty"])]) - sets * p["price"]
            if saving > 0.004:
                found.append((saving, p, {l["code"] for l in rows}))
        used, out = set(), []
        for saving, p, codes in sorted(found, key=lambda f: -f[0]):
            if not codes & used:
                used |= codes
                out.append((p, round(saving, 2)))
        return out

    def basket(self, recipes, people=4, have=()):
        need = defaultdict(float)
        for r in recipes:
            for k, a in r["ingredients"].items():
                if k not in have:
                    need[k] += a * people / r["serves"]
        lines = [self.line(k, a) for k, a in need.items()]
        deals = self._discounts(lines)
        shelf = sum(l["shelf"] for l in lines)
        return {"lines": lines, "deals": deals, "shelf": round(shelf, 2),
                "total": round(shelf - sum(d for _, d in deals), 2)}
