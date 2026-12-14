from datetime import date, datetime, timezone

from flask import Blueprint, abort, g, jsonify, request

from .auth import require_auth
from .rules import DOOR_TYPES
from .firebase import get_db, serialise
from .validation import public_patch, require_fields
from .wishlist import build_wishlist

cases_bp = Blueprint("cases", __name__, url_prefix="/api/cases")
COLLECTION = "cases"
# "fulfilment" (which furniture fills which need) is deliberately absent: only
# lifecycle.py writes it.
EDITABLE = {"reference", "household", "location", "delivery", "priority", "status", "needs"}
DIMENSION_KEYS = ("width", "depth", "height")
CASE_STATUSES = ("open", "closed")


# What a need can ask of an item (rules.py reads them). Requirement flags default
# to "not required", so a case that leaves them alone behaves as cases always
# have. Measurements and answers default to None: None means "not given", never
# "no". A field that is absent altogether marks a case made before the question
# existed (rules.py then shows "Not checked"). Old cases are not backfilled.
SUBTYPES = {
    "washing_machine": ("either", "washer", "front_load", "top_load", "dryer", "washer_dryer"),
    "storage": ("either", "wardrobe", "cabinet", "cupboard", "sideboards", "bookshelf",
                "shelving_unit", "chest_of_drawers"),
}
COMPONENTS = {"bed": ("frame", "mattress"), "table": ("chairs",)}
APPLIANCES = ("fridge", "washing_machine")
PARTIAL = ("yes", "no")
LIFT = (True, False, "not_sure")
HOUSEHOLD_RULES = ("required", "preferred", "not_needed")
MAX_CM = 1000
MAX_FLOOR = 150


def _positive(value, label, maximum=MAX_CM, whole=False):
    """None, or a positive number up to ``maximum``."""
    if value in (None, ""):
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= maximum:
        abort(400, description=f"{label} must be a number between 1 and {maximum}")
    if whole and value != int(value):
        abort(400, description=f"{label} must be a whole number")
    return int(value) if whole else value


def _whole(value, label, maximum):
    """None, or a whole number from 0 to ``maximum``."""
    if value in (None, ""):
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or not 0 <= value <= maximum:
        abort(400, description=f"{label} must be a whole number from 0 to {maximum}")
    return int(value)


def _choice(value, label, allowed, default=None):
    if value in (None, ""):
        return default
    if value not in allowed:
        abort(400, description=f"{label} must be one of {', '.join(map(str, allowed))}")
    return value


def _flag(value, label, default=False):
    if value is None:
        return default
    if not isinstance(value, bool):
        abort(400, description=f"{label} must be true or false")
    return value


def _date(value, label):
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        abort(400, description=f"{label} must be a date (YYYY-MM-DD)")


def _clean_components(value, category):
    allowed = COMPONENTS.get(category, ())
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        abort(400, description="components must map a part to how many are needed")
    cleaned = {}
    for name, count in value.items():
        if name not in allowed:
            abort(400, description=f"A {category} need cannot ask for {name}")
        count = _positive(count, f"Number of {name}", maximum=20, whole=True)
        if count:
            cleaned[name] = count
    return cleaned


def clean_need(need):
    """One need: a category, optionally the space it must fit in, and what the
    item must offer."""
    if not isinstance(need, dict) or not isinstance(need.get("category"), str):
        abort(400, description="Each need requires a category")
    category = need["category"]
    entry = {"category": category}
    space = need.get("maxDimensionsCm")
    if space:
        if not isinstance(space, dict):
            abort(400, description="maxDimensionsCm must be width, depth and height")
        sizes = {key: space.get(key) for key in DIMENSION_KEYS if space.get(key) is not None}
        if any(
            isinstance(size, bool) or not isinstance(size, (int, float)) or size <= 0
            for size in sizes.values()
        ):
            abort(400, description="Space dimensions must be positive numbers")
        if sizes:
            entry["maxDimensionsCm"] = sizes

    entry["subtype"] = _choice(need.get("subtype"), "Type needed", SUBTYPES.get(category, ("either",)), "either")
    entry["halalRequired"] = _flag(need.get("halalRequired"), "Halal required")
    if category in APPLIANCES:
        entry["mustWork"] = _flag(need.get("mustWork"), "Must work", default=True)
    entry["components"] = _clean_components(need.get("components"), category)
    entry["partialAcceptable"] = _choice(need.get("partialAcceptable"), "Partial offer", PARTIAL)
    entry["baseHeightCm"] = _positive(need.get("baseHeightCm"), "Bed base height", maximum=150)
    return entry


def _clean_needs(needs):
    if not isinstance(needs, list):
        abort(400, description="needs must be a list")
    return [clean_need(need) for need in needs]


def clean_delivery(delivery):
    """Access at the household's home and when the item is needed by."""
    if delivery is None:
        delivery = {}
    if not isinstance(delivery, dict):
        abort(400, description="delivery must be an object")
    lift = delivery.get("hasLift")
    if lift not in LIFT and lift is not None:
        abort(400, description="Lift access must be yes, no or not sure")
    return {
        "hasLift": lift,
        "transportAvailable": _flag(delivery.get("transportAvailable"), "Transport available"),
        "deliverBy": _date(delivery.get("deliverBy"), "Deliver by"),
        "floor": _whole(delivery.get("floor"), "Floor", MAX_FLOOR),
        "stairsFlights": _whole(delivery.get("stairsFlights"), "Flights of stairs", MAX_FLOOR),
        "liftDoorWidthCm": _positive(delivery.get("liftDoorWidthCm"), "Lift door width"),
        "liftDepthCm": _positive(delivery.get("liftDepthCm"), "Lift depth"),
        "narrowEntrance": _flag(delivery.get("narrowEntrance"), "Narrow entrance"),
        "entranceWidthCm": _positive(delivery.get("entranceWidthCm"), "Entrance width"),
        "entranceHeightCm": _positive(delivery.get("entranceHeightCm"), "Entrance height"),
        "door": clean_door(delivery.get("door")),
    }


MAX_STEP_CM = 100


def clean_door(door):
    """The main door, gate and corridor (rules.door_profile). Every field is
    optional: anything left blank falls back to the standard HDB door."""
    if door is None:
        door = {}
    if not isinstance(door, dict):
        abort(400, description="door must be an object")
    return {
        "type": _choice(door.get("type"), "Door type", DOOR_TYPES),
        # Double leaf only: can the extra panel be opened? Unknown stays None.
        "doubleLeafOpens": _flag(door.get("doubleLeafOpens"), "Extra door panel opens", default=None),
        "gateWidthCm": _positive(door.get("gateWidthCm"), "Gate clear width"),
        "doorHeightCm": _positive(door.get("doorHeightCm"), "Door height"),
        "stepHeightCm": _whole(door.get("stepHeightCm"), "Step height", MAX_STEP_CM),
        "corridorCeilingCm": _positive(door.get("corridorCeilingCm"), "Corridor ceiling height"),
    }


def clean_household(household):
    if not isinstance(household, dict):
        abort(400, description="household must be an object")
    return {
        **household,
        "petFree": _choice(household.get("petFree"), "Pet-free", HOUSEHOLD_RULES),
        "smokeFree": _choice(household.get("smokeFree"), "Smoke-free", HOUSEHOLD_RULES),
    }


def clean_case(case):
    """The structured parts of a case document, checked. Only keys present are
    touched, so it works for creates and partial updates."""
    cleaned = dict(case)
    if "needs" in cleaned:
        cleaned["needs"] = _clean_needs(cleaned["needs"])
    if "delivery" in cleaned:
        cleaned["delivery"] = clean_delivery(cleaned["delivery"])
    if "household" in cleaned:
        cleaned["household"] = clean_household(cleaned["household"])
    return cleaned


def _owned_case(case_id):
    """The case reference and data, or a 404/403 for callers who may not touch it."""
    reference = get_db().collection(COLLECTION).document(case_id)
    document = reference.get()
    if not document.exists:
        abort(404)
    case = document.to_dict()
    if g.user["role"] != "admin" and case.get("socialWorkerId") != g.user["uid"]:
        abort(403, description="This case belongs to another worker")
    return reference, document, case


@cases_bp.errorhandler(403)
def forbidden(error):
    return jsonify({"error": str(error.description)}), 403


@cases_bp.errorhandler(409)
def conflict(error):
    return jsonify({"error": str(error.description)}), 409


@cases_bp.get("/wishlist")
def public_wishlist():
    """Public furniture wishlist for the marketing site and donors browsing
    without an account. See build_wishlist() for what it does and why.
    """
    cases = (document.to_dict() for document in get_db().collection(COLLECTION).stream())
    return jsonify(build_wishlist(cases))


@cases_bp.get("")
@require_auth({"social_worker", "admin"})
def list_cases():
    query = get_db().collection(COLLECTION)
    if g.user["role"] != "admin":
        query = query.where("socialWorkerId", "==", g.user["uid"])
    return jsonify([serialise(document) for document in query.limit(100).stream()])


@cases_bp.post("")
@require_auth({"social_worker", "admin"})
def create_case():
    data = request.get_json(force=True)
    require_fields(data, ["household", "location", "priority", "needs"])
    now = datetime.now(timezone.utc)
    case = clean_case(public_patch(data, EDITABLE))
    case.update({"socialWorkerId": g.user["uid"], "status": "open", "createdAt": now, "updatedAt": now})
    reference = get_db().collection(COLLECTION).document()
    reference.set(case)
    return jsonify(serialise(reference.get())), 201


@cases_bp.get("/<case_id>")
@require_auth({"social_worker", "admin"})
def get_case(case_id):
    _, document, _ = _owned_case(case_id)
    return jsonify(serialise(document))


@cases_bp.patch("/<case_id>")
@require_auth({"social_worker", "admin"})
def update_case(case_id):
    reference, _, case = _owned_case(case_id)
    changes = clean_case(public_patch(request.get_json(force=True), EDITABLE))
    if "status" in changes and changes["status"] not in CASE_STATUSES:
        abort(400, description="Case status must be open or closed")
    # A matched item points at this case, so its needs and status stay put
    # until the match ends.
    if case.get("fulfilment") and ("needs" in changes or "status" in changes):
        abort(409, description="Release this case's matched furniture first")
    changes["updatedAt"] = datetime.now(timezone.utc)
    reference.update(changes)
    return jsonify(serialise(reference.get()))


@cases_bp.delete("/<case_id>")
@require_auth({"social_worker", "admin"})
def close_case(case_id):
    reference, _, case = _owned_case(case_id)
    if case.get("fulfilment"):
        abort(409, description="Release this case's matched furniture first")
    reference.update({"status": "closed", "updatedAt": datetime.now(timezone.utc)})
    return "", 204
