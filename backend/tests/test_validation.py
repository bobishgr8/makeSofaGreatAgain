import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.validation import clean_postal_code, parse_delivery_date, validate_donor_profile, validate_furniture  # noqa: E402
from datetime import date


def valid_furniture(**overrides):
    item = {
        "title": "Three-seater sofa",
        "condition": "good",
        "conditionNotes": "Light wear on the armrests.",
        "quantity": 2,
        "subcategory": "three-seater",
        "dimensionsCm": {"width": 180, "depth": 90, "height": 80},
        "photos": [{"url": "https://example.com/a.jpg", "isPrimary": True}],
        "collection": {
            "floor": 4,
            "fitsInLift": "yes",
            "disassembly": "no",
            "deliveryArea": "local",
            "deadlineType": "flexible",
        },
    }
    item.update(overrides)
    return item


class FurnitureValidationTests(unittest.TestCase):
    def test_accepts_a_well_formed_listing(self):
        self.assertEqual(validate_furniture(valid_furniture()), [])

    def test_rejects_negative_quantity(self):
        errors = validate_furniture(valid_furniture(quantity=-9999))
        self.assertTrue(any("Quantity" in error for error in errors))

    def test_rejects_zero_quantity(self):
        errors = validate_furniture(valid_furniture(quantity=0))
        self.assertTrue(any("Quantity" in error for error in errors))

    def test_rejects_quantity_above_the_cap(self):
        errors = validate_furniture(valid_furniture(quantity=9999))
        self.assertTrue(any("Quantity" in error for error in errors))

    def test_rejects_fractional_quantity(self):
        errors = validate_furniture(valid_furniture(quantity=2.5))
        self.assertTrue(any("Quantity" in error for error in errors))

    def test_rejects_non_numeric_quantity(self):
        errors = validate_furniture(valid_furniture(quantity="a lot"))
        self.assertTrue(any("Quantity" in error for error in errors))

    def test_rejects_negative_dimensions(self):
        errors = validate_furniture(
            valid_furniture(dimensionsCm={"width": -50, "depth": 90, "height": 80})
        )
        self.assertTrue(any("width" in error for error in errors))

    def test_rejects_absurdly_large_dimensions(self):
        errors = validate_furniture(
            valid_furniture(dimensionsCm={"width": 100000, "depth": 90, "height": 80})
        )
        self.assertTrue(any("width" in error for error in errors))

    def test_rejects_negative_floor(self):
        errors = validate_furniture(
            valid_furniture(collection={**valid_furniture()["collection"], "floor": -3})
        )
        self.assertTrue(any("Floor" in error for error in errors))

    def test_rejects_unreasonably_high_floor(self):
        errors = validate_furniture(
            valid_furniture(collection={**valid_furniture()["collection"], "floor": 9999})
        )
        self.assertTrue(any("Floor" in error for error in errors))

    def test_rejects_too_many_photos(self):
        photos = [{"url": f"https://example.com/{i}.jpg"} for i in range(9)]
        errors = validate_furniture(valid_furniture(photos=photos))
        self.assertTrue(any("photos" in error for error in errors))

    def test_rejects_blank_title(self):
        errors = validate_furniture(valid_furniture(title=""))
        self.assertTrue(any("Title" in error for error in errors))

    def test_rejects_title_over_the_length_cap(self):
        errors = validate_furniture(valid_furniture(title="x" * 200))
        self.assertTrue(any("Title" in error for error in errors))

    def test_rejects_condition_notes_that_are_too_short(self):
        errors = validate_furniture(valid_furniture(conditionNotes="ok"))
        self.assertTrue(any("Condition notes" in error for error in errors))

    def test_rejects_unknown_condition(self):
        errors = validate_furniture(valid_furniture(condition="pristine"))
        self.assertTrue(any("Condition" in error for error in errors))

    def test_rejects_unknown_delivery_area(self):
        errors = validate_furniture(
            valid_furniture(
                collection={**valid_furniture()["collection"], "deliveryArea": "teleport"}
            )
        )
        self.assertTrue(any("Delivery area" in error for error in errors))

    def test_ignores_fields_that_are_absent_for_partial_updates(self):
        # A donor PATCHing just the title shouldn't be forced to resend
        # dimensions/collection/etc.
        self.assertEqual(validate_furniture({"title": "Updated title"}), [])


class DonorProfileValidationTests(unittest.TestCase):
    def test_accepts_a_well_formed_profile(self):
        errors = validate_donor_profile({"displayName": "Wang Potao", "phone": "+65 9123 4567"})
        self.assertEqual(errors, [])

    def test_accepts_missing_optional_fields(self):
        self.assertEqual(validate_donor_profile({}), [])

    def test_rejects_a_malformed_phone_number(self):
        errors = validate_donor_profile({"phone": "not-a-number"})
        self.assertTrue(any("phone number" in error for error in errors))

    def test_rejects_a_too_short_phone_number(self):
        errors = validate_donor_profile({"phone": "123"})
        self.assertTrue(any("phone number" in error for error in errors))

    def test_rejects_a_display_name_over_the_length_cap(self):
        errors = validate_donor_profile({"displayName": "x" * 200})
        self.assertTrue(any("Contact name" in error for error in errors))



class DonorProfileExtraTests(unittest.TestCase):
    def test_address_and_consent(self):
        self.assertEqual(
            validate_donor_profile({"address": "1 Road", "consent": {"contactAllowed": True}}), []
        )
        self.assertTrue(validate_donor_profile({"address": "x" * 201}))
        self.assertTrue(validate_donor_profile({"address": 5}))
        self.assertTrue(validate_donor_profile({"consent": "yes"}))
        self.assertTrue(validate_donor_profile({"consent": {"contactAllowed": "yes"}}))


class DonationFormRuleTests(unittest.TestCase):
    def test_the_annex_a_scale_is_accepted_and_old_values_are_not_sent(self):
        """PRD EPIC 1 Annex A 5a: new listings and edits use today's five levels.
        An older listing keeps its stored value; the edit page never sends it back."""
        for condition in ("like_new", "good", "visible_wear", "minor_defect", "requires_repair"):
            self.assertEqual(validate_furniture(valid_furniture(condition=condition)), [])
        for old in ("brand_new", "lightly_used", "well_used", "heavily_used", "excellent", "usable"):
            self.assertTrue(validate_furniture(valid_furniture(condition=old)), old)

    def new_listing(self, **overrides):
        item = valid_furniture(
            category="chair", description="Solid teak dining chair.", usage={"years": 2, "months": 3},
            details={"conditionIssues": ["none"]},
            photos=[{"url": f"https://example.com/{i}.jpg", "slot": f"s{i}"} for i in range(5)],
        )
        item.update(overrides)
        return item

    def test_a_new_listing_answers_annex_a(self):
        self.assertEqual(validate_furniture(self.new_listing(), creating=True), [])
        errors = validate_furniture(self.new_listing(description="", usage=None, details={}), creating=True)
        for expected in ("Item description is required", "Tell us how long the item has been used",
                         "Tick any condition issues, or None of the above"):
            self.assertIn(expected, errors)
        # Annex A 6: at least 5 photos, at most 8.
        self.assertIn("Add at least 5 photos", validate_furniture(self.new_listing(photos=[{}] * 4), creating=True))
        self.assertTrue(validate_furniture(self.new_listing(photos=[{}] * 9), creating=True))
        # The old separate repair question is no longer asked, but a bad answer is refused.
        self.assertTrue(validate_furniture(valid_furniture(details={"needsRepair": "maybe"})))
        self.assertTrue(validate_furniture(self.new_listing(usage={"years": 1, "months": 12}), creating=True))

    def test_brand_is_required_for_appliances_and_short(self):
        fridge = self.new_listing(category="fridge", brand="")
        self.assertIn("Brand is required for this item", validate_furniture(fridge, creating=True))
        self.assertEqual(validate_furniture(self.new_listing(category="fridge", brand="Panasonic"), creating=True), [])
        self.assertEqual(validate_furniture(self.new_listing(brand=""), creating=True), [])  # optional for a chair
        self.assertTrue(validate_furniture(valid_furniture(brand="x" * 31)))
        self.assertTrue(validate_furniture(valid_furniture(modelNumber="x" * 31)))

    def test_condition_ticks(self):
        def errors(issues, notes="Scratch on the left leg."):
            return validate_furniture(
                self.new_listing(details={"conditionIssues": issues}, conditionNotes=notes), creating=True)
        self.assertEqual(errors(["scratches", "rust"]), [])
        self.assertTrue(errors(["scratches"], notes=""))  # Annex A 5c: remarks when any tick
        self.assertEqual(errors(["none"], notes=""), [])
        self.assertTrue(errors(["none", "rust"]))  # None of the above stands alone
        self.assertTrue(errors(["sticky"]))
        self.assertTrue(errors(["pests"]))  # treatment not said
        self.assertEqual(validate_furniture(
            self.new_listing(details={"conditionIssues": ["pests"], "pestTreatment": "not_sure"},
                             conditionNotes="Bedbugs in 2024, treated."), creating=True), [])

    def test_categories(self):
        self.assertEqual(validate_furniture(valid_furniture(category="sofa", categories=["sofa", "bed"])), [])
        self.assertTrue(validate_furniture(valid_furniture(category="sofa", categories=["bed", "sofa"])))
        self.assertTrue(validate_furniture(valid_furniture(categories=["other"])))
        self.assertTrue(validate_furniture(valid_furniture(categories=[])))
        self.assertEqual(validate_furniture(valid_furniture(categories=["standing_fan"])), [])

    def test_details_are_small_and_flat(self):
        self.assertEqual(validate_furniture(valid_furniture(details={"halal": "Halal", "seats": 3})), [])
        self.assertTrue(validate_furniture(valid_furniture(details=["halal"])))
        self.assertTrue(validate_furniture(valid_furniture(details={"x": {"y": 1}})))
        self.assertTrue(validate_furniture(valid_furniture(details={"x": "y" * 501})))
        self.assertTrue(validate_furniture(valid_furniture(details={str(i): "a" for i in range(31)})))

    def test_blank_optional_fields_are_not_errors(self):
        blank = valid_furniture(
            conditionNotes="", dimensionsCm={"width": 0, "depth": 0, "height": 0},
            collection={"floor": "", "deliveryArea": ""},
        )
        self.assertEqual(validate_furniture(blank), [])

    def test_collect_by_date_minimum(self):
        today = date(2026, 11, 21)
        self.assertEqual(parse_delivery_date("2026-11-24", today, 3), "2026-11-24")
        with self.assertRaises(ValueError):
            parse_delivery_date("2026-11-23", today, 3)
        self.assertEqual(parse_delivery_date("2026-11-21", today), "2026-11-21")

    def test_postal_code(self):
        self.assertEqual(clean_postal_code(" 529 889 "), "529889")
        for bad in ("52988", "5298890", "abcdef", None):
            with self.assertRaises(ValueError):
                clean_postal_code(bad)


if __name__ == "__main__":
    unittest.main()


class CategorySynonymTests(unittest.TestCase):
    def test_synonyms_map_to_a_category(self):
        from app.categories import category_for

        self.assertEqual(category_for("Couch"), "sofa")
        self.assertEqual(category_for("wardrobes"), "storage")
        self.assertEqual(category_for("Washing Machine"), "washing_machine")
        self.assertEqual(category_for("sofa"), "sofa")
        self.assertIsNone(category_for("lamp"))
        self.assertIsNone(category_for(None))
