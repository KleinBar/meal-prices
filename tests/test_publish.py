import copy, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from publish_prices import problems, build, VERSION
from export_app import file_date
from pricing import Store, bag_promos, last_day, parse_promos

def file(**prices):
    return {"date": "2026-12-21", "ingredients": {k: {"estimated": False, "options": [{"price": p, "pack": 500}]} for k, p in prices.items()}}

BASE = file(**{f"i{n}": 10.0 for n in range(20)})


class Publish(unittest.TestCase):
    def test_normal_day_passes(self):
        new = copy.deepcopy(BASE); new["ingredients"]["i1"]["options"][0]["price"] = 12
        self.assertEqual(problems(new, BASE), [])

    def test_first_file_passes(self):
        self.assertEqual(problems(BASE), [])

    def test_all_prices_doubled_is_refused(self):
        self.assertTrue(problems(file(**{f"i{n}": 20.0 for n in range(20)}), BASE))

    def test_many_jumps_are_refused(self):
        new = copy.deepcopy(BASE)
        for n in range(6):
            new["ingredients"][f"i{n}"]["options"][0]["price"] = 0.5
        self.assertTrue(problems(new, BASE))

    def test_too_many_estimated_are_refused(self):
        new = copy.deepcopy(BASE)
        for n in range(7):
            new["ingredients"][f"i{n}"]["estimated"] = True
        self.assertTrue(problems(new))

    def test_date_comes_from_the_file(self):
        self.assertEqual(file_date("PriceFull7290027600007-002-413-20261221-034000.gz"), "2026-12-21")

    def test_last_day_of_a_promotion(self):
        self.assertEqual(last_day("2026-12-22T23:59:00.000"), "2026-12-22")
        self.assertEqual(last_day("2026-12-22T14:59:00.000"), "2026-12-22")
        self.assertEqual(last_day("2026-12-22T02:59:00.000"), "2026-12-21")  # Shufersal: over since the evening before
        self.assertEqual(last_day("2027-01-01T00:00:00.000"), "2026-12-31")

    def test_promotions_carry_their_last_day(self):
        import xml.etree.ElementTree as ET
        from datetime import date
        def parse(end, day):
            return parse_promos(ET.fromstring(f"<r><Promotion><PromotionID>1</PromotionID><AdditionalIsCoupon>0</AdditionalIsCoupon><ClubID>0</ClubID>"
                f"<PromotionStartDateTime>2026-12-01T00:00:00.000</PromotionStartDateTime><PromotionEndDateTime>{end}</PromotionEndDateTime><Group><PromotionItem>"
                "<ItemCode>5</ItemCode><RewardType>1</RewardType><MinQty>2</MinQty><DiscountedPrice>10</DiscountedPrice></PromotionItem></Group></Promotion></r>"), date(2026, 12, day))
        self.assertEqual(parse("2026-12-22T23:59:00.000", 22)[0]["until"], "2026-12-22")
        self.assertEqual(parse("2026-12-22T02:59:00.000", 22), [])
        self.assertEqual(parse("", 22), [])

    def test_a_bag_is_paid_for_whole(self):
        item = lambda price: {"itemname": "x", "itemprice": price, "bisweighted": "1", "lastsaledatetime": "2026-12-28T00:00:00"}
        s = Store(413, catalog={"7296073753117": item("5.9")}, promos=[])
        l = s.line("potato", 900)
        self.assertEqual((l["qty"], l["bought"], l["total"]), (1, 3100, 18.29))
        self.assertEqual(s.line("potato", 3200)["total"], 36.58)
        loose = Store(413, catalog={"rl:7290000000111": item("3.9"), "rl:7290000000422": item("7.9")}, promos=[])
        self.assertEqual(loose.line("potato", 900)["total"], 7.11)    # loose is cheaper for a little
        self.assertEqual(loose.line("potato", 3000)["total"], 14.82)  # and the bag for a lot

    def test_a_kilo_promotion_becomes_a_bag_price(self):
        p = {"id": "1", "text": "", "codes": {"a", "b"}, "qty": 0.1, "price": 0.5, "until": "2026-12-30"}
        self.assertEqual([(q["codes"], q["qty"], q["price"]) for q in bag_promos([p], {"a": 3000})], [({"b"}, 0.1, 0.5), ({"a"}, 1.0, 15.0)])
        self.assertEqual(bag_promos([{**p, "codes": {"a"}, "qty": 5}], {"a": 3000}), [])

    def test_zero_price_is_refused(self):
        new = copy.deepcopy(BASE); new["ingredients"]["i3"]["options"][0]["price"] = 0
        self.assertTrue(problems(new))

    def test_only_the_named_chain_is_downloaded(self):
        old = {"v": VERSION, "chains": {"shufersal": dict(BASE, date="2026-12-20"), "carrefour": dict(BASE, date="2026-12-19")}}
        seen = []
        def fetch(c):
            seen.append(c); return dict(BASE, date="2026-12-22")
        new, _ = build(old, ["carrefour"], fetch)
        self.assertEqual(seen, ["carrefour"])
        self.assertEqual(new["chains"]["shufersal"]["date"], "2026-12-20")
        self.assertEqual(new["chains"]["carrefour"]["date"], "2026-12-22")
        self.assertEqual(new["date"], "2026-12-22")

    def test_a_missing_product_keeps_its_last_price_as_an_estimate(self):
        old = {"v": VERSION, "chains": {"carrefour": copy.deepcopy(BASE)}}
        today = copy.deepcopy(BASE); today["ingredients"]["i4"] = {"estimated": True, "options": []}
        new, notes = build(old, ["carrefour"], lambda c: today)
        self.assertEqual(new["chains"]["carrefour"]["ingredients"]["i4"], {"estimated": True, "options": [{"price": 10.0, "pack": 500}]})
        self.assertIn("i4", notes[0])

    def test_a_product_that_never_had_a_price_is_refused(self):
        self.assertTrue(problems({**BASE, "ingredients": {**BASE["ingredients"], "x": {"estimated": True, "options": []}}}, BASE))

    def test_a_failed_chain_keeps_recent_prices_and_drops_old_ones(self):
        from datetime import date, timedelta
        recent = str(date.today() - timedelta(days=2)); stale = str(date.today() - timedelta(days=9))
        def boom(c): raise OSError("timed out")
        new, notes = build({"v": VERSION, "chains": {"carrefour": dict(BASE, date=recent)}}, ["carrefour"], boom)
        self.assertEqual(new["chains"]["carrefour"]["date"], recent)
        new, _ = build({"v": VERSION, "chains": {"carrefour": dict(BASE, date=stale)}}, ["carrefour"], boom)
        self.assertIsNone(new)


if __name__ == "__main__":
    unittest.main()
