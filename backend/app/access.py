"""Getting the item in and out: the geometry and the lift / stairs share used
by both the match rules (rules.py) and the score (scoring.py). Kept apart from
both so neither imports the other for it. The numbers come from matching_settings.
"""

from .matching_settings import SETTINGS as _S

OPENING_CLEARANCE_CM = _S["opening_clearance_cm"]
BORDERLINE_CM = _S["borderline_cm"]
PARTIAL_SHARE = _S["partial_share"]

# The donor's dismantling answers that mean the parts can go separately.
DISMANTLES = ("yes", "already")

# The lift assumed when the case gives no lift sizes. A size the case gives wins.
LIFT_DOOR_CM = _S["lift_door_cm"]
LIFT_DEPTH_CM = _S["lift_depth_cm"]

MEASURED, ASSUMED = "measured", "assumed"


def _number(value):
    """A positive number, or None (blank, zero, text, a bool)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return value


def _sides(dimensions):
    return sorted(
        s for s in (_number((dimensions or {}).get(k)) for k in ("width", "depth", "height")) if s
    )


def opening_spare(dimensions, width, height=None):
    """Spare cm when the item goes through a width x height opening the best
    way round (on its side if need be), after the clearance; negative means it
    does not go through. Height unknown: only the width is checked.
    None when the item has fewer than two measurements."""
    sides = _sides(dimensions)
    if len(sides) < 2 or not _number(width):
        return None
    a, b = sides[0], sides[1]
    if not _number(height):
        return width - a - OPENING_CLEARANCE_CM
    return max(
        min(width - a, height - b),
        min(width - b, height - a),
    ) - OPENING_CLEARANCE_CM


def raw_short(spare):
    """How many cm too big, on the raw sizes (the clearance taken back out)."""
    return -spare - OPENING_CLEARANCE_CM


def ground_floor(side):
    """True when the end is on floor 0 or 1: no lift or stairs needed.
    An unknown floor is never assumed to be the ground floor."""
    floor = (side or {}).get("floor")
    return isinstance(floor, int) and not isinstance(floor, bool) and floor <= 1


def lift_profile(side):
    """{"door", "depth", "source", "label"} for the lift at one end."""
    door = _number((side or {}).get("liftDoorWidthCm"))
    if door is not None:
        depth = _number((side or {}).get("liftDepthCm"))
        return {"door": door, "depth": depth, "source": MEASURED, "label": f"{door:g} cm lift door"}
    return {"door": LIFT_DOOR_CM, "depth": LIFT_DEPTH_CM, "source": ASSUMED,
            "label": f"standard HDB lift ({LIFT_DOOR_CM} cm door, {LIFT_DEPTH_CM} cm deep)"}


def fits_lift(item, profile):
    """True / False, or None when the item's sizes are not known. A lift
    nobody measured is given the benefit of the doubt within the close band."""
    spare = opening_spare(item.get("dimensionsCm"), profile["door"], profile["depth"])
    if spare is None:
        return None
    if spare >= 0:
        return True
    return profile["source"] == ASSUMED and raw_short(spare) <= BORDERLINE_CM


def access_share(side, item, where):
    """(share 0..1, reason) for getting the item in or out at one end.
    ``where`` is "pickup" or "delivery", used in the reason."""
    side = side or {}
    if ground_floor(side):
        return 1, f"Ground floor at {where}"
    collection = item.get("collection") or {}
    dismantles = collection.get("disassembly") in DISMANTLES
    if side.get("hasLift") is True:
        fits = fits_lift(item, lift_profile(side))
        if collection.get("fitsInLift") == "no":
            fits = False
        if fits is not False:
            return 1, f"Lift at {where}"
        if dismantles:
            return PARTIAL_SHARE, f"Lift at {where} is small for it, but it can be dismantled"
        return 0, f"Lift at {where}, but the item doesn't fit it"
    if dismantles:
        return PARTIAL_SHARE, f"No lift at {where}, but it can be dismantled"
    return 0, f"No lift at {where}"
