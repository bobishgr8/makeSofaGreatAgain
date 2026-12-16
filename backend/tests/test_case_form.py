"""PRD EPIC 5a, the social worker request form: the scenario checklist (section
7), for the parts the server owns (what a case stores, and how the matcher reads
it). The form's own behaviour (sliders, the Others page) is in the frontend."""

import re
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from werkzeug.exceptions import BadRequest  # noqa: E402

from app import case_spec as spec  # noqa: E402
from app import cases, rules  # noqa: E402

TODAY = date(2026, 12, 15)
ROOT = Path(__file__).resolve().parents[2]


def item(category, subcategory=None, details=None, **fields):
    return {
        "id": "item-1", "category": category, "subcategory": subcategory, "condition": "good",
        "details": {"working": "Yes", "conditionIssues": ["none"], **(details or {})},
        "dimensionsCm": {"width": 80, "depth": 60, "height": 90}, "dimensionsApproximate": False,
        **fields,
    }


def case_for(need, **fields):
    return {"needs": [cases.clean_need(need)], "household": {}, "delivery": {"hasLift": True}, **fields}


def checks(item_, case, rule_name):
    return [c for c in rules.evaluate(item_, case, TODAY)["checks"] if c["rule"] == rule_name]


def verdict(item_, case):
    return rules.evaluate(item_, case, TODAY)["verdict"]


class QuestionBankTests(unittest.TestCase):
    def test_every_supported_subtype_has_its_questions(self):
        self.assertEqual(spec.questions_for("washing_machine", "front_load"),
                         ("L01", "L02", "L03", "L04", "Z01", "Z02"))
        self.assertEqual(spec.questions_for("fridge", "two_door"), ("F01", "F02", "F03", "L03", "Z01", "Z02"))
        self.assertNotIn("F02", spec.questions_for("fridge", "single_door"))
        self.assertIn("S04", spec.questions_for("sofa", "sofa_bed"))
        self.assertEqual(spec.questions_for("table", "coffee_table"), ("Z01", "Z02"))
        for category, subtypes in spec.SUBTYPES.items():
            for subtype in subtypes:
                spec.questions_for(category, subtype)  # every subtype resolves

    def test_dryer_has_no_washer_water_or_user_questions(self):
        ids = spec.questions_for("washing_machine", "dryer")
        self.assertNotIn("L04", ids)
        self.assertNotIn("L01", ids)
        self.assertIn("L05", ids)

    def test_standing_fan_skips_sizing(self):
        self.assertEqual(spec.questions_for("standing_fan", "standing_fan"), ())
        need = cases.clean_need({"category": "standing_fan"})
        self.assertEqual(need["subtype"], "standing_fan")
        self.assertNotIn("maxDimensionsCm", need)

    def test_frontend_subtypes_match(self):
        """frontend/src/common/caseSpec.ts mirrors case_spec.SUBTYPES."""
        source = (ROOT / "frontend/src/common/caseSpec.ts").read_text(encoding="utf-8")
        start = source.index("export const SUBTYPES")
        block = source[start:source.index("\n};", start)]
        for category, subtypes in spec.SUBTYPES.items():
            match = re.search(rf"\n  {category}: \[\n(.*?)\n  \],", block, re.S)
            self.assertIsNotNone(match, category)
            self.assertEqual(tuple(re.findall(r'\["(\w+)"', match.group(1))), subtypes, category)


class WasherTests(unittest.TestCase):
    def test_capacity_guidance_and_preset(self):
        self.assertEqual(spec.suggested_kg("5-6", "no"), (9, 10))
        self.assertEqual(spec.suggested_kg("5-6", "yes"), (11, 12))
        self.assertIsNone(spec.suggested_kg("10+", "no"))
        self.assertEqual(spec.washer_preset(9), (60, 65, 85))

    def test_load_outside_the_range_ranks_lower_but_shows(self):
        case = case_for({"category": "washing_machine", "subtype": "front_load", "loadKg": {"min": 8, "max": 10}})
        small = checks(item("washing_machine", "Front Load", {"capacityKg": "6"}), case, "capacity")
        self.assertEqual(small[0]["verdict"], rules.ELIGIBLE)
        self.assertIn("smaller than the 8-10 kg", small[0]["reason"])
        self.assertTrue(small[0]["rankPenalty"])
        self.assertEqual(checks(item("washing_machine", "Front Load", {"capacityKg": "9"}), case, "capacity"), [])

    def test_dryer_does_not_fill_a_washer_request(self):
        case = case_for({"category": "washing_machine", "subtype": "front_load", "alternatives": []})
        self.assertEqual(verdict(item("washing_machine", "Dryer"), case), rules.INELIGIBLE)

    def test_no_water_point_is_flagged(self):
        case = case_for({"category": "washing_machine", "subtype": "top_load", "waterInlet": "no",
                         "drainage": "yes", "powerSocket": "not_sure"})
        note = checks(item("washing_machine", "Top Load"), case, "utilities")[0]["reason"]
        self.assertIn("no water supply", note)
        self.assertIn("power socket not confirmed", note)


class SizingTests(unittest.TestCase):
    def test_gross_space_loses_the_allowances_once(self):
        need = cases.clean_need({"category": "washing_machine", "subtype": "top_load",
                                 "space": {"width": 65, "depth": 80, "height": 140, "basis": "gross"}})
        self.assertEqual(need["maxDimensionsCm"], {"width": 60, "depth": 65, "height": 90})
        self.assertEqual(need["spaceEnteredCm"], {"width": 65, "depth": 80, "height": 140})

    def test_net_space_is_used_as_entered(self):
        need = cases.clean_need({"category": "washing_machine", "subtype": "front_load",
                                 "space": {"width": 65, "depth": 80, "basis": "net"}})
        self.assertEqual(need["maxDimensionsCm"], {"width": 65, "depth": 80})

    def test_space_with_nothing_left_after_allowances_is_rejected(self):
        with self.assertRaises(BadRequest):
            cases.clean_need({"category": "washing_machine", "subtype": "front_load",
                              "space": {"width": 5, "depth": 80, "basis": "gross"}})

    def test_unmeasured_space_is_pending_not_a_pass(self):
        case = case_for({"category": "storage", "subtype": "wardrobe", "space": {"measured": False}})
        note = checks(item("storage", "Wardrobe"), case, "size")[0]
        self.assertEqual(note["verdict"], rules.ELIGIBLE)
        self.assertIn("not been measured", note["reason"])

    def test_too_tall_is_not_eligible(self):
        case = case_for({"category": "storage", "subtype": "wardrobe",
                         "space": {"width": 100, "depth": 70, "height": 80, "basis": "net"}})
        self.assertEqual(checks(item("storage", "Wardrobe"), case, "size")[0]["verdict"], rules.INELIGIBLE)

    def test_fits_closed_but_no_room_to_open_is_flagged(self):
        case = case_for({"category": "storage", "subtype": "chest_of_drawers",
                         "space": {"width": 100, "depth": 70, "height": 120, "basis": "net", "roomToOpen": "no"}})
        found = checks(item("storage", "Chest of Drawers"), case, "operating_space")
        self.assertEqual(found[0]["verdict"], rules.ELIGIBLE)
        self.assertIn("room to open", found[0]["reason"])


class FridgeTests(unittest.TestCase):
    def test_unknown_food_use_needs_review_not_approval(self):
        case = case_for({"category": "fridge", "subtype": "two_door", "foodUse": "halal_only"})
        self.assertEqual(checks(item("fridge", "Two-Door", {"halal": "Not sure"}), case, "halal")[0]["verdict"],
                         rules.NEEDS_REVIEW)
        self.assertEqual(checks(item("fridge", "Two-Door", {"halal": "Non-halal"}), case, "halal")[0]["verdict"],
                         rules.INELIGIBLE)
        self.assertIn("self-reported", checks(item("fridge", "Two-Door", {"halal": "Halal"}), case, "halal")[0]["reason"])

    def test_no_food_use_requirement_skips_halal(self):
        case = case_for({"category": "fridge", "subtype": "single_door", "foodUse": "no_preference"})
        self.assertEqual(checks(item("fridge", "Single Door"), case, "halal"), [])

    def test_two_door_style_only_for_two_door(self):
        self.assertNotIn("twoDoorStyle", cases.clean_need({"category": "fridge", "subtype": "single_door"}))
        self.assertEqual(cases.clean_need({"category": "fridge", "subtype": "two_door", "twoDoorStyle": "side_by_side"})
                         ["twoDoorStyle"], "side_by_side")


class SeatsAndQuantityTests(unittest.TestCase):
    def test_sofa_with_fewer_seats_is_not_eligible(self):
        case = case_for({"category": "sofa", "subtype": "settee", "seatsMin": 3})
        self.assertEqual(checks(item("sofa", "Settee", {"seats": "2-seater"}), case, "seats")[0]["verdict"],
                         rules.INELIGIBLE)
        self.assertEqual(checks(item("sofa", "Settee", {"seats": "3-seater"}), case, "seats"), [])

    def test_dining_table_seats_and_chairs(self):
        need = cases.clean_need({"category": "table", "subtype": "dining_set", "seatsMin": 6, "chairsNeeded": 4})
        self.assertEqual(need["components"], {"chairs": 4})
        case = {"needs": [need], "household": {}, "delivery": {}}
        table = item("table", "Dining Set", {"persons": "4 persons", "comesWithChairs": "Yes", "chairsCount": "4"})
        self.assertEqual(checks(table, case, "seats")[0]["verdict"], rules.INELIGIBLE)

    def test_fewer_chairs_than_needed_is_partial(self):
        case = case_for({"category": "chair", "subtype": "dining_chair", "quantity": 4})
        found = checks(item("chair", "Dining Chair", {"numberOfChairs": "2"}), case, "quantity")
        self.assertEqual(found[0]["verdict"], rules.ELIGIBLE)
        self.assertIn("2 offered", found[0]["reason"])
        strict = case_for({"category": "chair", "subtype": "dining_chair", "quantity": 4, "partialAcceptable": "no"})
        self.assertEqual(checks(item("chair", "Dining Chair", {"numberOfChairs": "2"}), strict, "quantity")[0]["verdict"],
                         rules.INELIGIBLE)


class BedTests(unittest.TestCase):
    def test_size_mismatch_is_not_eligible(self):
        case = case_for({"category": "bed", "subtype": "bed_frame_and_mattress", "bedSize": "single"})
        self.assertEqual(checks(item("bed", "Bed frame and mattress", {"mattressSize": "Queen"}), case, "bed_size")
                         [0]["verdict"], rules.INELIGIBLE)
        self.assertEqual(checks(item("bed", "Bed frame and mattress", {"mattressSize": "Single"}), case, "bed_size"), [])

    def test_frame_must_take_the_households_mattress(self):
        case = case_for({"category": "bed", "subtype": "bed_frame_only", "existingSizeCm": {"width": 107, "length": 190}})
        self.assertEqual(checks(item("bed", "Bed frame only", {"mattressSize": "Single"}), case, "bed_size")
                         [0]["verdict"], rules.INELIGIBLE)
        self.assertEqual(checks(item("bed", "Bed frame only", {"mattressSize": "Super Single"}), case, "bed_size"), [])

    def test_bed_type_sets_the_parts(self):
        self.assertEqual(cases.clean_need({"category": "bed", "subtype": "mattress_only"})["components"],
                         {"mattress": 1})

    def test_two_sleepers_need_a_double(self):
        case = case_for({"category": "bed", "subtype": "bed_frame_and_mattress", "sleepers": 2})
        self.assertEqual(checks(item("bed", "Bed frame and mattress", {"mattressSize": "Super Single"}), case,
                                "bed_size")[0]["verdict"], rules.INELIGIBLE)

    def test_multi_tagged_sofa_bed_is_read_as_a_bed(self):
        sofa_bed = item("sofa", "Sofa bed", {"mattressSize": "Queen"}, categories=["sofa", "bed"],
                        subcategories={"sofa": "Sofa bed", "bed": "Bed frame and mattress"})
        case = case_for({"category": "bed", "subtype": "bed_frame_and_mattress", "bedSize": "single"})
        self.assertEqual(checks(sofa_bed, case, "bed_size")[0]["verdict"], rules.INELIGIBLE)


class StorageTests(unittest.TestCase):
    def test_opening_defaults_by_type(self):
        self.assertEqual(cases.clean_need({"category": "storage", "subtype": "chest_of_drawers"})["opening"], "drawers")

    def test_opening_mismatch_and_unknown(self):
        case = case_for({"category": "storage", "subtype": "cabinet", "alternatives": ["bookshelf"], "opening": "hinged"})
        self.assertEqual(checks(item("storage", "Bookshelf"), case, "opening")[0]["verdict"], rules.INELIGIBLE)
        self.assertEqual(checks(item("storage", "Cabinet"), case, "opening")[0]["verdict"], rules.ELIGIBLE)


class TypeTests(unittest.TestCase):
    def test_other_type_only_when_the_household_accepts_it(self):
        strict = case_for({"category": "chair", "subtype": "office_chair", "alternatives": []})
        self.assertEqual(checks(item("chair", "Stool"), strict, "subtype")[0]["verdict"], rules.INELIGIBLE)
        open_ = case_for({"category": "chair", "subtype": "office_chair", "alternatives": ["stool"]})
        self.assertEqual(checks(item("chair", "Stool"), open_, "subtype"), [])

    def test_older_case_without_alternatives_keeps_the_note(self):
        old = {"needs": [{"category": "storage", "subtype": "wardrobe"}], "household": {}, "delivery": {}}
        self.assertEqual(checks(item("storage", "Cabinet"), old, "subtype")[0]["verdict"], rules.ELIGIBLE)

    def test_alternatives_must_be_the_same_furniture(self):
        with self.assertRaises(BadRequest):
            cases.clean_need({"category": "chair", "subtype": "stool", "alternatives": ["wardrobe"]})


class HouseholdTests(unittest.TestCase):
    def test_pet_free_required_and_unknown_needs_review(self):
        need = {"category": "sofa", "subtype": "settee"}
        case = case_for(need, household={"petFree": "required"})
        self.assertEqual(checks(item("sofa", "Settee"), case, "pet_free")[0]["verdict"], rules.NEEDS_REVIEW)
        with_pets = item("sofa", "Settee", safety={"petHousehold": "yes"})
        self.assertEqual(checks(with_pets, case, "pet_free")[0]["verdict"], rules.INELIGIBLE)

    def test_reason_is_capped(self):
        with self.assertRaises(BadRequest):
            cases.clean_household({"summary": "x" * 201})


class DeliveryTests(unittest.TestCase):
    def test_access_maps_to_lift_and_floor(self):
        self.assertEqual(cases.clean_delivery({"access": "level_1"})["floor"], 1)
        self.assertIs(cases.clean_delivery({"access": "lift"})["hasLift"], True)
        self.assertEqual(cases.clean_delivery({"access": "not_sure"})["hasLift"], "not_sure")

    def test_none_is_exclusive(self):
        with self.assertRaises(BadRequest):
            cases.clean_delivery({"difficulties": ["none", "stairs"]})
        self.assertTrue(cases.clean_delivery({"difficulties": ["narrow_entrance"]})["narrowEntrance"])

    def test_postal_code_is_six_digits(self):
        with self.assertRaises(BadRequest):
            cases.clean_address({"block": "1", "street": "Road", "postalCode": "12345"})

    def test_new_case_needs_an_address_and_a_date_not_past(self):
        good = {"delivery": cases.clean_delivery({
            "address": {"block": "123", "street": "Bedok North Ave 1", "postalCode": "460123"},
            "deliverBy": (TODAY + timedelta(days=3)).isoformat()})}
        with patch.object(cases, "today_sgt", return_value=TODAY):
            cases.require_delivery(good)
            self.assertEqual(good["location"]["postalCode"], "460123")
            past = {"delivery": {**good["delivery"], "deliverBy": (TODAY - timedelta(days=1)).isoformat()}}
            with self.assertRaises(BadRequest):
                cases.require_delivery(past)
            with self.assertRaises(BadRequest):
                cases.require_delivery({"delivery": {"deliverBy": TODAY.isoformat()}})

    def test_measured_doorway_is_trusted(self):
        delivery = cases.clean_delivery({"door": {"type": "others", "clearWidthCm": 70}})
        profile = rules.door_profile({"delivery": delivery})
        self.assertEqual((profile["width"], profile["source"]), (70, rules.MEASURED))

    def test_stairs_are_noted(self):
        case = case_for({"category": "sofa", "subtype": "settee"})
        case["delivery"] = cases.clean_delivery({"access": "lift", "difficulties": ["stairs"]})
        self.assertIn("Stairs", checks(item("sofa", "Settee"), case, "stairs_access")[0]["reason"])


if __name__ == "__main__":
    unittest.main()
