from datetime import datetime, timezone

from firebase_admin import firestore
from flask import Blueprint, abort, g, jsonify, request

from . import lifecycle
from .auth import optional_user, require_auth
from .firebase import get_db
from .headers import item_header
from .validation import (
    clean_postal_code,
    clean_text,
    parse_delivery_date,
    public_patch,
    require_fields,
    today_sgt,
    validate_furniture,
)
from .whatsapp import notify_new_listing

furniture_bp = Blueprint("furniture", __name__, url_prefix="/api/furniture")
COLLECTION = lifecycle.COLLECTION

# "status" is deliberately absent: only lifecycle.py changes it. "title" is
# built from the answers (headers.item_header).
CREATE_FIELDS = lifecycle.DRAFT_FIELDS
EDITABLE = lifecycle.EDITABLE_FIELDS
PICKUP_ADDRESS_MAX_LEN = 200
# The collect-by date must be at least this many days away (PRD EPIC 1).
# Mirrors MIN_COLLECTION_DAYS in frontend/src/common/donationSpec.ts.
MIN_COLLECTION_DAYS = 3


@furniture_bp.errorhandler(lifecycle.LifecycleError)
def lifecycle_error(error):
    body = {"error": error.message}
    if error.current_status:
        body["currentStatus"] = error.current_status
    return jsonify(body), error.status_code


def _item(snapshot):
    return {**(snapshot.to_dict() or {}), "id": snapshot.id}


def _private_ref(reference):
    return reference.collection("private").document("contact")


def _read_private(reference):
    return _private_ref(reference).get().to_dict() or {}


def _match_contact(db, item, user):
    """The matched social worker's profile, for the donor's Connect button."""
    social_worker_id = lifecycle.active_match(item).get("socialWorkerId")
    if (
        not social_worker_id
        or not lifecycle.is_party(user, item)
        or not (user.get("role") == "admin" or lifecycle.is_owner(user, item))
    ):
        return None
    return db.collection(lifecycle.PROFILES).document(social_worker_id).get().to_dict()


def _validated_pickup_address(value):
    try:
        address = clean_text(value, PICKUP_ADDRESS_MAX_LEN)
    except ValueError as error:
        abort(400, description=f"Pick-up address {error}")
    if not address:
        abort(400, description="Pick-up address is required")
    return address


def _validated_postal_code(value):
    try:
        return clean_postal_code(value)
    except ValueError as error:
        abort(400, description=str(error))


def _validated_delivery_date(value):
    try:
        return parse_delivery_date(value, today_sgt(), MIN_COLLECTION_DAYS)
    except ValueError as error:
        abort(400, description=str(error))


@furniture_bp.get("")
def list_furniture():
    """Public listing of furniture. Authentication is required for create/update/delete
    operations, but the list view is intentionally public so donors and recipients can
    browse available items without signing in. Only available items and only public
    fields are returned; admins see every status through /admin/all.
    """
    user = optional_user()
    query = get_db().collection(COLLECTION).where("status", "==", "available")
    return jsonify([
        lifecycle.view(_item(document), user)
        for document in query.limit(100).stream()
    ])


@furniture_bp.get("/mine")
@require_auth({"donor", "admin"})
def list_my_furniture():
    """A donor's own donations, in every status, newest first, with stage counts."""
    db = get_db()
    snapshots = list(
        db.collection(COLLECTION)
        .where("donorId", "==", g.user["uid"])
        .order_by("createdAt", direction=firestore.Query.DESCENDING)
        .stream()
    )

    privates = {}
    if snapshots:
        for private in db.get_all([_private_ref(s.reference) for s in snapshots]):
            privates[private.reference.parent.parent.id] = private.to_dict() or {}

    counts = {stage: 0 for stage in lifecycle.DONOR_STAGES}
    items = []
    for snapshot in snapshots:
        item = _item(snapshot)
        counts[lifecycle.donor_stage(item)] += 1
        items.append(lifecycle.view(item, g.user, privates.get(snapshot.id, {})))

    return jsonify({"items": items, "counts": counts})


def _draft_private(data):
    """A draft keeps whatever address it has so far; blanks are allowed."""
    private = {}
    if data.get("pickupAddress"):
        private["pickupAddress"] = _validated_pickup_address(data["pickupAddress"])
    if data.get("postalCode"):
        private["postalCode"] = _validated_postal_code(data["postalCode"])
    return private


@furniture_bp.post("")
@require_auth({"donor", "admin", "social_worker"})
def create_furniture():
    """Submit a donation, or save it as a draft ({"draft": true}, PRD EPIC 2):
    a draft needs only its category and is checked in full when submitted."""
    data = request.get_json(force=True)
    draft = data.get("draft") is True
    if draft:
        require_fields(data, ["category"])
        item = public_patch(data, CREATE_FIELDS)
        errors = validate_furniture(item)
        if errors:
            abort(400, description="; ".join(errors))
        if item.get("expectedDeliveryDate"):
            try:
                parse_delivery_date(item["expectedDeliveryDate"], today_sgt(), 0)
            except ValueError as error:
                abort(400, description=str(error))
        private = _draft_private(data)
        status = "draft"
    else:
        require_fields(data, [
            "category", "condition", "location", "collection",
            "expectedDeliveryDate", "pickupAddress", "postalCode",
        ])
        if data.get("deliveryCostAcknowledged") is not True:
            abort(400, description="Please confirm you will cover the delivery cost")
        item = public_patch(data, CREATE_FIELDS)
        errors = validate_furniture(item, creating=True)
        if errors:
            abort(400, description="; ".join(errors))
        item["expectedDeliveryDate"] = _validated_delivery_date(data["expectedDeliveryDate"])
        pickup_address = _validated_pickup_address(data["pickupAddress"])
        private = {"pickupAddress": pickup_address, "postalCode": _validated_postal_code(data["postalCode"])}
        status = lifecycle.INITIAL_STATUS

    now = datetime.now(timezone.utc)
    item.update({
        "title": item_header(item),
        "donorId": g.user["uid"],
        "deliveryCostAcknowledged": data.get("deliveryCostAcknowledged") is True,
        "status": status,
        "statusChangedAt": now,
        "createdAt": now,
        "updatedAt": now,
    })
    if not draft:
        item["submittedAt"] = now

    db = get_db()
    reference = db.collection(COLLECTION).document()
    batch = db.batch()
    batch.set(reference, item)
    batch.set(_private_ref(reference), private)
    batch.set(
        reference.collection(lifecycle.HISTORY).document(),
        lifecycle.history_entry(None, status, "save_draft" if draft else "create", g.user, now),
    )
    if not draft:
        batch.set(
            db.collection(lifecycle.OUTBOX).document(),
            lifecycle.outbox_entry("submitted", reference.id, g.user["uid"], now),
        )
    batch.commit()

    created = {**item, "id": reference.id}
    return jsonify(lifecycle.view(created, g.user, private)), 201


@furniture_bp.get("/<item_id>")
def get_furniture(item_id):
    """The owner, the matched social worker and admins see everything; anyone
    else sees an available listing only."""
    user = optional_user()
    db = get_db()
    reference = db.collection(COLLECTION).document(item_id)
    snapshot = reference.get()
    if not snapshot.exists:
        abort(404)
    item = _item(snapshot)

    if lifecycle.is_party(user, item):
        return jsonify(lifecycle.view(
            item, user, _read_private(reference), _match_contact(db, item, user)
        ))
    if item.get("status") != "available":
        abort(404)
    return jsonify(lifecycle.view(item, user))


@furniture_bp.patch("/<item_id>")
@require_auth({"donor", "admin", "social_worker"})
def update_furniture(item_id):
    body = request.get_json(force=True) or {}
    # Field limits, and which fields a submitted item may still change, are
    # checked in lifecycle.plan_edit, after ownership and status.
    changes = public_patch(body, CREATE_FIELDS | {"deliveryCostAcknowledged"})
    if "deliveryCostAcknowledged" in changes and not isinstance(changes["deliveryCostAcknowledged"], bool):
        abort(400, description="Delivery cost acknowledgement must be true or false")
    if changes.get("expectedDeliveryDate"):
        changes["expectedDeliveryDate"] = _validated_delivery_date(changes["expectedDeliveryDate"])
    private_changes = {}
    if "pickupAddress" in body:
        private_changes["pickupAddress"] = _validated_pickup_address(body["pickupAddress"])
    if "postalCode" in body:
        private_changes["postalCode"] = _validated_postal_code(body["postalCode"])
    if not changes and not private_changes:
        abort(400, description="Nothing to update")

    db = get_db()
    reference = db.collection(COLLECTION).document(item_id)
    item = lifecycle.apply_edit(db, reference, g.user, changes, private_changes)
    return jsonify(lifecycle.view(item, g.user, _read_private(reference)))


@furniture_bp.post("/<item_id>/actions/<action>")
@require_auth()
def run_action(item_id, action):
    payload = request.get_json(silent=True) or {}
    db = get_db()
    reference = db.collection(COLLECTION).document(item_id)
    if action == "submit":
        private = _read_private(reference)
        if not private.get("pickupAddress") or not private.get("postalCode"):
            abort(400, description="Missing required fields: pickupAddress, postalCode")
    item, changed = lifecycle.apply_action(db, reference, action, g.user, payload)
    if changed and lifecycle.waitlist(item):
        lifecycle.settle_waitlist(db, reference, item)
        item = _item(reference.get())

    private = _read_private(reference) if lifecycle.is_party(g.user, item) else None
    result = lifecycle.view(item, g.user, private, _match_contact(db, item, g.user))
    if changed and action == "approve":
        notify_new_listing(result)
    return jsonify(result)


@furniture_bp.delete("/<item_id>")
@require_auth()
def delete_draft(item_id):
    """A donor deletes one of their own drafts. Submitted items are cancelled instead."""
    db = get_db()
    reference = db.collection(COLLECTION).document(item_id)
    snapshot = reference.get()
    item = _item(snapshot) if snapshot.exists else None
    if not item or not lifecycle.is_owner(g.user, item):
        abort(404)
    if item.get("status") != "draft":
        return jsonify({"error": "Only drafts can be deleted", "currentStatus": item.get("status")}), 409
    _private_ref(reference).delete()
    for entry in reference.collection(lifecycle.HISTORY).stream():
        entry.reference.delete()
    reference.delete()
    return "", 204


@furniture_bp.get("/admin/all")
@require_auth({"admin"})
def admin_list_furniture():
    return jsonify([
        lifecycle.view(_item(document), g.user)
        for document in get_db().collection(COLLECTION).stream()
    ]), 200
