"""Ranks furniture for a household case. Ranking only: the match rules
(rules.py) decide what is shown; the score orders items within each group.
The tunable numbers come from matching_settings (kept out of the repository).
"""

from datetime import date
from math import asin, cos, radians, sin, sqrt

from .access import access_share
from .categories import category_for
from .matching_settings import SETTINGS as _S

CATEGORY_LIFT_IMPORTANCE = _S["category_lift_importance"]
DEFAULT_LIFT_IMPORTANCE = _S["default_lift_importance"]
BULKY_SIDE_CM = _S["bulky_side_cm"]
SMALL_SIDE_CM = _S["small_side_cm"]
SIZE_ADJUSTMENT = _S["size_adjustment"]
HIGH_LIFT_IMPORTANCE = _S["high_lift_importance"]
COMFORT_FULL_CM = _S["comfort_full_cm"]
FIT_SHARE = _S["fit_share"]
PARTIAL_SHARE = _S["partial_share"]

# The condition scale (PRD EPIC 1, Annex A 5a): the one source for the form
# (config.py serves it), validation and scoring.
#   value: (label, definition shown on the form, share)
_CONDITION_TEXT = {
    "like_new": ("Like new", "Used very little, no visible marks"),
    "good": ("Good condition", "Light signs of use, everything works"),
    "visible_wear": ("Used with visible wear", "Clearly used, marks or fading, works fully"),
    "minor_defect": ("Minor defect but still usable", "A small fault or damage that does not stop it being used"),
    "requires_repair": ("Requires repair", "Needs fixing before it can be used"),
}
CONDITIONS = {
    key: (label, definition, _S["condition_shares"][key])
    for key, (label, definition) in _CONDITION_TEXT.items()
}
# Today's values that imply "needs repair before use".
REPAIR_CONDITIONS = {"requires_repair"}
# Values on older listings, mapped when read (stored data is never rewritten):
#   old value: (new value, implies "needs repair: yes")
LEGACY_CONDITIONS = {
    "brand_new": ("like_new", False),
    "excellent": ("like_new", False),
    "lightly_used": ("good", False),
    "well_used": ("visible_wear", False),
    "usable": ("visible_wear", False),
    "heavily_used": ("minor_defect", False),
    "repair_needed": ("requires_repair", True),
}


def normalise_condition(value):
    """(today's value, implies repair) for a stored condition. No fallback:
    an unmapped value raises KeyError, so a new option cannot slip through."""
    if value in CONDITIONS:
        return value, value in REPAIR_CONDITIONS
    return LEGACY_CONDITIONS[value]


STANDARD_WEIGHTS = _S["standard_weights"]
URGENT_WEIGHTS = _S["urgent_weights"]
NO_TRANSPORT_PENALTY = _S["no_transport_penalty"]
LOCAL_DELIVERY_KM = _S["local_delivery_km"]
MIN_SCORE = _S["min_score"]
PRIORITY_URGENCY = _S["priority_urgency"]
# Queue order across cases (waitlist, wishlist): urgent first.
PRIORITY_RANK = {"urgent": 0, "high": 1, "standard": 2}
URGENT_DAYS = _S["urgent_days"]
RELAXED_DAYS = _S["relaxed_days"]

FAR_KM = _S["far_km"]
EARTH_RADIUS_KM = 6371
# Approximate neighbourhood centres, as there are no addresses to measure from.
# Every neighbourhood in config.NEIGHBOURHOODS needs an entry (checked by
# backend/tests/test_matching.py).
NEIGHBOURHOOD_CENTROIDS = {
    "Ang Mo Kio": (1.3691, 103.8454),
    "Bedok": (1.3236, 103.9273),
    "Bishan": (1.3526, 103.8352),
    "Bukit Batok": (1.3590, 103.7637),
    "Bukit Merah": (1.2819, 103.8239),
    "Bukit Panjang": (1.3774, 103.7719),
    "Bukit Timah": (1.3294, 103.8021),
    "Choa Chu Kang": (1.3840, 103.7470),
    "Clementi": (1.3162, 103.7649),
    "Geylang": (1.3201, 103.8918),
    "Hougang": (1.3612, 103.8863),
    "Jurong East": (1.3329, 103.7436),
    "Jurong West": (1.3404, 103.7090),
    "Kallang": (1.3100, 103.8651),
    "Marine Parade": (1.3020, 103.8971),
    "Pasir Ris": (1.3721, 103.9474),
    "Punggol": (1.3984, 103.9072),
    "Queenstown": (1.2942, 103.7861),
    "Sembawang": (1.4491, 103.8185),
    "Sengkang": (1.3868, 103.8914),
    "Serangoon": (1.3554, 103.8679),
    "Tampines": (1.3496, 103.9568),
    "Toa Payoh": (1.3343, 103.8563),
    "Woodlands": (1.4382, 103.7890),
    "Yishun": (1.4304, 103.8354),
}


def category_key(item):
    """The item's category key; synonyms and older spellings map to it."""
    raw = item.get("category") or ""
    return category_for(raw) or raw.lower()


def item_categories(item):
    """Every category the item is listed under, main one first. An item can be
    tagged under more than one (PRD Annex A 2a: a sofa bed is a sofa and a bed)."""
    keys = [category_for(c) or str(c).lower() for c in item.get("categories") or [] if c]
    main = category_key(item)
    if main and main not in keys:
        keys.insert(0, main)
    return list(dict.fromkeys(keys))


def need_for(item, case):
    """The case's need this item would fill, or None. Tries each of the item's
    categories in order."""
    needs = [need for need in case.get("needs") or [] if isinstance(need, dict)]
    for category in item_categories(item):
        for need in needs:
            if category_key(need) == category:
                return need
    return None


def case_category(item, case):
    """The category the item is matched under for this case: the first of its
    categories the case needs, else its main one."""
    need = need_for(item, case)
    return category_key(need) if need else category_key(item)


def as_category(item, category):
    """The item seen as one of its categories, with that category's item type,
    so every rule and score reads it as, say, a bed rather than a sofa."""
    if not category or category_key(item) == category:
        return item
    types = item.get("subcategories") if isinstance(item.get("subcategories"), dict) else {}
    return {**item, "category": category, "subcategory": types.get(category)}


def with_footprint(item):
    """The item with a depth for the size checks. The form asks W x L x D x H
    (Annex A 3); the rules measure a footprint as width x depth, so an item
    given a length but no depth (a bed, a table) uses its length as the depth.
    The stored measurements are not changed."""
    dims = item.get("dimensionsCm") if isinstance(item.get("dimensionsCm"), dict) else None
    if not dims or _size(dims, "depth") or not _size(dims, "length"):
        return item
    return {**item, "dimensionsCm": {**dims, "depth": dims["length"]}}


def item_for_case(item, case):
    return with_footprint(as_category(item, case_category(item, case)))


def _size(dimensions, key):
    value = (dimensions or {}).get(key)
    return value if isinstance(value, (int, float)) and value > 0 else None


def size_fit(item, need):
    """How the item's size compares with the need's space:

    - "fits": the footprint fits, and so does the height when both are given
    - "taller": the footprint fits but the item is taller than the height given
    - "too_big": the footprint does not fit, even turned round
    - None: a width or depth is missing on either side

    Never excludes an item: a too-big one is shown as a weak match instead.
    """
    item_size = item.get("dimensionsCm")
    space = need.get("maxDimensionsCm")
    width, depth, max_width, max_depth = (
        _size(d, k) for d in (item_size, space) for k in ("width", "depth")
    )
    if None in (width, depth, max_width, max_depth):
        return None
    # The item can be turned, so either orientation of the footprint counts.
    if not ((width <= max_width and depth <= max_depth) or (width <= max_depth and depth <= max_width)):
        return "too_big"
    height, max_height = _size(item_size, "height"), _size(space, "height")
    if height and max_height and height > max_height:
        return "taller"
    return "fits"


def size_comfort(item, need):
    """(share or None, reason): None when no space was given."""
    item_size = item.get("dimensionsCm")
    space = need.get("maxDimensionsCm")
    fit = size_fit(item, need)
    if fit is None:
        if not _size(space, "width") or not _size(space, "depth"):
            return None, "Size not checked: no space given"
        # The worker gave the space; the donor's missing measurements are the gap.
        return 0, "Size not checked: the donor gave no measurements"
    if fit == "too_big":
        return 0, (f"Too big for the space: {item_size['width']}×{item_size['depth']} cm "
                   f"vs {space['width']}×{space['depth']} cm")
    if fit == "taller":
        return 0, (f"Fits the floor space, but taller than the height given "
                   f"({item_size['height']} cm vs {space['height']} cm)")
    width, depth = _size(item_size, "width"), _size(item_size, "depth")
    max_width, max_depth = _size(space, "width"), _size(space, "depth")
    spare = max(
        min(max_width - width, max_depth - depth) if width <= max_width and depth <= max_depth else -1,
        min(max_width - depth, max_depth - width) if depth <= max_width and width <= max_depth else -1,
    )
    height, max_height = _size(item_size, "height"), _size(space, "height")
    if height and max_height:
        spare = min(spare, max_height - height)
    share = FIT_SHARE + (1 - FIT_SHARE) * min(spare, COMFORT_FULL_CM) / COMFORT_FULL_CM
    if share >= 1:
        return 1, "Fits the space with room to spare"
    return share, f"Fits the space ({spare:g} cm spare)"


def lift_importance(item):
    """0 to 1: how much lift access matters for moving this item."""
    importance = CATEGORY_LIFT_IMPORTANCE.get(category_key(item), DEFAULT_LIFT_IMPORTANCE)
    sides = [
        size for size in (_size(item.get("dimensionsCm"), key) for key in ("width", "depth", "height"))
        if size is not None
    ]
    if sides and max(sides) >= BULKY_SIDE_CM:
        importance += SIZE_ADJUSTMENT
    elif len(sides) == 3 and max(sides) <= SMALL_SIDE_CM:
        importance -= SIZE_ADJUSTMENT
    return min(max(importance, 0), 1)


def _km(a, b):
    """Great-circle distance between two (lat, lng) points."""
    lat1, lng1, lat2, lng2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(h))


def _distance_km(item, case):
    """Km between the two neighbourhoods (0 for the same one), or None if unknown."""
    item_district = (item.get("location") or {}).get("district")
    case_district = (case.get("location") or {}).get("district")
    if not item_district or not case_district:
        return None
    if item_district == case_district:
        return 0
    here = NEIGHBOURHOOD_CENTROIDS.get(item_district)
    there = NEIGHBOURHOOD_CENTROIDS.get(case_district)
    if not here or not there:
        return None
    return _km(here, there)


def _proximity(km):
    """The share of the proximity points and the reason, or (0, None)."""
    if km is None or km >= FAR_KM:
        return 0, None
    if km == 0:
        return 1, "Same neighbourhood"
    return 1 - km / FAR_KM, f"About {round(km)} km away"


def _access(item, case):
    """The share of the access points (half per end) and the reasons."""
    pickup, pickup_reason = access_share(item.get("collection"), item, "pickup")
    delivery, delivery_reason = access_share(case.get("delivery"), item, "delivery")
    return (pickup + delivery) / 2, [pickup_reason, delivery_reason]


def _transport(item, case, km):
    """The share of the transport points (None: nobody said) and the reason."""
    if (case.get("delivery") or {}).get("transportAvailable") is True:
        return 1, "Household has transport"
    area = (item.get("collection") or {}).get("deliveryArea")
    if area == "network":
        return 1, "Donor can deliver"
    if area == "local":
        if km is not None and km <= LOCAL_DELIVERY_KM:
            return 1, "Donor can deliver nearby"
        return PARTIAL_SHARE, "Donor delivers near their area only"
    if area == "maybe":
        return PARTIAL_SHARE, "Donor may help deliver"
    if area == "no":
        return 0, "No transport on either side"
    return None, "Transport not confirmed"


def _days_left(item, today):
    try:
        delivery = date.fromisoformat(item.get("expectedDeliveryDate") or "")
    except ValueError:
        return None
    return (delivery - today).days


def family_urgency(case, today):
    urgency = PRIORITY_URGENCY.get(case.get("priority") or "standard", 0)
    try:
        due = date.fromisoformat((case.get("delivery") or {}).get("deliverBy") or "")
    except ValueError:
        return urgency
    days = (due - today).days
    by_date = min(max((RELAXED_DAYS - days) / (RELAXED_DAYS - URGENT_DAYS), 0), 1)
    return max(urgency, by_date)


def _ready(item, case, today):
    available = (item.get("collection") or {}).get("availableFrom")
    if available in (None, ""):
        return None, None
    if available == "now":
        return 1, "Available now"
    if available == "not_sure":
        return PARTIAL_SHARE, "Donor not sure when it is available"
    try:
        start = date.fromisoformat(available)
    except ValueError:
        return None, None
    if start <= today:
        return 1, "Available now"
    due = (case.get("delivery") or {}).get("deliverBy")
    if due and available <= due:
        return PARTIAL_SHARE, f"Available from {available}, before it is needed"
    return 0, f"Only available from {available}"


def weights_for(urgency):
    """The criteria weights for a family urgency 0..1; they add up to 100."""
    return {key: (1 - urgency) * STANDARD_WEIGHTS[key] + urgency * URGENT_WEIGHTS[key]
            for key in STANDARD_WEIGHTS}


# Missing details: (label shown on the card, points off).
_MISSING_LABELS = {
    "space": "space for the item",
    "item_size": "item measurements",
    "case_area": "family's neighbourhood",
    "item_area": "donor's neighbourhood",
    "case_access": "lift / floor at the family's home",
    "entrance_width": "entrance width",
    "exactness": "whether the measurements are exact",
    "dismantling": "whether it can be dismantled",
    "pickup_access": "lift / floor at pickup",
    "available_from": "when it is available",
    "collect_by": "donor's collect-by date",
    "deliver_by": "date needed by",
}
MISSING = {key: (label, _S["missing_points"][key]) for key, label in _MISSING_LABELS.items()}
MAX_DEMERIT = _S["max_demerit"]


def _blank(value):
    return value is None or value == ""


def missing_details(item, case, need):
    """The MISSING keys this pairing lacks."""
    missing = []
    space = need.get("maxDimensionsCm") or {}
    if not (_size(space, "width") and _size(space, "depth")):
        missing.append("space")
    dims = item.get("dimensionsCm") or {}
    if not (_size(dims, "width") and _size(dims, "depth")):
        missing.append("item_size")
    elif item.get("dimensionsApproximate") is None:
        missing.append("exactness")
    if not (case.get("location") or {}).get("district"):
        missing.append("case_area")
    if not (item.get("location") or {}).get("district"):
        missing.append("item_area")
    delivery = case.get("delivery") or {}
    if delivery.get("hasLift") not in (True, False) or (delivery.get("hasLift") is False
                                                       and _blank(delivery.get("floor"))):
        missing.append("case_access")
    if delivery.get("narrowEntrance") is True and not _size(delivery, "entranceWidthCm"):
        missing.append("entrance_width")
    if _blank(delivery.get("deliverBy")):
        missing.append("deliver_by")
    collection = item.get("collection") or {}
    if _blank(collection.get("disassembly")) or collection.get("disassembly") == "not_sure":
        missing.append("dismantling")
    if collection.get("hasLift") not in (True, False) and _blank(collection.get("floor")):
        missing.append("pickup_access")
    if collection.get("availableFrom") in ("not_sure", None, ""):
        missing.append("available_from")
    if _blank(item.get("expectedDeliveryDate")):
        missing.append("collect_by")
    return missing


def missing_demerit(missing):
    return min(sum(MISSING[key][1] for key in missing), MAX_DEMERIT)


def _scaled(criteria):
    """criteria: {key: (weight, share or None)}. Leaves out the ones without
    data and scales the rest to 100. Returns (points earned, weights), both
    on the 0..100 scale, and the keys left out."""
    available = {key: weight for key, (weight, share) in criteria.items() if share is not None and weight > 0}
    total = sum(available.values())
    scale = 100 / total if total else 0
    weights = {key: weight * scale for key, weight in available.items()}
    raw = {key: weights[key] * criteria[key][1] for key in available}
    # Round so the points always add up to the rounded total (largest remainder).
    points = {key: int(value) for key, value in raw.items()}
    short = round(sum(raw.values())) - sum(points.values())
    for key in sorted(raw, key=lambda k: raw[k] - points[k], reverse=True)[:max(short, 0)]:
        points[key] += 1
    not_scored = [key for key, (weight, share) in criteria.items() if share is None and weight > 0]
    return points, weights, not_scored


def score_match(item, case, today):
    """Transparent score out of 100. Return None when a hard constraint fails
    (wrong category, or the item is no longer available)."""
    need = need_for(item, case)
    if need is None:
        return None
    item = item_for_case(item, case)
    if item.get("status") != "available":
        return None

    importance = lift_importance(item)
    family = family_urgency(case, today)
    weight = weights_for(family)
    reasons = []
    criteria = {}

    # Request fit.
    share, reason = size_comfort(item, need)
    criteria["size"] = (weight["size"], share)
    reasons.append(reason)
    fit = size_fit(item, need)

    condition, _ = normalise_condition(item.get("condition"))
    label, _, condition_share = CONDITIONS[condition]
    criteria["condition"] = (weight["condition"], condition_share)
    reasons.append(label)

    # Delivery feasibility.
    km = _distance_km(item, case)
    share, reason = _proximity(km)
    criteria["proximity"] = (weight["proximity"], None if km is None else share)
    if reason:
        reasons.append(reason)

    share, access_reasons = _access(item, case)
    # Lift importance sets how much poor access costs, not a bonus for good access.
    criteria["access"] = (weight["access"], 1 - importance * (1 - share))
    reasons.extend(access_reasons)
    if importance >= HIGH_LIFT_IMPORTANCE and share < 1:
        reasons.append("Lift access matters for this item, and one end has limited access")

    # Transport is no longer scored; no transport on either side costs ranking.
    share, reason = _transport(item, case, km)
    reasons.append(reason)
    rank_penalty = NO_TRANSPORT_PENALTY if share == 0 else 0

    days = _days_left(item, today)
    # Urgent on the donor's delivery date itself. Items past it are still shown.
    urgent = days == 0
    share = None
    if days is not None:
        share = min(max((RELAXED_DAYS - days) / (RELAXED_DAYS - URGENT_DAYS), 0), 1)
        if days < 0:
            reasons.append("Past the donor's delivery date")
        elif urgent:
            reasons.append("Last day for donation")
        elif share:
            reasons.append(f"Needs a home within {days} day{'' if days == 1 else 's'}")
    criteria["urgency"] = (weight["urgency"], share)

    if weight["ready"] > 0:
        share, reason = _ready(item, case, today)
        criteria["ready"] = (weight["ready"], share)
        if reason:
            reasons.append(reason)

    points, weights, not_scored = _scaled(criteria)
    earned = sum(points.values())
    missing = missing_details(item, case, need)
    demerit = missing_demerit(missing)
    score = max(earned - demerit, 0)
    fit_points = points.get("size", 0) + points["condition"]
    fit_max = round(weights.get("size", 0) + weights["condition"])
    return {
        "score": score,
        # Points before missing details are taken off.
        "earned": earned,
        "missingDemerit": demerit,
        "missingFields": [MISSING[key][0] for key in missing],
        "familyUrgency": round(family, 2),
        # Ranking points off (no transport on either side); the score shown is unchanged.
        "rankPenalty": rank_penalty,
        "fit": fit_points,
        "feasibility": earned - fit_points,
        "fitMax": fit_max,
        "feasibilityMax": 100 - fit_max,
        # Points earned per criterion, on the 0..100 scale (they add up to score).
        "scoreBreakdown": points,
        "weights": {key: round(weight, 1) for key, weight in weights.items()},
        # The share 0..1 each scored criterion earned, before rounding.
        "shares": {key: round(share, 3) for key, (_, share) in criteria.items()
                   if share is not None and key in weights},
        # Criteria left out for lack of data; their points went to the rest.
        "notScored": not_scored,
        "reasons": reasons,
        "urgent": urgent,
        # A too-big item is always weak: shown, but only behind the reveal.
        "weak": score < MIN_SCORE or fit == "too_big",
    }
