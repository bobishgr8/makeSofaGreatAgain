"""The social worker request form (PRD EPIC 5a): which questions apply to which
item type (Annex B), the allowed answers (Annex A) and the sizing presets
(Annex C). Pure, so cases.py, rules.py and the tests share one copy.

frontend/src/common/caseSpec.ts mirrors this file for the form; keep the two in
step (backend/tests/test_case_form.py checks the subtype keys match).

Subtype keys are the donor form's item types as rules.item_subtype makes them:
"Bed frame only" -> "bed_frame_only", "L-shaped" -> "l_shaped".
"""

YES_NO_UNSURE = ("yes", "no", "not_sure")

SUBTYPES = {
    "washing_machine": ("top_load", "front_load", "dryer"),
    "fridge": ("single_door", "two_door", "three_door", "others"),
    "sofa": ("l_shaped", "recliner", "sofa_bed", "ottoman", "settee", "others"),
    "table": ("dining_table", "dining_set", "study_desk", "coffee_table", "console_tables", "side_tables", "others"),
    "chair": ("dining_chair", "office_chair", "armchair", "stool", "bar_chairs", "bench", "lounge_chair",
              "ottoman", "others"),
    "bed": ("bed_frame_only", "mattress_only", "bed_frame_and_mattress"),
    "storage": ("wardrobe", "cupboard", "cabinet", "bookshelf", "chest_of_drawers", "sideboards",
                "shelving_unit", "others"),
    "standing_fan": ("standing_fan",),
}
# Accepted on cases made with the earlier form.
LEGACY_SUBTYPES = {"washing_machine": ("either", "washer", "washer_dryer"), "storage": ("either",)}
OTHERS = "others"
SUBTYPE_OTHER_MAX = 50
REASON_MAX = 200
OTHER_REQUIREMENT_MAX = 100
MAX_QUANTITY = 20

# Annex B: the extra question IDs per category and subtype ("*" = every subtype).
EXTRA_QUESTIONS = {
    "washing_machine": {"top_load": ("L01", "L02", "L03", "L04"), "front_load": ("L01", "L02", "L03", "L04"),
                        "dryer": ("L02", "L03", "L05")},
    "fridge": {"two_door": ("F01", "F02", "F03", "L03"), "*": ("F01", "F03", "L03")},
    "sofa": {"sofa_bed": ("S01", "S04", "Q06"), "ottoman": ("Q06",), "*": ("S01", "Q06")},
    "table": {"dining_table": ("S01", "T01", "T02"), "dining_set": ("S01", "T01", "T02"),
              "study_desk": ("T02", "S01"), "*": ()},
    "chair": {"dining_chair": ("H01", "Q06"), "office_chair": ("H01", "Q06"), "stool": ("H01", "Q06"),
              "bar_chairs": ("H01", "Q06"), "bench": ("S01", "Q06"), "*": ("Q06",)},
    "bed": {"bed_frame_only": ("B01", "B02", "B03", "S04", "Q06"), "mattress_only": ("B01", "B02", "S04", "Q06"),
            "bed_frame_and_mattress": ("B01", "B03", "S04", "Q06")},
    "storage": {"*": ("ST01", "ST02")},
    "standing_fan": {"*": ()},
}
# Z01 (space) applies to every category but the fan.
SIZED = tuple(category for category in SUBTYPES if category != "standing_fan")
# Pet-free / smoke-free (Q06) only for upholstered items, beds and chairs.
SOFT = ("sofa", "chair", "bed")


def questions_for(category, subtype):
    """The Annex B question IDs for this category and subtype."""
    table = EXTRA_QUESTIONS.get(category, {})
    ids = table.get(subtype, table.get("*", ()))
    if category in SIZED:
        ids = (*ids, "Z01", "Z02")
    return ids


# Annex A answers.
LAUNDRY_USERS = ("1-2", "3-4", "5-6", "7-8", "9-10", "10+", "not_sure")
DRYER_TYPES = ("vented", "condenser", "heat_pump", "any", "not_sure")
TWO_DOOR_STYLES = ("top_bottom", "side_by_side", "either", "not_sure")
FOOD_USE = ("no_preference", "halal_only", "not_sure")
TABLE_SHAPES = ("round", "square", "rectangular", "oval", "no_preference")
DESK_USES = ("writing", "laptop", "desktop", "mixed")
BED_SIZES = ("single", "super_single", "queen", "king", "custom", "not_sure")
FRAME_DESIGNS = ("storage", "divan", "pull_out", "bunk", "loft", "standard", "no_preference")
OPENINGS = ("hinged", "sliding", "drawers", "open", "any")
SPACE_BASIS = ("gross", "net", "not_sure")
ACCESS = ("level_1", "lift", "no_lift", "not_sure")
DIFFICULTIES = ("stairs", "narrow_corridor", "narrow_entrance", "not_sure", "none")
EXCLUSIVE_DIFFICULTIES = ("not_sure", "none")

# Washer guidance (Annex A, under the table): users -> suggested kg range.
WASHER_KG_BY_USERS = {"1-2": (6, 7), "3-4": (8, 9), "5-6": (9, 10), "7-8": (10, 12), "9-10": (12, 16)}
HIGH_VOLUME_EXTRA_KG = 2

# Annex C: washer presets (kg band -> W, D, H cm).
WASHER_PRESETS = (
    ((6, 7), (60, 48, 85)),
    ((8, 10), (60, 65, 85)),
    ((11, 12), (60, 65, 85)),
    ((13, 99), (68.6, 85, 99)),
)
# Gross space -> net: washer example allowances, deducted once (Annex C).
ALLOWANCES_CM = {
    "washing_machine": {"side": 2.5, "rear": 15, "above_top_load": 50, "front_opening": 50},
}
# Annex C: fridge configuration -> litres and size ranges (min, max).
FRIDGE_PRESETS = {
    "single_door": {"litres": (100, 250), "width": (50, 60), "depth": (55, 65), "height": (100, 160)},
    "top_bottom": {"litres": (220, 450), "width": (55, 75), "depth": (60, 75), "height": (150, 185)},
    "side_by_side": {"litres": (500, 650), "width": (85, 92), "depth": (65, 75), "height": (175, 185)},
    "three_door": {"litres": (300, 450), "width": (60, 70), "depth": (65, 75), "height": (170, 185)},
}
# Annex C: mattress sizes (width, length cm).
MATTRESS_CM = {"single": (91, 190), "super_single": (107, 190), "queen": (152, 190), "king": (183, 190)}
MATTRESS_TOLERANCE_CM = 4
# People a mattress size sleeps.
SLEEPS = {"single": 1, "super_single": 1, "queen": 2, "king": 2}
# The donor form's mattress size answers.
DONOR_MATTRESS = {"Single": "single", "Super Single": "super_single", "Queen": "queen", "King": "king"}

# Bed subtype -> the parts it asks for (rules.components).
BED_COMPONENTS = {
    "bed_frame_only": {"frame": 1},
    "mattress_only": {"mattress": 1},
    "bed_frame_and_mattress": {"frame": 1, "mattress": 1},
}

# Storage subtypes whose opening is known from the type alone (ST01 defaults).
STORAGE_OPENING = {"chest_of_drawers": "drawers", "bookshelf": "open", "shelving_unit": "open"}
# Tall storage that may need anchoring to the wall (ST02 applies).
TALL_STORAGE = ("wardrobe", "cupboard", "bookshelf", "shelving_unit", "others")


def suggested_kg(users, high_volume):
    """Washer guidance: a (min, max) kg range for the household, or None."""
    band = WASHER_KG_BY_USERS.get(users)
    if band is None:
        return None
    extra = HIGH_VOLUME_EXTRA_KG if high_volume == "yes" else 0
    return band[0] + extra, band[1] + extra


def washer_preset(kg):
    """Annex C reference size (W, D, H) for a washer of ``kg``, or None."""
    for (low, high), size in WASHER_PRESETS:
        if low <= kg <= high:
            return size
    return None


def net_space(category, subtype, entered, basis):
    """The space the item itself can take, from what the worker entered.

    ``entered`` is {"width", "depth", "height"} (any may be missing). For a
    gross measurement the side, rear and above allowances are deducted once;
    net (and not sure) is used as entered. Returns (net dict, error or None):
    an allowance that leaves nothing is an error, not a zero."""
    if basis != "gross":
        return dict(entered), None
    allowance = ALLOWANCES_CM.get(category) or {}
    net = dict(entered)
    if "width" in net:
        net["width"] = round(net["width"] - 2 * allowance.get("side", 0), 1)
    if "depth" in net:
        net["depth"] = round(net["depth"] - allowance.get("rear", 0), 1)
    if "height" in net and subtype == "top_load":
        net["height"] = round(net["height"] - allowance.get("above_top_load", 0), 1)
    for side, size in net.items():
        if size <= 0:
            return None, f"The space is too small once the clearance is taken off ({side})"
    return net, None
