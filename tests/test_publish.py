import copy, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from publish_prices import problems
from export_app import file_date

def file(**prices):
    return {"v": 1, "date": "2026-12-21", "ingredients": {k: {"estimated": False, "options": [{"price": p, "pack": 500}]} for k, p in prices.items()}}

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

    def test_zero_price_is_refused(self):
        new = copy.deepcopy(BASE); new["ingredients"]["i3"]["options"][0]["price"] = 0
        self.assertTrue(problems(new))


if __name__ == "__main__":
    unittest.main()
