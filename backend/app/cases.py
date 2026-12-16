from datetime import date, datetime, timezone

from flask import Blueprint, abort, g, jsonify, request

from . import case_spec as spec
from .auth import require_auth
from .rules import DOOR_TYPES
from .firebase import get_db, serialise
from .validation import public_patch, require_fields, today_sgt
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
#
# The questions are the PRD EPIC 5a question bank (case_spec.py).
SUBTYPES = {
    category: ("either", *spec.LEGACY_SUBTYPES.get(category, ()), *types)
    for category, types in spec.SUBTYPES.items()
}
COMPONENTS = {"bed": ("frame", "mattress"), "table": ("chairs",)}
APPLIANCES = ("fridge", "washing_machine")
PARTIAL = ("yes", "no")
LIFT = (True, False, "not_sure")
HOUSEHOLD_RULES = ("required", "preferred", "not_needed", "not_sure")
MAX_CM = 1000
MAX_FLOOR = 150
POSTAL_CODE_DIGITS = 6
ADDRESS_MAX = 120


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


def _text(value, label, maximum):
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        abort(400, description=f"{label} must be text")
    value = value.strip()
    if len(value) > maximum:
        abort(400, description=f"{label} must be at most {maximum} characters")
    return value or None


def _range(value, label, maximum):
    """None, or {"min", "max"} with 0 < min <= max <= maximum (either may be missing)."""
    if value in (None, ""):
        return None
    if not isinstance(value, dict):
        abort(400, description=f"{label} must be a range")
    low = _positive(value.get("min"), f"{label} (from)", maximum)
    high = _positive(value.get("max"), f"{label} (to)", maximum)
    if low is not None and high is not None and low > high:
        abort(400, description=f"{label}: the first number must not be more than the second")
    return {"min": low, "max": high} if (low is not None or high is not None) else None


def _size(value, label, keys=("width", "length")):
    """None, or {key: cm} for the keys given."""
    if value in (None, ""):
        return None
    if not isinstance(value, dict):
        abort(400, description=f"{label} must give {' and '.join(keys)}")
    sizes = {key: _positive(value.get(key), f"{label} {key}") for key in keys}
    sizes = {key: size for key, size in sizes.items() if size is not None}
    return sizes or None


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


def _clean_space(need, category, subtype, entry):
    """Z01 / Z02: the space the item must fit in, and room to open it.

    The form sends ``space`` ({"width", "depth", "height", "basis", "measured"});
    older callers send ``maxDimensionsCm`` directly. ``maxDimensionsCm`` is
    stored as the net space the rules check against."""
    space = need.get("space")
    if space is None:
        legacy = need.get("maxDimensionsCm")
        if legacy:
            if not isinstance(legacy, dict):
                abort(400, description="maxDimensionsCm must be width, depth and height")
            sizes = {key: legacy.get(key) for key in DIMENSION_KEYS if legacy.get(key) is not None}
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0 for v in sizes.values()):
                abort(400, description="Space dimensions must be positive numbers")
            if sizes:
                entry["maxDimensionsCm"] = sizes
        return
    if not isinstance(space, dict):
        abort(400, description="space must be an object")
    measured = _flag(space.get("measured"), "Space measured", default=True)
    entry["spaceMeasured"] = measured
    entry["spaceBasis"] = _choice(space.get("basis"), "Space measured as", spec.SPACE_BASIS)
    entered = {key: _positive(space.get(key), f"Space {key}") for key in DIMENSION_KEYS}
    entered = {key: size for key, size in entered.items() if size is not None}
    if measured and entered:
        net, error = spec.net_space(category, subtype, entered, entry["spaceBasis"])
        if error:
            abort(400, description=error)
        entry["spaceEnteredCm"] = entered
        entry["maxDimensionsCm"] = net
    entry["roomToOpen"] = _choice(space.get("roomToOpen"), "Room to open", spec.YES_NO_UNSURE)
    entry["roomToOpenCm"] = _positive(space.get("roomToOpenCm"), "Room to open")


def clean_need(need):
    """One need: a category, the type, how many, the space it must fit in, and
    what the item must offer (PRD EPIC 5a, Annex A)."""
    if not isinstance(need, dict) or not isinstance(need.get("category"), str):
        abort(400, description="Each need requires a category")
    category = need["category"]
    entry = {"category": category}
    subtype = _choice(need.get("subtype"), "Type needed", SUBTYPES.get(category, ("either",)), "either")
    if category == "standing_fan" and subtype == "either":
        subtype = "standing_fan"  # Q02: the fan is selected for the worker
    entry["subtype"] = subtype
    if subtype == spec.OTHERS:
        entry["subtypeOther"] = _text(need.get("subtypeOther"), "Other type", spec.SUBTYPE_OTHER_MAX)
    if "alternatives" in need:
        alternatives = need.get("alternatives") or []
        allowed = spec.SUBTYPES.get(category, ())
        if not isinstance(alternatives, list) or any(a not in allowed for a in alternatives):
            abort(400, description="Other acceptable types must be types of the same furniture")
        entry["alternatives"] = [a for a in dict.fromkeys(alternatives) if a != subtype]
    if "quantity" in need:
        entry["quantity"] = _positive(need.get("quantity"), "How many", spec.MAX_QUANTITY, whole=True) or 1
    _clean_space(need, category, subtype, entry)

    asks = set(spec.questions_for(category, subtype)) if subtype in spec.SUBTYPES.get(category, ()) else set()
    if "foodUse" in need:  # F03: the fridge's halal question
        entry["foodUse"] = _choice(need.get("foodUse"), "Food-use requirement", spec.FOOD_USE)
        entry["halalRequired"] = entry["foodUse"] == "halal_only"
    else:
        entry["halalRequired"] = _flag(need.get("halalRequired"), "Halal required")
    if category in APPLIANCES:
        entry["mustWork"] = _flag(need.get("mustWork"), "Must work", default=True)

    # Laundry (L01-L05).
    if asks & {"L01", "L02", "L03", "L04", "L05"} or any(k in need for k in ("loadKg", "powerSocket")):
        entry["laundryUsers"] = _choice(need.get("laundryUsers"), "People using the machine", spec.LAUNDRY_USERS)
        entry["highVolume"] = _choice(need.get("highVolume"), "A lot of laundry", spec.YES_NO_UNSURE)
        entry["loadKg"] = _range(need.get("loadKg"), "Load (kg)", 50)
        entry["powerSocket"] = _choice(need.get("powerSocket"), "Power socket", spec.YES_NO_UNSURE)
        if "L04" in asks or "waterInlet" in need:
            entry["waterInlet"] = _choice(need.get("waterInlet"), "Water supply", spec.YES_NO_UNSURE)
            entry["drainage"] = _choice(need.get("drainage"), "Drainage", spec.YES_NO_UNSURE)
        if "L05" in asks or "dryerType" in need:
            entry["dryerType"] = _choice(need.get("dryerType"), "Dryer type", spec.DRYER_TYPES)
            entry["dryerVentReady"] = _choice(need.get("dryerVentReady"), "Ventilation or drainage", spec.YES_NO_UNSURE)
    # Fridge (F01-F02; L03 power socket).
    if category == "fridge" and (asks or "litres" in need):
        entry["litres"] = _range(need.get("litres"), "Fridge capacity (litres)", 1500)
        entry["powerSocket"] = _choice(need.get("powerSocket"), "Power socket", spec.YES_NO_UNSURE)
        if "F02" in asks:
            entry["twoDoorStyle"] = _choice(need.get("twoDoorStyle"), "Two-door style", spec.TWO_DOOR_STYLES)
    # Seats, sleepers, tables, chairs (S01, S04, T01, T02, H01).
    if "S01" in asks or "seatsMin" in need:
        entry["seatsMin"] = _positive(need.get("seatsMin"), "People using it at once", 20, whole=True)
    if "S04" in asks or "sleepers" in need:
        entry["sleepers"] = _positive(need.get("sleepers"), "People sleeping on it", 6, whole=True)
    if "T02" in asks:
        if subtype == "study_desk":
            entry["deskUse"] = _choice(need.get("deskUse"), "Desk use", spec.DESK_USES)
        else:
            entry["tableShape"] = _choice(need.get("tableShape"), "Table shape", spec.TABLE_SHAPES)
    if "H01" in asks or "surfaceHeightCm" in need:
        entry["surfaceHeightCm"] = _positive(need.get("surfaceHeightCm"), "Table or counter height", 150)
    # Bed (B01-B03).
    if category == "bed" and (asks or "bedSize" in need):
        entry["bedSize"] = _choice(need.get("bedSize"), "Bed size", spec.BED_SIZES)
        if entry["bedSize"] == "custom":
            entry["bedSizeCm"] = _size(need.get("bedSizeCm"), "Custom bed size")
        if "B02" in asks:
            entry["existingSizeCm"] = _size(need.get("existingSizeCm"), "Size of what the household has")
        if "B03" in asks:
            entry["frameDesign"] = _choice(need.get("frameDesign"), "Bed frame design", spec.FRAME_DESIGNS)
    # Storage (ST01-ST02).
    if category == "storage" and (asks or "opening" in need):
        entry["opening"] = _choice(need.get("opening"), "How it opens", spec.OPENINGS,
                                   spec.STORAGE_OPENING.get(subtype))
        if subtype in spec.TALL_STORAGE:
            entry["wallAnchor"] = _choice(need.get("wallAnchor"), "Can be secured to the wall", spec.YES_NO_UNSURE)

    # Parts: a bed's type says which parts it needs; a dining table's T01 how many chairs.
    components = need.get("components")
    if components in (None, "", {}) and subtype in spec.BED_COMPONENTS:
        components = dict(spec.BED_COMPONENTS[subtype])
    if category == "table" and "chairsNeeded" in need:
        chairs = _whole(need.get("chairsNeeded"), "Dining chairs needed", 20)
        entry["chairsNeeded"] = chairs
        components = {"chairs": chairs} if chairs else {}
    entry["components"] = _clean_components(components, category)
    entry["partialAcceptable"] = _choice(need.get("partialAcceptable"), "Partial offer", PARTIAL)
    entry["baseHeightCm"] = _positive(need.get("baseHeightCm"), "Bed base height", maximum=150)
    if "otherRequirement" in need:
        entry["otherRequirement"] = _text(need.get("otherRequirement"), "Other requirement", spec.OTHER_REQUIREMENT_MAX)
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
    floor = _whole(delivery.get("floor"), "Floor", MAX_FLOOR)
    # D03 asks one question; the rules read it as lift and floor.
    access = _choice(delivery.get("access"), "Getting to the floor", spec.ACCESS)
    if access is not None:
        lift = {"lift": True, "no_lift": False, "level_1": False, "not_sure": "not_sure"}[access]
        if access == "level_1":
            floor = 1
    if lift not in LIFT and lift is not None:
        abort(400, description="Lift access must be yes, no or not sure")
    difficulties = delivery.get("difficulties")
    narrow = _flag(delivery.get("narrowEntrance"), "Narrow entrance")
    cleaned_difficulties = None
    if difficulties is not None:
        if not isinstance(difficulties, list) or any(d not in spec.DIFFICULTIES for d in difficulties):
            abort(400, description="Delivery difficulties must be from the list")
        cleaned_difficulties = list(dict.fromkeys(difficulties))
        exclusive = [d for d in cleaned_difficulties if d in spec.EXCLUSIVE_DIFFICULTIES]
        if exclusive and len(cleaned_difficulties) > 1:
            abort(400, description="\"None\" and \"Not sure\" cannot be ticked with anything else")
        narrow = narrow or "narrow_entrance" in cleaned_difficulties
    return {
        "access": access,
        "difficulties": cleaned_difficulties,
        "address": clean_address(delivery.get("address")),
        "hasLift": lift,
        "transportAvailable": _flag(delivery.get("transportAvailable"), "Transport available"),
        "deliverBy": _date(delivery.get("deliverBy"), "Deliver by"),
        "floor": floor,
        "stairsFlights": _whole(delivery.get("stairsFlights"), "Flights of stairs", MAX_FLOOR),
        "liftDoorWidthCm": _positive(delivery.get("liftDoorWidthCm"), "Lift door width"),
        "liftDepthCm": _positive(delivery.get("liftDepthCm"), "Lift depth"),
        "narrowEntrance": narrow,
        "entranceWidthCm": _positive(delivery.get("entranceWidthCm"), "Entrance width"),
        "entranceHeightCm": _positive(delivery.get("entranceHeightCm"), "Entrance height"),
        "door": clean_door(delivery.get("door")),
    }


MAX_STEP_CM = 100


def clean_address(address):
    """D05: where to deliver. Private: cases are only served to their worker
    and admins (never on the public wishlist)."""
    if address in (None, ""):
        return None
    if not isinstance(address, dict):
        abort(400, description="address must be an object")
    postal = str(address.get("postalCode") or "").strip()
    if postal and not (postal.isdigit() and len(postal) == POSTAL_CODE_DIGITS):
        abort(400, description="Postal code must be six digits")
    return {
        "block": _text(address.get("block"), "Block or house number", 20),
        "street": _text(address.get("street"), "Street", ADDRESS_MAX),
        "unit": _text(address.get("unit"), "Unit", 20),
        "postalCode": postal or None,
    }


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
        # D02: the clear opening, when measured (or for an "others" door).
        "clearWidthCm": _positive(door.get("clearWidthCm"), "Doorway clear width"),
        "clearHeightCm": _positive(door.get("clearHeightCm"), "Doorway clear height"),
    }


def clean_household(household):
    if not isinstance(household, dict):
        abort(400, description="household must be an object")
    return {
        **household,
        "summary": _text(household.get("summary"), "Why the household needs it", spec.REASON_MAX),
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


def require_delivery(case):
    """D05 / D06 are required on a new case: where, and a needed-by date that
    is not in the past (Singapore time)."""
    delivery = case.get("delivery") or {}
    address = delivery.get("address") or {}
    if not (address.get("block") and address.get("street") and address.get("postalCode")):
        abort(400, description="Enter the delivery address: block or house number, street and postal code")
    if not delivery.get("deliverBy"):
        abort(400, description="Choose the date the household needs the item by")
    if date.fromisoformat(delivery["deliverBy"]) < today_sgt():
        abort(400, description="The needed-by date cannot be in the past")
    # The block's postal code also keys the door profile (rules.block_key).
    case.setdefault("location", {})["postalCode"] = address["postalCode"]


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
    require_delivery(case)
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
