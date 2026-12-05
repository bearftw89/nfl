"""Circa Million spreads sheet: outlined text, read via vector layout + OCR. Needs tesseract."""
import json
import shutil
import unittest
from pathlib import Path

from scraper.circa_card import parse_million_card
from scraper.circa_scrape import classify, week_of
from scraper.teams import TEAMS

FIX = Path(__file__).parent / "fixtures" / "Circa-Sports-Million-VIII-Contest-Point-Spreads-Week-3.pdf"
WEEK3 = {  # (fav, line, dog) straight off the sheet
    ("GB", -4.5, "ATL"), ("SEA", -7.5, "WSH"), ("CIN", -3.5, "PIT"), ("DET", -6.5, "NYJ"), ("NYG", -2.5, "TEN"),
    ("JAX", -3, "NE"), ("KC", -11.5, "MIA"), ("HOU", -1.5, "IND"), ("CAR", -2.5, "CLE"), ("BUF", -7, "LAC"),
    ("MIN", -1, "TB"), ("SF", -8.5, "ARI"), ("NO", -3, "LV"), ("BAL", -3, "DAL"), ("LAR", -2.5, "DEN"), ("PHI", -4.5, "CHI")}


@unittest.skipUnless(shutil.which("tesseract"), "tesseract not installed")
class CircaCard(unittest.TestCase):
    def test_week3(self):
        games, problems = parse_million_card(FIX.read_bytes(), TEAMS)
        self.assertEqual(problems, [])
        self.assertEqual({(g["fav"]["abbr"], g["fav"]["line"], g["dog"]["abbr"]) for g in games}, WEEK3)
        self.assertTrue(all(g["dog"]["line"] == -g["fav"]["line"] for g in games))
        brazil = next(g for g in games if g["fav"]["abbr"] == "BAL")
        self.assertTrue(brazil["neutral"])
        self.assertFalse(brazil["fav"]["home"] or brazil["dog"]["home"])


class Discover(unittest.TestCase):
    def test_classify(self):
        n = "Circa-Sports-Million-VIII-Contest-Point-Spreads-Week-3.pdf"
        self.assertEqual(classify(n), ("millio", "card"))
        self.assertEqual(week_of(n), 3)


if __name__ == "__main__":
    unittest.main()


class TestAnonymousAvailability(unittest.TestCase):
    def test_resolve_anonymous(self):
        from scraper.circa import resolve_anonymous
        prev_used = {"A-1": ["NE", "KC"], "B-1": ["NE", "KC"], "C-1": ["DAL"]}
        picks = [{"id": "A-1", "pick": "SF"}, {"id": "B-1", "pick": "BUF"}, {"id": "C-1", "pick": "SF"}]
        got = resolve_anonymous([["BUF", "KC", "NE"], ["SF", "DAL"]], prev_used, picks)
        self.assertEqual(got, {"B-1": ["BUF", "KC", "NE"], "C-1": ["SF", "DAL"]})
        # no entry matches -> refuse to guess
        self.assertIsNone(resolve_anonymous([["ZZZ"]], prev_used, picks))
        # two entries with identical sets, one row -> ambiguous -> refuse
        prev2 = {"A-1": ["NE"], "B-1": ["NE"]}
        picks2 = [{"id": "A-1", "pick": "SF"}, {"id": "B-1", "pick": "SF"}]
        self.assertIsNone(resolve_anonymous([["NE", "SF"]], prev2, picks2))


class TestSheetEntryCount(unittest.TestCase):
    def _w(self, text, x, top):
        return {"text": text, "x0": x, "x1": x + 10, "top": top}

    def test_expected_total(self):
        from scraper.circa import _expected_total
        words = [self._w("TEAM", 0, 50), self._w("AVAILABILITY", 20, 50)]
        for i, (n, pct) in enumerate([(88, "100.0%"), (44, "50.0%"), (22, "25.0%"), (0, "0.0%")]):
            words += [self._w(str(n), 100 + i * 40, 50), self._w(pct, 100 + i * 40, 58)]
        self.assertEqual(_expected_total(words), 88)

    def test_expected_total_refuses_when_unreadable_or_inconsistent(self):
        from scraper.circa import _expected_total
        self.assertIsNone(_expected_total([self._w("ENTRY", 0, 10)]))
        words = [self._w("AVAILABILITY", 20, 50), self._w("10", 100, 50), self._w("100.0%", 100, 58),
                 self._w("5", 140, 50), self._w("100.0%", 140, 58)]          # 10 vs 5 entries
        self.assertIsNone(_expected_total(words))


class TestShortSurvivorFields(unittest.TestCase):
    def test_plausible_survivors(self):
        from scraper.circa import plausible_survivors
        prev = {f"E{i}": [] for i in range(88)}
        alive = {f"E{i}" for i in range(83)}
        # 83 survivors after week 12b, in line with who actually won
        self.assertTrue(plausible_survivors(list(alive), prev, alive))
        # a few no-pick entries stay alive, so a small difference is fine
        self.assertTrue(plausible_survivors(list(alive) + ["E84", "E85"], prev, alive))
        # a truncated parse (page 1 only) is not
        self.assertFalse(plausible_survivors(list(alive)[:40], prev, alive))
        # someone who was not alive last week -> wrong file / wrong week
        self.assertFalse(plausible_survivors(list(alive)[:82] + ["STRANGER"], prev, alive))
        # nothing to compare against -> never guess
        self.assertFalse(plausible_survivors(list(alive), prev, None))

    def test_plausible_picks(self):
        from scraper.circa import plausible_picks
        used = {f"E{i}": [] for i in range(88)}
        self.assertTrue(plausible_picks([f"E{i}" for i in range(88)], used))
        self.assertTrue(plausible_picks([f"E{i}" for i in range(86)], used))       # 2 missed the deadline
        self.assertFalse(plausible_picks([f"E{i}" for i in range(40)], used))      # truncated
        self.assertTrue(plausible_picks([f"E{i}" for i in range(87)] + ["E7-MANGLED"], used))   # one glued-digit id
        self.assertFalse(plausible_picks([f"X{i}" for i in range(88)], used))                  # wrong file entirely
        self.assertFalse(plausible_picks(["E1", "NOT-ON-LIST"], used))
        self.assertFalse(plausible_picks([f"E{i}" for i in range(88)], None))
