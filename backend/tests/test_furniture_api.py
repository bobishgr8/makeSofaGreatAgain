"""Route-level tests for the State 1 furniture lifecycle, against the Firestore emulator.

Run with the emulator up (needs Java):
    firebase emulators:start --only firestore
    FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 python -m unittest backend/tests/test_furniture_api.py -v

Skipped when FIRESTORE_EMULATOR_HOST is not set. Auth uses AUTH_DISABLED with the
X-Demo-User / X-Demo-Role headers.
"""

import json
import os
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

EMULATOR = os.getenv("FIRESTORE_EMULATOR_HOST")
PROJECT = "demo-refurbish"


@unittest.skipUnless(EMULATOR, "FIRESTORE_EMULATOR_HOST not set")
class FurnitureApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import firebase_admin
        from firebase_admin import credentials
        from google.auth.credentials import AnonymousCredentials

        class EmulatorCredential(credentials.Base):
            def get_credential(self):
                return AnonymousCredentials()

        if not firebase_admin._apps:
            firebase_admin.initialize_app(EmulatorCredential(), {"projectId": PROJECT})

        from app import create_app
        from app.firebase import get_db

        cls.app = create_app({"AUTH_DISABLED": True, "TESTING": True, "FIREBASE_PROJECT_ID": PROJECT})
        cls.client = cls.app.test_client()
        with cls.app.app_context():
            cls.db = get_db()

    def setUp(self):
        import requests

        requests.delete(
            f"http://{EMULATOR}/emulator/v1/projects/{PROJECT}/databases/(default)/documents",
            timeout=10,
        )

    # ---------- helpers ----------

    def as_user(self, uid, role):
        return {"X-Demo-User": uid, "X-Demo-Role": role}

    def owner(self):
        return self.as_user("donor-1", "donor")

    def create(self, **overrides):
        from app.validation import today_sgt

        body = {
            "category": "storage",
            "subcategory": "Cabinet",
            "description": "Two-door wooden cabinet",
            "condition": "good",
            "conditionNotes": "Works well",
            "details": {"conditionIssues": ["none"]},
            "usage": {"years": 2, "months": 0},
            "photos": [{"url": f"https://example.com/{n}.jpg", "isPrimary": n == 0} for n in range(5)],
            "dimensionsCm": {"height": 85, "width": 60, "depth": 55},
            "location": {"city": "ReFurbish", "district": "Tampines"},
            "collection": {"floor": 3, "hasLift": True},
            "pickupAddress": "88 Tampines Road",
            "postalCode": "529889",
            "deliveryCostAcknowledged": True,
            "expectedDeliveryDate": (today_sgt() + timedelta(days=10)).isoformat(),
            **overrides,
        }
        response = self.client.post("/api/furniture", json=body, headers=self.owner())
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def act(self, item_id, action, headers, expected_status, reason=None, **body):
        if action == "approve":
            # Listings carry photos now (Annex A: 5 to 8), so approval needs the
            # admin's "does the photo show the item?" answer.
            body.setdefault("photoMatchesCategory", True)
        return self.client.post(
            f"/api/furniture/{item_id}/actions/{action}",
            json={"expected_status": expected_status, "reason": reason, **body},
            headers=headers,
        )

    def history(self, item_id):
        return list(
            self.db.collection("furniture").document(item_id).collection("statusHistory").stream()
        )

    # ---------- create ----------

    def test_create_forces_pending_review(self):
        item = self.create(status="available")
        self.assertEqual(item["status"], "pending_review")
        self.assertEqual(item["donorStage"], "submitted")
        self.assertEqual(item["private"], {"pickupAddress": "88 Tampines Road", "postalCode": "529889"})
        self.assertEqual(item["allowedActions"], ["cancel_request", "edit"])
        self.assertEqual(len(self.history(item["id"])), 1)
        stored = self.db.collection("furniture").document(item["id"]).get().to_dict()
        self.assertNotIn("pickupAddress", stored)

    def test_create_rejects_past_delivery_date(self):
        response = self.client.post(
            "/api/furniture",
            json={
                "category": "chair", "condition": "good",
                "location": {"district": "Bedok"}, "collection": {"floor": 1},
                "pickupAddress": "1 Bedok Road", "expectedDeliveryDate": "2020-01-01",
            },
            headers=self.owner(),
        )
        self.assertEqual(response.status_code, 400)

    # ---------- reading ----------

    def test_detail_is_tiered(self):
        item = self.create()
        item_id = item["id"]

        self.assertEqual(self.client.get(f"/api/furniture/{item_id}").status_code, 404)
        other = self.client.get(f"/api/furniture/{item_id}", headers=self.as_user("donor-2", "donor"))
        self.assertEqual(other.status_code, 404)
        mine = self.client.get(f"/api/furniture/{item_id}", headers=self.owner())
        self.assertEqual(mine.get_json()["private"]["pickupAddress"], "88 Tampines Road")

        self.act(item_id, "approve", self.as_user("admin-1", "admin"), "pending_review")
        public = self.client.get(f"/api/furniture/{item_id}")
        self.assertEqual(public.status_code, 200)
        self.assertNotIn("88 Tampines Road", public.get_data(as_text=True))
        self.assertNotIn("expectedDeliveryDate", public.get_json())

    def test_public_list_has_no_addresses(self):
        item = self.create()
        self.act(item["id"], "approve", self.as_user("admin-1", "admin"), "pending_review")
        listing = self.client.get("/api/furniture")
        self.assertEqual(len(listing.get_json()), 1)
        self.assertNotIn("88 Tampines Road", listing.get_data(as_text=True))

    def test_mine_counts_by_stage(self):
        first = self.create()
        self.create(title="Table")
        self.act(first["id"], "cancel_request", self.owner(), "pending_review", "Sold it")
        mine = self.client.get("/api/furniture/mine", headers=self.owner()).get_json()
        self.assertEqual(mine["counts"]["submitted"], 1)
        self.assertEqual(mine["counts"]["cancelled"], 1)
        self.assertEqual(len(mine["items"]), 2)
        self.assertTrue(all(i["private"]["pickupAddress"] for i in mine["items"]))

    # ---------- edit ----------

    def test_patch_cannot_change_status(self):
        item = self.create()
        response = self.client.patch(
            f"/api/furniture/{item['id']}", json={"status": "available"}, headers=self.owner()
        )
        self.assertEqual(response.status_code, 400)  # nothing editable in the body
        stored = self.db.collection("furniture").document(item["id"]).get().to_dict()
        self.assertEqual(stored["status"], "pending_review")

    def test_content_edit_on_available_goes_back_to_review(self):
        item = self.create()
        self.act(item["id"], "approve", self.as_user("admin-1", "admin"), "pending_review")
        response = self.client.patch(
            f"/api/furniture/{item['id']}",
            json={"description": "Grey two-door cabinet", "status": "available"},
            headers=self.owner(),
        )
        self.assertEqual(response.get_json()["status"], "pending_review")
        actions = sorted(h.to_dict()["action"] for h in self.history(item["id"]))
        self.assertEqual(actions, ["approve", "create", "edit_resubmit"])

    def test_address_edit_keeps_status(self):
        item = self.create()
        self.act(item["id"], "approve", self.as_user("admin-1", "admin"), "pending_review")
        response = self.client.patch(
            f"/api/furniture/{item['id']}",
            json={"pickupAddress": "1 New Road"},
            headers=self.owner(),
        )
        body = response.get_json()
        self.assertEqual(body["status"], "available")
        self.assertEqual(body["private"]["pickupAddress"], "1 New Road")

    def test_edit_locked_after_match_and_for_others(self):
        item = self.create()
        other = self.client.patch(
            f"/api/furniture/{item['id']}", json={"description": "x"}, headers=self.as_user("donor-2", "donor")
        )
        self.assertEqual(other.status_code, 404)
        self.db.collection("furniture").document(item["id"]).update({"status": "matched"})
        locked = self.client.patch(f"/api/furniture/{item['id']}", json={"description": "x"}, headers=self.owner())
        self.assertEqual(locked.status_code, 409)

    # ---------- actions ----------

    def test_cancel_needs_a_reason_and_the_owner(self):
        item = self.create()
        self.assertEqual(
            self.act(item["id"], "cancel_request", self.owner(), "pending_review").status_code, 400
        )
        self.assertEqual(
            self.act(item["id"], "cancel_request", self.as_user("donor-2", "donor"), "pending_review", "x").status_code,
            404,
        )

    def test_double_cancel_is_safe(self):
        item = self.create()
        first = self.act(item["id"], "cancel_request", self.owner(), "pending_review", "Sold it")
        second = self.act(item["id"], "cancel_request", self.owner(), "pending_review", "Sold it")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.get_json()["status"], "withdrawn")
        self.assertEqual(len(self.history(item["id"])), 2)  # create + one cancel

    def test_stale_screen_conflicts(self):
        item = self.create()
        self.act(item["id"], "cancel_request", self.owner(), "pending_review", "Sold it")
        stale = self.act(item["id"], "approve", self.as_user("admin-1", "admin"), "pending_review")
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.get_json()["currentStatus"], "withdrawn")

    def test_reject_shows_as_cancelled(self):
        item = self.create()
        rejected = self.act(item["id"], "reject", self.as_user("admin-1", "admin"), "pending_review", "Unsafe")
        self.assertEqual(rejected.get_json()["status"], "rejected")
        mine = self.client.get(f"/api/furniture/{item['id']}", headers=self.owner()).get_json()
        self.assertEqual(mine["donorStage"], "cancelled")
        self.assertEqual(mine["cancelReason"], "Unsafe")

    # ---------- delivery date ----------

    def test_items_near_or_past_their_date_stay_available(self):
        from app.validation import today_sgt

        self.app.config["INTERNAL_SCHEDULER_TOKEN"] = "secret"
        try:
            soon = self.create()
            self.act(soon["id"], "approve", self.as_user("admin-1", "admin"), "pending_review")
            # New listings need a date 3+ days out; an older one can be due today.
            self.db.collection("furniture").document(soon["id"]).update(
                {"expectedDeliveryDate": today_sgt().isoformat()}
            )
            ok = self.client.post("/api/internal/expire", headers={"X-Internal-Token": "secret"})
            self.assertEqual(json.loads(ok.data), {"lapsed": []})
        finally:
            self.app.config["INTERNAL_SCHEDULER_TOKEN"] = None
        stored = self.db.collection("furniture").document(soon["id"]).get().to_dict()
        self.assertEqual(stored["status"], "available")

    def test_internal_expire_endpoint_needs_token(self):
        self.app.config["INTERNAL_SCHEDULER_TOKEN"] = "secret"
        try:
            self.assertEqual(self.client.post("/api/internal/expire").status_code, 401)
            ok = self.client.post("/api/internal/expire", headers={"X-Internal-Token": "secret"})
            self.assertEqual(json.loads(ok.data), {"lapsed": []})
        finally:
            self.app.config["INTERNAL_SCHEDULER_TOKEN"] = None

    def test_whois_tells_the_bot_who_is_messaging(self):
        from unittest import mock

        def whois(phone, secret="bot-secret"):
            response = self.client.post(
                "/api/internal/whois", json={"phone": phone}, headers={"X-Internal-Secret": secret}
            )
            return response.status_code, json.loads(response.data)

        self.app.config["WHATSAPP_BOT_SECRET"] = None
        self.assertEqual(self.client.post("/api/internal/whois", json={}).status_code, 404)
        self.app.config["WHATSAPP_BOT_SECRET"] = "bot-secret"
        try:
            self.assertEqual(whois("6591234567", secret="wrong")[0], 401)
            self.client.patch(
                "/api/donors/me", json={"displayName": "Ann", "phone": "+65 9876 5432"},
                headers=self.owner(),
            )
            # An older profile saved before phoneDigits existed.
            self.db.collection("donorProfiles").document("donor-2").set(
                {"displayName": "Bob", "phone": "8765 4321"}
            )
            self.set_profile(self.sw())  # whatsapp 6591234567
            with mock.patch("app.internal._auth_name", return_value="Sarah"):
                self.assertEqual(whois("6598765432"), (200, {"role": "donor", "name": "Ann"}))
                self.assertEqual(whois("6587654321"), (200, {"role": "donor", "name": "Bob"}))
                self.assertEqual(whois("6591234567"), (200, {"role": "social_worker", "name": "Sarah"}))
                self.assertEqual(whois("6580000000"), (200, {"role": None, "name": None}))
        finally:
            self.app.config["WHATSAPP_BOT_SECRET"] = None

    # ---------- State 2: matching ----------

    def admin(self):
        return self.as_user("admin-1", "admin")

    def sw(self, uid="sw-1"):
        return self.as_user(uid, "social_worker")

    def set_profile(self, headers):
        response = self.client.patch(
            "/api/social-workers/me",
            json={"organisation": "Sunrise Charity", "whatsapp": "+65 9123 4567"},
            headers=headers,
        )
        self.assertEqual(response.status_code, 200, response.get_json())

    def create_case(self, headers, **overrides):
        from app.validation import today_sgt

        body = {
            "household": {"summary": "Parent with two children"},
            "location": {"city": "ReFurbish", "district": "Tampines"},
            "priority": "standard",
            "needs": [{"category": "storage"}],
            **overrides,
            # A new case needs a delivery address and a needed-by date (EPIC 5a).
            "delivery": {
                "address": {"block": "123", "street": "Tampines Street 11", "postalCode": "521123"},
                "deliverBy": (today_sgt() + timedelta(days=30)).isoformat(),
                **overrides.get("delivery", {}),
            },
        }
        response = self.client.post("/api/cases", json=body, headers=headers)
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def available(self, **overrides):
        item = self.create(**overrides)
        self.act(item["id"], "approve", self.admin(), "pending_review")
        return item

    def request_item(self, item_id, case_id, headers):
        return self.client.post(
            f"/api/furniture/{item_id}/actions/accept_match",
            json={"expected_status": "available", "caseId": case_id},
            headers=headers,
        )

    def matched(self):
        """An available item requested by sw-1 for their case."""
        self.set_profile(self.sw())
        case = self.create_case(self.sw())
        item = self.available()
        response = self.request_item(item["id"], case["id"], self.sw())
        self.assertEqual(response.status_code, 200, response.get_json())
        return item, case

    def stored_case(self, case_id):
        return self.db.collection("cases").document(case_id).get().to_dict()

    def suggestions(self, case_id, headers):
        response = self.client.get(f"/api/matches/suggestions?caseId={case_id}", headers=headers)
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def test_request_sets_item_case_and_history_together(self):
        item, case = self.matched()
        stored = self.db.collection("furniture").document(item["id"]).get().to_dict()
        self.assertEqual(stored["status"], "matched")
        self.assertEqual(stored["activeMatch"]["caseId"], case["id"])
        self.assertEqual(stored["activeMatch"]["socialWorkerId"], "sw-1")
        self.assertEqual(self.stored_case(case["id"])["fulfilment"], {"storage": item["id"]})
        requested = [h.to_dict() for h in self.history(item["id"]) if h.to_dict()["action"] == "accept_match"]
        self.assertEqual(requested[0]["caseId"], case["id"])
        self.assertEqual(self.db.collection("matches").get(), [])

        donor = self.client.get(f"/api/furniture/{item['id']}", headers=self.owner()).get_json()
        self.assertEqual(donor["donorStage"], "matched")
        self.assertEqual(donor["allowedActions"], ["connect", "cancel_donation"])
        self.assertEqual(donor["matchSummary"]["organisation"], "Sunrise Charity")
        self.assertEqual(donor["matchSummary"]["whatsapp"], "6591234567")

    def test_matched_item_is_hidden_from_everyone_else(self):
        item, _ = self.matched()
        self.assertEqual(self.client.get(f"/api/furniture/{item['id']}").status_code, 404)
        self.assertEqual(
            self.client.get(f"/api/furniture/{item['id']}", headers=self.sw("sw-2")).status_code, 404
        )
        self.assertEqual(self.client.get("/api/furniture").get_json(), [])

        mine = self.client.get("/api/matches", headers=self.sw()).get_json()
        self.assertEqual([m["id"] for m in mine], [item["id"]])
        self.assertEqual(mine[0]["private"]["pickupAddress"], "88 Tampines Road")
        self.assertNotIn("whatsapp", mine[0]["matchSummary"])
        self.assertEqual(self.client.get("/api/matches", headers=self.sw("sw-2")).get_json(), [])

    def test_public_list_ignores_the_status_filter(self):
        self.create()
        listing = self.client.get("/api/furniture?status=pending_review")
        self.assertEqual(listing.get_json(), [])

    def test_second_request_conflicts_and_double_tap_is_safe(self):
        item, case = self.matched()
        again = self.request_item(item["id"], case["id"], self.sw())
        self.assertEqual(again.status_code, 200)

        self.set_profile(self.sw("sw-2"))
        other_case = self.create_case(self.sw("sw-2"))
        taken = self.request_item(item["id"], other_case["id"], self.sw("sw-2"))
        self.assertEqual(taken.status_code, 409)  # held for someone else: a conflict
        self.assertNotIn("fulfilment", self.stored_case(other_case["id"]))
        requests = [h for h in self.history(item["id"]) if h.to_dict()["action"] == "accept_match"]
        self.assertEqual(len(requests), 1)

    def test_request_guards(self):
        item = self.available()
        case = self.create_case(self.sw())
        no_profile = self.request_item(item["id"], case["id"], self.sw())
        self.assertEqual(no_profile.status_code, 400)

        self.set_profile(self.sw())
        self.set_profile(self.sw("sw-2"))
        not_mine = self.request_item(item["id"], case["id"], self.sw("sw-2"))
        self.assertEqual(not_mine.status_code, 404)

        pending = {**self.sw(), "X-Demo-Approval": "pending"}
        self.assertEqual(self.request_item(item["id"], case["id"], pending).status_code, 403)

        wrong_need = self.create_case(self.sw(), needs=[{"category": "bed"}])
        self.assertEqual(self.request_item(item["id"], wrong_need["id"], self.sw()).status_code, 400)

        stored = self.db.collection("furniture").document(item["id"]).get().to_dict()
        self.assertEqual(stored["status"], "available")

    def test_one_match_per_need(self):
        _, case = self.matched()
        second = self.available(title="Second shelf")
        response = self.request_item(second["id"], case["id"], self.sw())
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.suggestions(case["id"], self.sw()), [])

    def test_suggestions_are_ranked_and_never_stored(self):
        self.set_profile(self.sw())
        near = self.available(title="Near")
        far = self.available(title="Far", location={"city": "ReFurbish", "district": "Jurong West"})
        too_big = self.available(title="Too big", dimensionsCm={"height": 80, "width": 150, "depth": 120})
        chair = self.available(title="Chair", category="chair")
        case = self.create_case(
            self.sw(),
            needs=[{"category": "storage", "maxDimensionsCm": {"width": 100, "depth": 100, "height": 200}}],
        )

        ranked = self.suggestions(case["id"], self.sw())
        ids = [s["furniture"]["id"] for s in ranked]
        # "Too big" does not fit the storage space and a chair is not storage:
        # neither is suggested.
        self.assertEqual(ids, [near["id"], far["id"]])
        self.assertNotIn(too_big["id"], ids)
        self.assertNotIn(chair["id"], ids)
        self.assertFalse(ranked[0]["weak"])
        self.assertEqual(ranked[0]["fit"] + ranked[0]["feasibility"], ranked[0]["earned"])
        self.assertEqual(ranked[0]["furniture"]["allowedActions"], ["accept_match"])
        self.assertIn("Same neighbourhood", ranked[0]["reasons"])
        self.assertNotIn("88 Tampines Road", json.dumps(ranked))
        self.assertEqual(self.db.collection("matches").get(), [])

        # Any signed-in social worker can see suggestions; requesting still checks
        # approval and case ownership.
        self.assertEqual(len(self.suggestions(case["id"], self.sw("sw-2"))), 2)
        pending = {**self.sw(), "X-Demo-Approval": "pending"}
        self.assertEqual(len(self.suggestions(case["id"], pending)), 2)

    def test_weak_matches_come_after_strong_ones(self):
        from app.validation import today_sgt

        self.set_profile(self.sw())
        weak = self.available(
            title="Weak",
            condition="minor_defect",
            location={"city": "ReFurbish", "district": "Jurong West"},
            collection={"floor": 9, "hasLift": False, "deliveryArea": "no"},
            expectedDeliveryDate=(today_sgt() + timedelta(days=40)).isoformat(),
        )
        strong = self.available(title="Strong", collection={"floor": 3, "hasLift": True, "deliveryArea": "network"})
        case = self.create_case(self.sw(), delivery={"hasLift": False, "transportAvailable": False})

        ranked = self.suggestions(case["id"], self.sw())
        self.assertEqual([s["furniture"]["id"] for s in ranked], [strong["id"], weak["id"]])
        self.assertEqual([s["weak"] for s in ranked], [False, True])

    def test_connect_then_find_another_match(self):
        item, case = self.matched()
        early = self.act(item["id"], "rematch", self.owner(), "matched")
        self.assertEqual(early.status_code, 403)

        connected = self.act(item["id"], "connect", self.owner(), "matched")
        self.assertTrue(connected.get_json()["matchSummary"]["connected"])
        self.assertEqual(
            connected.get_json()["allowedActions"],
            ["rematch", "cancel_donation", "arrange_delivery"],
        )
        repeat = self.act(item["id"], "connect", self.owner(), "matched")
        self.assertEqual(repeat.status_code, 200)
        connects = [h for h in self.history(item["id"]) if h.to_dict()["action"] == "connect"]
        self.assertEqual(len(connects), 1)

        back = self.act(item["id"], "rematch", self.owner(), "matched")
        self.assertEqual(back.get_json()["status"], "available")
        self.assertEqual(back.get_json()["donorStage"], "submitted")
        self.assertNotIn("matchSummary", back.get_json())
        self.assertEqual(self.stored_case(case["id"])["fulfilment"], {})
        self.assertEqual(self.suggestions(case["id"], self.sw()), [])
        again = self.request_item(item["id"], case["id"], self.sw())
        self.assertEqual(again.status_code, 400)

    def test_release_returns_the_item_even_after_its_date(self):
        item, case = self.matched()
        self.assertEqual(self.act(item["id"], "release_match", self.sw(), "matched").status_code, 400)
        self.db.collection("furniture").document(item["id"]).update(
            {"expectedDeliveryDate": "2020-01-01"}
        )
        released = self.act(item["id"], "release_match", self.sw(), "matched", "Too large")
        self.assertEqual(released.status_code, 200)
        self.assertEqual(self.stored_case(case["id"])["fulfilment"], {})

        donor = self.client.get(f"/api/furniture/{item['id']}", headers=self.owner()).get_json()
        self.assertEqual(donor["status"], "available")

    def test_cancel_match_withdraws_and_frees_the_case(self):
        item, case = self.matched()
        cancelled = self.act(item["id"], "cancel_donation", self.owner(), "matched", "Sold it")
        self.assertEqual(cancelled.get_json()["status"], "withdrawn")
        self.assertEqual(cancelled.get_json()["cancelKind"], "donor")
        self.assertEqual(self.stored_case(case["id"])["fulfilment"], {})
        self.assertEqual(self.client.get("/api/matches", headers=self.sw()).get_json(), [])
        told = [
            d.to_dict()["toUid"] for d in self.db.collection("notificationsOutbox").stream()
            if d.to_dict()["type"] == "cancel_donation"
        ]
        self.assertEqual(told, ["sw-1"])

    def test_unanswered_match_lapses_after_five_days(self):
        from datetime import datetime, timezone

        from app import lifecycle

        item, case = self.matched()
        now = datetime.now(timezone.utc)
        self.assertEqual(lifecycle.lapse_overdue(self.db, now), [])
        self.db.collection("furniture").document(item["id"]).update(
            {"activeMatch.connectBy": now - timedelta(hours=1)}
        )
        self.assertEqual(lifecycle.lapse_overdue(self.db, now), [item["id"]])

        donor = self.client.get(f"/api/furniture/{item['id']}", headers=self.owner()).get_json()
        self.assertEqual(donor["status"], "withdrawn")
        self.assertEqual(donor["cancelKind"], "no_connect")
        self.assertEqual(self.stored_case(case["id"])["fulfilment"], {})

    def test_request_form_case_is_stored_and_address_stays_private(self):
        """PRD EPIC 5a: the request form's payload, as CaseForm.tsx sends it."""
        self.set_profile(self.sw())
        case = self.create_case(
            self.sw(),
            household={"summary": "Family of five, no washer", "petFree": "not_needed", "smokeFree": "not_needed"},
            needs=[{
                "category": "washing_machine", "subtype": "front_load", "alternatives": ["top_load"], "quantity": 1,
                "laundryUsers": "5-6", "highVolume": "yes", "loadKg": {"min": 11, "max": 12},
                "powerSocket": "yes", "waterInlet": "yes", "drainage": "not_sure", "mustWork": True,
                "space": {"measured": True, "basis": "gross", "width": 65, "depth": 80, "height": 100,
                          "roomToOpen": "yes", "roomToOpenCm": 60},
            }],
            delivery={"access": "lift", "floor": 9, "difficulties": ["narrow_corridor"],
                      "address": {"block": "456", "street": "Bedok North Ave 1", "unit": "#09-12", "postalCode": "460456"},
                      "door": {"type": "single"}},
        )
        stored = self.stored_case(case["id"])
        need = stored["needs"][0]
        self.assertEqual(need["maxDimensionsCm"], {"width": 60, "depth": 65, "height": 100})
        self.assertEqual(need["alternatives"], ["top_load"])
        self.assertEqual(stored["delivery"]["address"]["unit"], "#09-12")
        self.assertIs(stored["delivery"]["hasLift"], True)
        self.assertEqual(stored["location"]["postalCode"], "460456")
        wishlist = json.dumps(self.client.get("/api/cases/wishlist").get_json())
        for private in ("Bedok North", "460456", "#09-12"):
            self.assertNotIn(private, wishlist)

    def test_request_needs_an_address_and_a_date(self):
        self.set_profile(self.sw())
        body = {"household": {"summary": "x"}, "location": {}, "priority": "standard",
                "needs": [{"category": "sofa"}], "delivery": {"deliverBy": "2099-01-01"}}
        response = self.client.post("/api/cases", json=body, headers=self.sw())
        self.assertEqual(response.status_code, 400)
        self.assertIn("address", response.get_json()["error"].lower())

    def test_case_is_locked_while_matched(self):
        _, case = self.matched()
        closed = self.client.delete(f"/api/cases/{case['id']}", headers=self.sw())
        self.assertEqual(closed.status_code, 409)
        edited = self.client.patch(
            f"/api/cases/{case['id']}", json={"needs": [{"category": "bed"}]}, headers=self.sw()
        )
        self.assertEqual(edited.status_code, 409)
        forged = self.client.patch(
            f"/api/cases/{case['id']}", json={"fulfilment": {}, "priority": "urgent"}, headers=self.sw()
        )
        self.assertEqual(forged.status_code, 200)
        self.assertTrue(self.stored_case(case["id"])["fulfilment"])
        other = self.client.delete(f"/api/cases/{case['id']}", headers=self.sw("sw-2"))
        self.assertEqual(other.status_code, 403)

    # ---------- States 3 to 5: delivery ----------

    def logistics(self, **overrides):
        from app.validation import today_sgt

        return {
            "provider": "Ninja Van",
            "pickupAddress": "90 Tampines Road",
            "deliveryAddress": "12 Bedok North Ave 4",
            "deliveryDate": (today_sgt() + timedelta(days=7)).isoformat(),
            **overrides,
        }

    def to_deliver(self):
        """A matched item whose donor has connected and started arranging delivery."""
        item, case = self.matched()
        self.act(item["id"], "connect", self.owner(), "matched")
        response = self.act(item["id"], "arrange_delivery", self.owner(), "matched")
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["donorStage"], "to_deliver")
        return item, case

    def in_delivery(self):
        item, case = self.to_deliver()
        self.act(item["id"], "propose_logistics", self.owner(), "to_deliver", **self.logistics())
        response = self.act(item["id"], "confirm_logistics", self.sw(), "to_deliver")
        self.assertEqual(response.status_code, 200, response.get_json())
        return item, case

    def stored_private(self, item_id):
        return (
            self.db.collection("furniture").document(item_id)
            .collection("private").document("contact").get().to_dict()
        )

    def test_arrange_delivery_needs_a_connection(self):
        item, _ = self.matched()
        early = self.act(item["id"], "arrange_delivery", self.owner(), "matched")
        self.assertEqual(early.status_code, 403)

    def test_delivery_from_proposal_to_complete(self):
        item, case = self.to_deliver()
        details = self.logistics()

        early = self.act(item["id"], "confirm_logistics", self.sw(), "to_deliver")
        self.assertEqual(early.status_code, 403)
        bad = self.act(
            item["id"], "propose_logistics", self.owner(), "to_deliver",
            **self.logistics(provider="Grab"),
        )
        self.assertEqual(bad.status_code, 400)

        proposed = self.act(item["id"], "propose_logistics", self.owner(), "to_deliver", **details)
        self.assertEqual(proposed.status_code, 200, proposed.get_json())
        self.assertEqual(proposed.get_json()["status"], "to_deliver")
        self.assertEqual(proposed.get_json()["allowedActions"], ["cancel_donation"])
        self.assertEqual(proposed.get_json()["private"], {
            "pickupAddress": "90 Tampines Road",
            "deliveryAddress": "12 Bedok North Ave 4",
            "postalCode": "529889",
        })
        stored = self.db.collection("furniture").document(item["id"]).get().to_dict()
        self.assertNotIn("deliveryAddress", json.dumps(stored, default=str))
        self.assertNotIn("Bedok", json.dumps(stored, default=str))

        repeat = self.act(item["id"], "propose_logistics", self.owner(), "to_deliver", **details)
        self.assertEqual(repeat.status_code, 200)
        proposals = [
            h for h in self.history(item["id"]) if h.to_dict()["action"] == "propose_logistics"
        ]
        self.assertEqual(len(proposals), 1)

        [seen] = self.client.get("/api/matches", headers=self.sw()).get_json()
        self.assertEqual(seen["matchSummary"]["logistics"]["provider"], "Ninja Van")
        self.assertEqual(seen["matchSummary"]["logistics"]["deliveryDate"], details["deliveryDate"])
        self.assertEqual(seen["private"]["deliveryAddress"], "12 Bedok North Ave 4")
        # The same social worker may also queue another of their cases.
        self.assertEqual(
            seen["allowedActions"],
            ["confirm_logistics", "rearrange_logistics", "release_match", "join_waitlist"],
        )

        confirmed = self.act(item["id"], "confirm_logistics", self.sw(), "to_deliver")
        self.assertEqual(confirmed.get_json()["status"], "in_delivery")
        self.assertEqual(
            confirmed.get_json()["allowedActions"], ["complete_delivery", "cancel_delivery", "join_waitlist"]
        )
        closed = self.client.delete(f"/api/cases/{case['id']}", headers=self.sw())
        self.assertEqual(closed.status_code, 409)

        done = self.act(item["id"], "complete_delivery", self.owner(), "in_delivery")
        self.assertEqual(done.get_json()["status"], "delivered")
        self.assertEqual(done.get_json()["donorStage"], "delivered")
        self.assertEqual(done.get_json()["allowedActions"], [])
        again = self.act(item["id"], "complete_delivery", self.owner(), "in_delivery")
        self.assertEqual(again.status_code, 200)

        self.assertEqual(self.stored_case(case["id"])["fulfilment"], {})
        self.assertEqual(self.stored_case(case["id"])["delivered"], {"storage": item["id"]})
        self.assertIsNone(self.stored_private(item["id"])["deliveryAddress"])
        self.assertEqual(self.stored_private(item["id"])["pickupAddress"], "90 Tampines Road")
        told = [
            d.to_dict()["toUid"] for d in self.db.collection("notificationsOutbox").stream()
            if d.to_dict()["type"] == "complete_delivery"
        ]
        self.assertEqual(told, ["sw-1"])

        [received] = self.client.get("/api/matches", headers=self.sw()).get_json()
        self.assertEqual(received["donorStage"], "delivered")
        mine = self.client.get("/api/furniture/mine", headers=self.owner()).get_json()
        self.assertEqual(mine["counts"]["delivered"], 1)

        # The need is filled for good, and the case is free to be closed.
        self.available()
        self.assertEqual(self.suggestions(case["id"], self.sw()), [])
        closed = self.client.delete(f"/api/cases/{case['id']}", headers=self.sw())
        self.assertEqual(closed.status_code, 204)

    def test_social_worker_can_ask_for_the_details_again(self):
        item, _ = self.to_deliver()
        self.act(item["id"], "propose_logistics", self.owner(), "to_deliver", **self.logistics())
        refused = self.act(item["id"], "rearrange_logistics", self.owner(), "to_deliver")
        self.assertEqual(refused.status_code, 403)

        back = self.act(item["id"], "rearrange_logistics", self.sw(), "to_deliver")
        self.assertEqual(back.get_json()["status"], "to_deliver")
        self.assertNotIn("logistics", back.get_json()["matchSummary"])
        self.assertEqual(back.get_json()["allowedActions"], ["release_match", "join_waitlist"])

        donor = self.client.get(f"/api/furniture/{item['id']}", headers=self.owner()).get_json()
        self.assertEqual(donor["allowedActions"], ["propose_logistics", "cancel_donation"])
        self.assertEqual(donor["private"]["deliveryAddress"], "12 Bedok North Ave 4")
        changed = self.act(
            item["id"], "propose_logistics", self.owner(), "to_deliver",
            **self.logistics(provider="own"),
        )
        self.assertEqual(changed.get_json()["matchSummary"]["logistics"]["provider"], "own")

    def test_cancel_delivery_returns_the_item_to_the_pool(self):
        item, case = self.in_delivery()
        no_reason = self.act(item["id"], "cancel_delivery", self.sw(), "in_delivery")
        self.assertEqual(no_reason.status_code, 400)
        cancelled = self.act(
            item["id"], "cancel_delivery", self.sw(), "in_delivery", "Van fell through"
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.get_json())

        donor = self.client.get(f"/api/furniture/{item['id']}", headers=self.owner()).get_json()
        self.assertEqual(donor["status"], "available")
        self.assertEqual(donor["donorStage"], "submitted")
        self.assertNotIn("matchSummary", donor)
        self.assertIsNone(self.stored_private(item["id"])["deliveryAddress"])
        self.assertEqual(self.stored_case(case["id"])["fulfilment"], {})
        self.assertEqual(self.client.get("/api/matches", headers=self.sw()).get_json(), [])
        again = self.request_item(item["id"], case["id"], self.sw())
        self.assertEqual(again.status_code, 400)

    def test_leaving_state_3_ends_the_match(self):
        item, case = self.to_deliver()
        self.act(item["id"], "propose_logistics", self.owner(), "to_deliver", **self.logistics())
        cancelled = self.act(item["id"], "cancel_donation", self.owner(), "to_deliver", "Sold it")
        self.assertEqual(cancelled.get_json()["status"], "withdrawn")
        self.assertEqual(cancelled.get_json()["cancelKind"], "donor")
        self.assertIsNone(self.stored_private(item["id"])["deliveryAddress"])
        self.assertEqual(self.stored_case(case["id"])["fulfilment"], {})

        item, case = self.to_deliver()
        released = self.act(item["id"], "release_match", self.sw(), "to_deliver", "Too large")
        self.assertEqual(released.status_code, 200, released.get_json())
        donor = self.client.get(f"/api/furniture/{item['id']}", headers=self.owner()).get_json()
        self.assertEqual(donor["status"], "available")
        self.assertEqual(self.stored_case(case["id"])["fulfilment"], {})

    def test_old_bypass_routes_are_gone(self):
        self.assertEqual(
            self.client.post("/api/matches/generate", json={"caseId": "x"}, headers=self.sw()).status_code, 404
        )
        self.assertIn(
            self.client.patch("/api/matches/x", json={"status": "accepted"}, headers=self.sw()).status_code,
            (404, 405),
        )
        self.assertEqual(self.client.get("/api/donors/me/donor-1", headers=self.sw()).status_code, 404)

    # ---------- Owners, browsing, cases, jobs ----------

    def test_admin_who_lists_an_item_runs_it_as_the_donor(self):
        from app.validation import today_sgt

        body = {
            "category": "storage", "subcategory": "Cabinet", "condition": "good",
            "description": "Office cabinet", "usage": {"years": 1, "months": 0},
            "photos": [{"url": f"https://example.com/{n}.jpg"} for n in range(5)],
            "location": {"city": "ReFurbish", "district": "Tampines"},
            "collection": {"floor": 1, "hasLift": True}, "pickupAddress": "1 Admin Road",
            "postalCode": "123456", "deliveryCostAcknowledged": True,
            "expectedDeliveryDate": (today_sgt() + timedelta(days=10)).isoformat(),
            "details": {"conditionIssues": ["none"]},
        }
        created = self.client.post("/api/furniture", json=body, headers=self.admin())
        self.assertEqual(created.status_code, 201, created.get_json())
        item_id = created.get_json()["id"]
        self.act(item_id, "approve", self.admin(), "pending_review")
        self.set_profile(self.sw())
        case = self.create_case(self.sw())
        self.assertEqual(self.request_item(item_id, case["id"], self.sw()).status_code, 200)

        response = self.act(item_id, "connect", self.admin(), "matched")
        self.assertEqual(response.status_code, 200, response.get_json())
        connected = response.get_json()
        self.assertTrue(connected["matchSummary"]["connected"])
        self.assertEqual(connected["matchSummary"]["whatsapp"], "6591234567")
        self.assertIn("arrange_delivery", connected["allowedActions"])

    def test_browse_offers_a_request_to_signed_in_social_workers_only(self):
        self.available()
        anonymous = self.client.get("/api/furniture").get_json()
        self.assertEqual(anonymous[0]["allowedActions"], [])
        browsing = self.client.get("/api/furniture", headers=self.sw()).get_json()
        self.assertEqual(browsing[0]["allowedActions"], ["accept_match"])
        self.assertNotIn("private", browsing[0])

    def test_case_status_must_be_open_or_closed(self):
        case = self.create_case(self.sw())
        bad = self.client.patch(f"/api/cases/{case['id']}", json={"status": "done"}, headers=self.sw())
        self.assertEqual(bad.status_code, 400)
        ok = self.client.patch(f"/api/cases/{case['id']}", json={"status": "closed"}, headers=self.sw())
        self.assertEqual(ok.get_json()["status"], "closed")

    def test_donation_form_rules(self):
        from app.validation import today_sgt

        def post(**overrides):
            body = {
                "category": "fridge", "subcategory": "Double door", "condition": "like_new",
                "description": "Two-door fridge", "usage": {"years": 3, "months": 0},
                "photos": [{"url": f"https://example.com/{n}.jpg"} for n in range(5)],
                "location": {"city": "ReFurbish", "district": "Tampines"},
                "collection": {"floor": 2, "hasLift": True},
                "pickupAddress": "1 Road", "postalCode": "52 9889",
                "deliveryCostAcknowledged": True,
                "expectedDeliveryDate": (today_sgt() + timedelta(days=3)).isoformat(),
                "brand": "Samsung", "modelNumber": "RT20",
                "details": {"working": "Yes", "halal": "Halal", "capacityLitres": "200", "conditionIssues": ["none"]},
                **overrides,
            }
            return self.client.post("/api/furniture", json=body, headers=self.owner())

        created = post()
        self.assertEqual(created.status_code, 201, created.get_json())
        body = created.get_json()
        self.assertEqual(body["details"]["halal"], "Halal")
        self.assertEqual(body["brand"], "Samsung")
        self.assertEqual(body["private"]["postalCode"], "529889")
        self.assertNotIn("postalCode", self.client.get("/api/furniture").get_data(as_text=True))

        too_soon = (today_sgt() + timedelta(days=2)).isoformat()
        self.assertEqual(post(expectedDeliveryDate=too_soon).status_code, 400)
        self.assertEqual(post(deliveryCostAcknowledged=False).status_code, 400)
        self.assertEqual(post(postalCode="1234").status_code, 400)
        self.assertEqual(post(details={"working": {"nested": 1}}).status_code, 400)
        self.assertEqual(post(condition="excellent").status_code, 400)  # an old value

    def test_outbox_is_sent_over_whatsapp_once(self):
        from datetime import datetime, timezone

        from app import notifications

        self.client.patch(
            "/api/donors/me", json={"phone": "+65 9876 5432", "consent": {"contactAllowed": True}},
            headers=self.owner(),
        )
        item, _ = self.matched()  # queues "submitted", "approve" and "accept_match" for the donor
        sent = []

        def flaky(phone, text, image=None):  # match messages carry the item photo
            sent.append((phone, text))
            return len(sent) != 1  # the first send fails and is retried

        now = datetime.now(timezone.utc)
        with self.app.app_context():
            first = notifications.send_pending(self.db, now, flaky)
            second = notifications.send_pending(self.db, now, flaky)
            third = notifications.send_pending(self.db, now, flaky)
        self.assertEqual(first["retrying"], 1)
        self.assertEqual(first["sent"] + second["sent"], 3)
        self.assertEqual(third, {"sent": 0, "skipped": 0, "failed": 0, "retrying": 0})
        self.assertTrue(all(phone == "6598765432" for phone, _ in sent))
        self.assertTrue(any("Sunrise Charity" in text and item["id"] in text for _, text in sent))

    def test_numbers_not_on_whatsapp_are_skipped_not_retried(self):
        from datetime import datetime, timezone

        from app import notifications
        from app.whatsapp import NOT_ON_WHATSAPP

        self.client.patch(
            "/api/donors/me", json={"phone": "+65 9876 5432", "consent": {"contactAllowed": True}},
            headers=self.owner(),
        )
        self.create()  # queues "submitted"
        with self.app.app_context():
            counts = notifications.send_pending(
                self.db, datetime.now(timezone.utc), lambda phone, text: NOT_ON_WHATSAPP
            )
        self.assertEqual((counts["sent"], counts["skipped"], counts["retrying"]), (0, 1, 0))
        entry = self.db.collection("notificationsOutbox").get()[0].to_dict()
        self.assertEqual(entry["skipped"], NOT_ON_WHATSAPP)

    def test_outbox_respects_missing_consent_and_phone(self):
        from datetime import datetime, timezone

        from app import notifications

        self.client.patch(
            "/api/donors/me", json={"phone": "+65 9876 5432", "consent": {"contactAllowed": False}},
            headers=self.owner(),
        )
        self.create()
        sent = []
        with self.app.app_context():
            counts = notifications.send_pending(
                self.db, datetime.now(timezone.utc), lambda phone, text: sent.append(phone) or True
            )
        self.assertEqual(sent, [])
        self.assertEqual(counts["skipped"], 1)
        entry = self.db.collection("notificationsOutbox").get()[0].to_dict()
        self.assertEqual(entry["skipped"], "no_consent")

    # ---------- Waitlist ----------

    def join_waitlist(self, item_id, case_id, headers, status="matched"):
        return self.act(item_id, "join_waitlist", headers, status, caseId=case_id)

    def waiting(self, uid="sw-2"):
        """A second social worker with a case for the same need."""
        self.set_profile(self.sw(uid))
        return self.create_case(self.sw(uid))

    def test_taken_items_are_suggested_for_the_waitlist(self):
        item, _ = self.matched()
        other_case = self.waiting()
        ranked = self.suggestions(other_case["id"], self.sw("sw-2"))
        self.assertEqual([s["furniture"]["id"] for s in ranked], [item["id"]])
        self.assertTrue(ranked[0]["waitlist"])
        self.assertEqual(ranked[0]["furniture"]["allowedActions"], ["join_waitlist", "request_swap"])
        self.assertNotIn("matchSummary", ranked[0]["furniture"])

        joined = self.join_waitlist(item["id"], other_case["id"], self.sw("sw-2"))
        self.assertEqual(joined.status_code, 200, joined.get_json())
        body = joined.get_json()
        self.assertEqual((body["status"], body["waitlistPosition"]), ("matched", 1))
        self.assertNotIn("private", body)
        self.assertEqual(self.join_waitlist(item["id"], other_case["id"], self.sw("sw-2")).status_code, 409)

        mine = self.client.get("/api/matches/waitlist", headers=self.sw("sw-2")).get_json()
        self.assertEqual([m["id"] for m in mine], [item["id"]])
        self.assertEqual(mine[0]["waitlistCaseIds"], [other_case["id"]])
        donor = self.client.get(f"/api/furniture/{item['id']}", headers=self.owner()).get_json()
        self.assertEqual(len(donor["waitlist"]), 1)
        # Already queued: not suggested again.
        self.assertEqual(self.suggestions(other_case["id"], self.sw("sw-2")), [])

    def test_item_back_in_the_pool_goes_to_the_first_in_the_queue(self):
        item, first_case = self.matched()
        second = self.waiting("sw-2")
        third = self.waiting("sw-3")
        self.assertEqual(self.join_waitlist(item["id"], second["id"], self.sw("sw-2")).status_code, 200)
        self.assertEqual(self.join_waitlist(item["id"], third["id"], self.sw("sw-3")).status_code, 200)

        self.act(item["id"], "connect", self.owner(), "matched")
        rematch = self.act(item["id"], "rematch", self.owner(), "matched")
        self.assertEqual(rematch.status_code, 200, rematch.get_json())
        body = rematch.get_json()
        self.assertEqual(body["status"], "matched")
        stored = self.db.collection("furniture").document(item["id"]).get().to_dict()
        self.assertEqual(stored["activeMatch"]["caseId"], second["id"])
        self.assertEqual([e["caseId"] for e in stored["waitlist"]], [third["id"]])
        self.assertEqual(self.stored_case(second["id"])["fulfilment"], {"storage": item["id"]})
        self.assertEqual(self.stored_case(first_case["id"])["fulfilment"], {})
        kinds = {(e.to_dict()["type"], e.to_dict()["toUid"]) for e in self.db.collection("notificationsOutbox").stream()}
        self.assertIn(("waitlist_promoted", "sw-2"), kinds)
        self.assertIn(("accept_match", "donor-1"), kinds)

    def test_a_withdrawn_item_closes_its_waitlist(self):
        item, _ = self.matched()
        other_case = self.waiting()
        self.join_waitlist(item["id"], other_case["id"], self.sw("sw-2"))
        cancelled = self.act(item["id"], "cancel_donation", self.owner(), "matched", "Moving sooner")
        self.assertEqual(cancelled.get_json()["status"], "withdrawn")
        stored = self.db.collection("furniture").document(item["id"]).get().to_dict()
        self.assertEqual((stored["waitlist"], stored["waitlistOpen"]), ([], False))
        kinds = [e.to_dict()["type"] for e in self.db.collection("notificationsOutbox").stream()]
        self.assertIn("waitlist_closed", kinds)

    def test_a_case_that_cannot_take_it_is_skipped(self):
        item, _ = self.matched()
        closed = self.waiting("sw-2")
        ready = self.waiting("sw-3")
        self.join_waitlist(item["id"], closed["id"], self.sw("sw-2"))
        self.join_waitlist(item["id"], ready["id"], self.sw("sw-3"))
        self.client.patch(f"/api/cases/{closed['id']}", json={"status": "closed"}, headers=self.sw("sw-2"))
        self.act(item["id"], "release_match", self.sw(), "matched", "No longer needed")
        stored = self.db.collection("furniture").document(item["id"]).get().to_dict()
        self.assertEqual(stored["activeMatch"]["caseId"], ready["id"])

    def test_waitlist_requests_expire_after_30_days(self):
        from datetime import datetime, timezone

        from app import lifecycle

        item, _ = self.matched()
        other_case = self.waiting()
        self.join_waitlist(item["id"], other_case["id"], self.sw("sw-2"))
        later = datetime.now(timezone.utc) + timedelta(days=31)
        self.assertEqual(lifecycle.expire_waitlists(self.db, later), {"expired": 1, "settled": 0})
        stored = self.db.collection("furniture").document(item["id"]).get().to_dict()
        self.assertEqual(stored["waitlist"], [])

    def test_leave_waitlist(self):
        item, _ = self.matched()
        other_case = self.waiting()
        self.join_waitlist(item["id"], other_case["id"], self.sw("sw-2"))
        left = self.act(item["id"], "leave_waitlist", self.sw("sw-2"), "matched")
        self.assertEqual(left.status_code, 200, left.get_json())
        self.assertEqual(left.get_json()["waitlistLength"], 0)
        self.assertEqual(self.client.get("/api/matches/waitlist", headers=self.sw("sw-2")).get_json(), [])

    # ---------- Thank-you notes ----------

    def delivered_item(self):
        item, _ = self.in_delivery()
        done = self.act(item["id"], "complete_delivery", self.sw(), "in_delivery")
        self.assertEqual(done.status_code, 200, done.get_json())
        return item

    def thank(self, item_id, headers, message="Thank you, the children love it!"):
        return self.client.post(
            f"/api/furniture/{item_id}/thank-you", json={"message": message}, headers=headers
        )

    def test_thank_you_note_after_delivery(self):
        item = self.delivered_item()
        self.assertEqual(self.thank(item["id"], self.sw("sw-2")).status_code, 404)
        self.assertEqual(self.thank(item["id"], self.sw(), message="  ").status_code, 400)
        sent = self.thank(item["id"], self.sw())
        self.assertEqual(sent.status_code, 201, sent.get_json())
        self.assertEqual(sent.get_json()["organisation"], "Sunrise Charity")
        again = self.thank(item["id"], self.sw())
        self.assertEqual(again.status_code, 409)
        self.assertIn("already", again.get_json()["error"])

        received = self.client.get("/api/thank-you-notes", headers=self.owner()).get_json()
        self.assertEqual([n["message"] for n in received], ["Thank you, the children love it!"])
        self.assertEqual(self.client.get("/api/thank-you-notes", headers=self.as_user("donor-2", "donor")).get_json(), [])
        donor = self.client.get(f"/api/furniture/{item['id']}", headers=self.owner()).get_json()
        self.assertIn("thankYouSentAt", donor)
        kinds = [(e.to_dict()["type"], e.to_dict()["toUid"]) for e in self.db.collection("notificationsOutbox").stream()]
        self.assertIn(("thank_you", "donor-1"), kinds)

    def test_no_thank_you_before_delivery(self):
        item, _ = self.in_delivery()
        response = self.thank(item["id"], self.sw())
        self.assertEqual(response.status_code, 409)
        self.assertIn("error", response.get_json())

    # ---------- Admin tools and weekly summaries ----------

    def test_weekly_summary_is_queued_once_a_week(self):
        from datetime import datetime, timezone

        from app import jobs

        self.matched()  # sw-1 has an open case with a match in progress
        now = datetime.now(timezone.utc)
        with self.app.app_context():
            first = jobs.weekly_summaries(self.db, now)
            again = jobs.weekly_summaries(self.db, now + timedelta(days=1))
            next_week = jobs.weekly_summaries(self.db, now + timedelta(days=8))
        self.assertEqual(first, {"queued": 1})
        self.assertEqual(again, {"skipped": "not due"})
        self.assertEqual(next_week, {"queued": 1})
        summaries = [
            e.to_dict() for e in self.db.collection("notificationsOutbox").stream()
            if e.to_dict()["type"] == "weekly_summary"
        ]
        self.assertEqual({s["toUid"] for s in summaries}, {"sw-1"})
        self.assertIn("1 match in progress", summaries[0]["text"])

    def test_admin_stats_and_jobs(self):
        self.matched()
        self.assertEqual(self.client.get("/api/admin/stats", headers=self.sw()).status_code, 403)
        stats = self.client.get("/api/admin/stats", headers=self.admin()).get_json()
        self.assertEqual(stats["activeMatches"], 1)
        self.assertEqual(stats["openCases"], 1)
        ran = self.client.post("/api/admin/run-jobs", headers=self.admin())
        self.assertEqual(ran.status_code, 200)
        self.assertIn("lapse_overdue_matches", ran.get_json())

    def test_admin_can_take_down_a_listing(self):
        item = self.available()
        no_reason = self.act(item["id"], "withdraw_listing", self.admin(), "available")
        self.assertEqual(no_reason.status_code, 400)
        done = self.act(item["id"], "withdraw_listing", self.admin(), "available", "Duplicate listing")
        self.assertEqual(done.get_json()["status"], "withdrawn")
        donor = self.client.get(f"/api/furniture/{item['id']}", headers=self.owner()).get_json()
        self.assertEqual(donor["cancelKind"], "removed")
        self.assertEqual(self.act(item["id"], "withdraw_listing", self.owner(), "withdrawn", "x").status_code, 403)

    def test_run_jobs_needs_the_token_and_lapses_overdue_matches(self):
        from datetime import datetime, timezone

        item, _ = self.matched()
        self.db.collection("furniture").document(item["id"]).update(
            {"activeMatch.connectBy": datetime.now(timezone.utc) - timedelta(hours=1)}
        )
        self.assertEqual(self.client.post("/api/internal/run-jobs").status_code, 404)
        self.app.config["INTERNAL_SCHEDULER_TOKEN"] = "secret"
        try:
            self.assertEqual(self.client.post("/api/internal/run-jobs").status_code, 401)
            ran = self.client.post("/api/internal/run-jobs", headers={"X-Internal-Token": "secret"})
            self.assertEqual(ran.get_json()["lapse_overdue_matches"], {"lapsed": [item["id"]]})
        finally:
            self.app.config["INTERNAL_SCHEDULER_TOKEN"] = None


    # ---------- drafts, deadline expiry, relist (PRD EPIC 2) ----------

    def test_a_draft_saves_partly_then_submits_or_deletes(self):
        draft = self.client.post(
            "/api/furniture", json={"draft": True, "category": "storage"}, headers=self.owner()
        )
        self.assertEqual(draft.status_code, 201, draft.get_json())
        draft = draft.get_json()
        self.assertEqual(draft["status"], "draft")
        self.assertEqual(draft["donorStage"], "drafts")
        self.assertEqual(draft["title"], "Pre-loved storage")

        # Never public, never another donor's.
        self.assertEqual(self.client.get("/api/furniture").get_json(), [])
        other = self.client.get(f"/api/furniture/{draft['id']}", headers=self.as_user("donor-2", "donor"))
        self.assertEqual(other.status_code, 404)
        mine = self.client.get("/api/furniture/mine", headers=self.owner()).get_json()
        self.assertEqual(mine["counts"]["drafts"], 1)

        # Submitting an incomplete draft is refused and leaves it a draft.
        refused = self.act(draft["id"], "submit", self.owner(), "draft")
        self.assertEqual(refused.status_code, 400)

        # Fill it in, then submit: it goes to review with a generated title.
        full = self.create()  # a complete body, to copy the fields from
        body = {k: full[k] for k in ("subcategory", "description", "condition", "conditionNotes", "details",
                                     "usage", "photos", "dimensionsCm", "location", "collection",
                                     "expectedDeliveryDate")}
        patched = self.client.patch(
            f"/api/furniture/{draft['id']}",
            json={**body, "pickupAddress": "88 Tampines Road", "postalCode": "529889",
                  "deliveryCostAcknowledged": True},
            headers=self.owner(),
        )
        self.assertEqual(patched.status_code, 200, patched.get_json())
        self.assertEqual(patched.get_json()["status"], "draft")
        submitted = self.act(draft["id"], "submit", self.owner(), "draft")
        self.assertEqual(submitted.status_code, 200, submitted.get_json())
        self.assertEqual(submitted.get_json()["status"], "pending_review")
        self.assertEqual(submitted.get_json()["title"], "Cabinet")

        # Only a draft can be deleted.
        self.assertEqual(self.client.delete(f"/api/furniture/{draft['id']}", headers=self.owner()).status_code, 409)
        another = self.client.post(
            "/api/furniture", json={"draft": True, "category": "sofa"}, headers=self.owner()
        ).get_json()
        self.assertEqual(
            self.client.delete(f"/api/furniture/{another['id']}", headers=self.as_user("donor-2", "donor")).status_code,
            404,
        )
        self.assertEqual(self.client.delete(f"/api/furniture/{another['id']}", headers=self.owner()).status_code, 204)

    def test_a_passed_deadline_cancels_even_a_match_and_the_donor_can_relist(self):
        from app.validation import today_sgt

        item, case = self.matched()
        yesterday = (today_sgt() - timedelta(days=1)).isoformat()
        self.db.collection("furniture").document(item["id"]).update({"expectedDeliveryDate": yesterday})
        self.app.config["INTERNAL_SCHEDULER_TOKEN"] = "secret"
        try:
            ran = self.client.post("/api/internal/run-jobs", headers={"X-Internal-Token": "secret"})
        finally:
            self.app.config["INTERNAL_SCHEDULER_TOKEN"] = None
        self.assertEqual(ran.get_json()["expire_past_deadline"], {"expired": [item["id"]]})

        stored = self.db.collection("furniture").document(item["id"]).get().to_dict()
        self.assertEqual(stored["status"], "withdrawn")
        self.assertEqual(stored["cancelReason"], "deadline_passed")
        # The case's need is open again.
        self.assertFalse((self.stored_case(case["id"]).get("fulfilment") or {}).get("storage"))

        view = self.client.get(f"/api/furniture/{item['id']}", headers=self.owner()).get_json()
        self.assertEqual(view["cancelKind"], "deadline_passed")
        self.assertIn("relist", view["allowedActions"])

        too_soon = (today_sgt() + timedelta(days=1)).isoformat()
        self.assertEqual(
            self.act(item["id"], "relist", self.owner(), "withdrawn", expectedDeliveryDate=too_soon).status_code, 400
        )
        new_date = (today_sgt() + timedelta(days=10)).isoformat()
        relisted = self.act(item["id"], "relist", self.owner(), "withdrawn", expectedDeliveryDate=new_date)
        self.assertEqual(relisted.status_code, 200, relisted.get_json())
        self.assertEqual(relisted.get_json()["status"], "pending_review")
        self.assertEqual(relisted.get_json()["expectedDeliveryDate"], new_date)

    # ---------- swaps, ended matches, next available ----------

    def test_an_urgent_case_swaps_in_and_the_holder_queues_first(self):
        item, holder_case = self.matched()
        self.set_profile(self.sw("sw-2"))
        urgent = self.create_case(self.sw("sw-2"), priority="urgent")
        [offer] = self.suggestions(urgent["id"], self.sw("sw-2"))
        self.assertTrue(offer["waitlist"])
        self.assertTrue(offer["swapAvailable"])

        asked = self.act(item["id"], "request_swap", self.sw("sw-2"), "matched", caseId=urgent["id"])
        self.assertEqual(asked.status_code, 200, asked.get_json())
        self.assertTrue(asked.get_json()["swapRequestedByMe"])
        again = self.act(item["id"], "request_swap", self.sw("sw-2"), "matched", caseId=urgent["id"])
        self.assertEqual(again.status_code, 409)

        holder = self.client.get("/api/matches", headers=self.sw()).get_json()[0]
        self.assertEqual(holder["swapRequest"]["priority"], "urgent")
        self.assertIn("accept_swap", holder["allowedActions"])

        accepted = self.act(item["id"], "accept_swap", self.sw(), "matched")
        self.assertEqual(accepted.status_code, 200, accepted.get_json())
        stored = self.db.collection("furniture").document(item["id"]).get().to_dict()
        self.assertEqual(stored["activeMatch"]["caseId"], urgent["id"])
        self.assertEqual(stored["waitlist"][0]["caseId"], holder_case["id"])
        self.assertNotIn("storage", self.stored_case(holder_case["id"]).get("fulfilment") or {})
        self.assertEqual(self.stored_case(urgent["id"])["fulfilment"], {"storage": item["id"]})

    def test_a_standard_case_cannot_ask_for_a_swap(self):
        item, _ = self.matched()
        other = self.waiting()
        [offer] = self.suggestions(other["id"], self.sw("sw-2"))
        self.assertFalse(offer["swapAvailable"])
        refused = self.act(item["id"], "request_swap", self.sw("sw-2"), "matched", caseId=other["id"])
        self.assertEqual(refused.status_code, 409)

    def test_a_cancelled_match_stays_visible_to_the_social_worker(self):
        item, case = self.matched()
        cancelled = self.act(item["id"], "cancel_donation", self.owner(), "matched", reason="Moving sooner")
        self.assertEqual(cancelled.status_code, 200, cancelled.get_json())
        [ended] = self.client.get("/api/matches/ended", headers=self.sw()).get_json()
        self.assertEqual(ended["furniture"]["id"], item["id"])
        self.assertEqual(ended["ended"][0]["kind"], "cancel_donation")
        self.assertEqual(ended["ended"][0]["reason"], "Moving sooner")
        self.assertEqual(ended["ended"][0]["caseId"], case["id"])
        self.assertEqual(self.client.get("/api/matches/ended", headers=self.sw("sw-2")).get_json(), [])

    def test_next_available_is_for_the_case_owner(self):
        self.matched()
        other = self.waiting()
        mine = self.client.get(f"/api/matches/next-available?caseId={other['id']}", headers=self.sw("sw-2"))
        self.assertEqual(mine.status_code, 200)
        self.assertIsNotNone(mine.get_json()["nextAvailable"])
        theirs = self.client.get(f"/api/matches/next-available?caseId={other['id']}", headers=self.sw())
        self.assertEqual(theirs.status_code, 404)


if __name__ == "__main__":
    unittest.main()
