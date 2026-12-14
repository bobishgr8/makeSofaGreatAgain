"""Shape checks for matching that hold with any settings file, so they run
with the committed placeholder settings too."""

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import matching_settings  # noqa: E402
from app.matching import next_available  # noqa: E402
from app.scoring import score_match  # noqa: E402

TODAY = date(2026, 12, 5)


def case(**fields):
    return {"id": "case-1", "socialWorkerId": "sw-1", "status": "open", "needs": [{"category": "sofa"}], **fields}


class SettingsTests(unittest.TestCase):
    def test_the_example_file_loads(self):
        settings = matching_settings.load(matching_settings.EXAMPLE)
        self.assertIn("min_score", settings)

    def test_a_file_missing_keys_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(json.dumps({"min_score": 1}), encoding="utf-8")
            with self.assertRaises(matching_settings.SettingsError):
                matching_settings.load(path)

    def test_an_unreadable_file_is_refused(self):
        with self.assertRaises(matching_settings.SettingsError):
            matching_settings.load(Path(tempfile.gettempdir()) / "no-such-settings.json")


class ScoreShapeTests(unittest.TestCase):
    def test_parts_add_up(self):
        item = {
            "status": "available", "category": "Couch", "condition": "like_new",
            "location": {"district": "Bedok"}, "dimensionsCm": {"width": 150, "depth": 80, "height": 80},
        }
        result = score_match(item, case(location={"district": "Bedok"}), TODAY)
        self.assertIsNotNone(result)
        self.assertEqual(result["fit"] + result["feasibility"], result["earned"])
        self.assertGreaterEqual(result["score"], 0)
        self.assertLessEqual(result["score"], 100)
        self.assertIsInstance(result["reasons"], list)

    def test_other_categories_are_not_scored(self):
        self.assertIsNone(score_match({"status": "available", "category": "bed"}, case(), TODAY))


class NextAvailableTests(unittest.TestCase):
    def test_earliest_of_held_and_future_items(self):
        held = {
            "status": "matched", "category": "sofa",
            "activeMatch": {"caseId": "case-9", "connectBy": datetime(2026, 12, 9, tzinfo=timezone.utc)},
        }
        later = {"status": "available", "category": "sofa", "collection": {"availableFrom": "2026-12-20"}}
        connected = {
            "status": "matched", "category": "sofa",
            "activeMatch": {"caseId": "case-8", "connectBy": datetime(2026, 12, 6, tzinfo=timezone.utc),
                            "connectedAt": datetime(2026, 12, 4, tzinfo=timezone.utc)},
        }
        other = {"status": "available", "category": "bed", "collection": {"availableFrom": "2026-12-07"}}
        self.assertEqual(next_available([held, later, connected, other], case(), TODAY), "2026-12-09")
        self.assertIsNone(next_available([connected, other], case(), TODAY))


if __name__ == "__main__":
    unittest.main()
