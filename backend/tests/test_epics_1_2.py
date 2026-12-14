"""PRD EPIC 1 (donor form, Annex A) and EPIC 2 (donor status tracking):
drafts, deadline expiry, relist and the item header. The matching-rule tests
for the new form are in test_annex_a_rules.py (git-ignored)."""

import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import lifecycle
from app.headers import item_header
from app.lifecycle import LifecycleError

NOW = datetime(2026, 12, 6, 2, 0, tzinfo=timezone.utc)
TODAY = date(2026, 12, 6)
OWNER = {"uid": "donor-1", "role": "donor"}
OTHER_DONOR = {"uid": "donor-2", "role": "donor"}
SYSTEM = lifecycle.SYSTEM_USER


def item(status, **fields):
    return {
        "id": "item-1",
        "donorId": OWNER["uid"],
        "status": status,
        "category": "sofa",
        "expectedDeliveryDate": "2026-12-20",
        **fields,
    }


def act(listing, action, user=OWNER, **body):
    return lifecycle.decide(
        listing, action, user, {"expected_status": listing["status"], **body}, NOW, {}
    )


class DraftTests(unittest.TestCase):
    def test_a_draft_is_never_public_and_only_its_donor_sees_it(self):
        draft = item("draft")
        # The public list and matching read "available" only (furniture.py).
        self.assertEqual(lifecycle.donor_stage(draft), "drafts")
        self.assertIn("submit", lifecycle.allowed_actions(draft, OWNER))
        self.assertEqual(lifecycle.allowed_actions(draft, OTHER_DONOR), [])

    def test_an_incomplete_draft_cannot_be_submitted(self):
        with self.assertRaises(LifecycleError) as raised:
            act(item("draft"), "submit")
        self.assertEqual(raised.exception.status_code, 400)

    def test_a_draft_edit_skips_review(self):
        updates, history = lifecycle.plan_edit(item("draft"), OWNER, {"brand": "IKEA"}, NOW)
        self.assertEqual(updates.get("brand"), "IKEA")
        self.assertNotIn("status", updates)


class DeadlineTests(unittest.TestCase):
    def test_deadline_passed_means_before_today(self):
        self.assertTrue(lifecycle.deadline_passed({"expectedDeliveryDate": "2026-12-05"}, TODAY))
        self.assertFalse(lifecycle.deadline_passed({"expectedDeliveryDate": "2026-12-06"}, TODAY))
        self.assertFalse(lifecycle.deadline_passed({}, TODAY))
        self.assertFalse(lifecycle.deadline_passed({"expectedDeliveryDate": "soon"}, TODAY))

    def test_every_open_status_expires_after_the_date(self):
        for status in lifecycle.EXPIRABLE_STATUSES:
            with self.subTest(status=status):
                listing = item(status, expectedDeliveryDate="2026-12-01")
                decision = act(listing, "expire", SYSTEM, reason=lifecycle.DEADLINE_REASON)
                self.assertEqual(decision.to, "withdrawn")
                self.assertEqual(decision.item_updates["cancelReason"], lifecycle.DEADLINE_REASON)

    def test_an_item_before_its_date_does_not_expire(self):
        with self.assertRaises(LifecycleError):
            act(item("available"), "expire", SYSTEM, reason=lifecycle.DEADLINE_REASON)

    def test_a_delivered_item_never_expires(self):
        self.assertNotIn("delivered", lifecycle.EXPIRABLE_STATUSES)

    def test_donor_cannot_expire(self):
        with self.assertRaises(LifecycleError):
            act(item("available", expectedDeliveryDate="2026-12-01"), "expire")


class RelistTests(unittest.TestCase):
    def expired(self, **fields):
        return item(
            "withdrawn", cancelledBy=SYSTEM["uid"], cancelReason=lifecycle.DEADLINE_REASON,
            expectedDeliveryDate="2026-12-01", **fields,
        )

    def test_an_expired_item_shows_why_and_offers_relist(self):
        listing = self.expired()
        self.assertEqual(lifecycle.cancel_kind(listing), "deadline_passed")
        self.assertIn("relist", lifecycle.allowed_actions(listing, OWNER))

    def test_relist_needs_a_date_at_least_three_days_away(self):
        for too_soon in (None, "2026-12-07", "2026-12-08"):
            with self.subTest(date=too_soon), self.assertRaises(LifecycleError) as raised:
                act(self.expired(), "relist", expectedDeliveryDate=too_soon)
            self.assertEqual(raised.exception.status_code, 400)
        decision = act(self.expired(), "relist", expectedDeliveryDate="2026-12-20")
        self.assertEqual(decision.to, "pending_review")
        self.assertEqual(decision.item_updates.get("expectedDeliveryDate"), "2026-12-20")

    def test_a_listing_taken_down_by_an_admin_cannot_be_relisted(self):
        listing = item("withdrawn", cancelledBy="admin-1")
        self.assertEqual(lifecycle.cancel_kind(listing), "removed")
        self.assertNotIn("relist", lifecycle.allowed_actions(listing, OWNER))
        with self.assertRaises(LifecycleError):
            act(listing, "relist", expectedDeliveryDate="2026-12-20")


class HeaderTests(unittest.TestCase):
    def test_annex_b_item_headers(self):
        cases = [
            ({"category": "washing_machine", "brand": "Panasonic", "subcategory": "Front Load",
              "details": {"capacityKg": 8}}, "Panasonic, Front Load, 8 kg"),
            ({"category": "fridge", "brand": "LG", "subcategory": "Double door",
              "details": {"capacityLitres": "Not sure"}}, "LG, Double door"),
            ({"category": "sofa", "subcategory": "L-shaped",
              "details": {"material": ["Fabric", "Others"], "materialOther": "Rattan", "seats": "3-seater"}},
             "L-shaped, Fabric / Rattan, 3-seater"),
            ({"category": "chair", "subcategory": "Dining chair",
              "details": {"material": ["Wood"], "numberOfChairs": "1"}}, "Dining chair, Wood, 1 unit"),
            ({"category": "table", "subcategory": "Dining Set",
              "details": {"material": ["Wood"], "persons": "4"}}, "Dining Set, Wood, for 4"),
            ({"category": "standing_fan", "brand": "KDK"}, "KDK, Standing fan"),
            ({"category": "bed"}, "Pre-loved bed"),
        ]
        for listing, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(item_header(listing), expected)

    def test_header_is_capped(self):
        listing = {"category": "storage", "subcategory": "W" * 200}
        self.assertEqual(len(item_header(listing)), 120)


if __name__ == "__main__":
    unittest.main()
