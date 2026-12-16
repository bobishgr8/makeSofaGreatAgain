"""Eligibility rules for one item against one case.

Each rule returns checks, and each check carries a verdict:

- eligible: shown (an eligible check with a reason is a note, shown on the card)
- needs_review: waiting for an admin, who has to check something about the
  item itself (and usually ask the donor) before anyone can request it
- ineligible: hidden: the item cannot fill this need, whatever its score

A pairing's verdict is its worst check. The score (scoring.score_match) only
ranks pairings that share a verdict, so a good score can never hide a hard
failure. Pure and import-light, like scoring.py, so it is easy to test.

Every rule runs for every pairing (none stops the others); RULE_ORDER below
only sets the order the reasons are listed in, most important first.

The tunable numbers come from matching_settings (kept out of the repository).
"""

import re
from datetime import date

from .access import (  # noqa: F401  (re-exported: tests and callers use rules.*)
    ASSUMED as LIFT_ASSUMED, BORDERLINE_CM, DISMANTLES, OPENING_CLEARANCE_CM, lift_profile,
    opening_spare, raw_short,
)
from .scoring import CONDITIONS, category_key, item_for_case, need_for, normalise_condition, with_footprint
from . import case_spec as spec
from .matching_settings import SETTINGS as _S
from .validation import NEEDS_REPAIR_KEY

ELIGIBLE = "eligible"
NEEDS_REVIEW = "needs_review"
INELIGIBLE = "ineligible"
ORDER = {ELIGIBLE: 0, NEEDS_REVIEW: 1, INELIGIBLE: 2}

ASK_DONOR = "donor"
ASK_WORKER = "worker"
ASK_ADMIN = "admin"


def check(rule, verdict, reason, ask=None):
    return {"rule": rule, "verdict": verdict, "reason": reason, "ask": ask}


def admin(rule, reason, signoff=False):
    """A question about the item itself that an admin has to clear before any
    social worker can request it. ``signoff``: only the admin's sign-off clears
    it (a reported condition issue); otherwise the admin asks the donor and the
    donor's answer clears it."""
    return {**check(rule, NEEDS_REVIEW, reason, ASK_ADMIN), "signoff": signoff}


def worst(checks):
    verdict = ELIGIBLE
    for item_check in checks:
        if ORDER[item_check["verdict"]] > ORDER[verdict]:
            verdict = item_check["verdict"]
    return verdict


RULES = []


def rule(fn):
    RULES.append(fn)
    return fn


def _details(item):
    return item.get("details") or {}


def _number(value):
    """A positive number, or None (blank, zero, text, a bool)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return value


def _cm(value):
    return f"{value:g} cm"


APPLIANCES = {"fridge", "washing_machine", "standing_fan"}
# Hard to carry up stairs.
LARGE = {"bed", "sofa", "storage", "fridge", "washing_machine"}


# ---------- Rules on answers the donor form already collects ----------


@rule
def working(item, case, need, today):
    """SC-02: an appliance that may not work is a question, not a match."""
    if category_key(item) not in APPLIANCES or need.get("mustWork") is False:
        return None
    answer = _details(item).get("working")
    issues = _details(item).get("issues")
    if answer == "Yes":
        return None
    if answer == "No":
        return check("working", INELIGIBLE, "Donor says it does not work normally")
    if answer == "Yes, with minor issues":
        detail = f": {issues}" if issues else ""
        return check("working", ELIGIBLE, f"Works with minor issues{detail}")
    if answer == "Not sure":
        return admin("working", "Donor is not sure it works. Admin to ask them to test it")
    return admin("working", "Donor has not said whether it works. Admin to ask them to test it")


# The old donor form's stains / odour / mould / pests Yes/No question, by
# category. Today's form asks the condition ticks below of every item instead;
# the question is still read on listings made before.
CONDITION_RISK_QUESTION = {"bed": "stainsMouldBedbugs", "sofa": "stainsOdoursPests"}

# MINOR: noted on the card. REVIEW: an admin signs it off before the item can be
# requested. SOFT_REVIEW: REVIEW on soft furnishings (fabric that holds it),
# MINOR on anything else (a stain on a fridge door wipes off).
MINOR, REVIEW, SOFT_REVIEW = "minor", "review", "soft_review"
SOFT_FURNISHINGS = {"bed", "sofa", "chair"}
# Today's condition ticks (PRD EPIC 1, Annex A 5b), asked of every item, plus
# NO_ISSUES for "None of the above".  key: (form label, short label, severity)
CONDITION_ISSUES = {
    "stains": ("Stains", "stains", SOFT_REVIEW),
    "odours": ("Odours", "odours", SOFT_REVIEW),
    "moulds": ("Moulds", "mould", REVIEW),
    "scratches": ("Scratches", "scratches", MINOR),
    "defects": ("Defects and damages", "defects or damage", MINOR),
    "loose_parts": ("Loose or missing parts", "loose or missing parts", MINOR),
    "unusual_noise": ("Unusual noise", "unusual noise", MINOR),
    "rust": ("Rust", "rust", MINOR),
    "pests": ("Pest issues (now or in the past: bedbugs, cockroaches, termites)", "pests", REVIEW),
}
NO_ISSUES = "none"
# The old form's follow-up types (bed and sofa only), still read on older listings.
LEGACY_CONDITION_ISSUES = {
    "small_stain": ("Small stain or mark (one spot, smaller than a palm)", "small stain or mark", MINOR),
    "fading": ("Fading or discolouration", "fading", MINOR),
    "light_odour": ("Light odour that airs out", "light odour", MINOR),
    "large_stains": ("Large or many stains", "large or many stains", REVIEW),
    "strong_odour": ("Strong or lingering odour (smoke, pets, damp)", "strong odour", REVIEW),
    "bodily_fluids": ("Urine or bodily fluids", "urine or bodily fluids", REVIEW),
    "mould": ("Mould or mildew", "mould", REVIEW),
    "pests": ("Pests now or in the past (bedbugs, cockroaches, termites)", "pests", REVIEW),
}
ALL_CONDITION_ISSUES = {**LEGACY_CONDITION_ISSUES, **CONDITION_ISSUES}


def issue_severity(issue, category):
    severity = ALL_CONDITION_ISSUES[issue][2]
    if severity == SOFT_REVIEW:
        return REVIEW if category in SOFT_FURNISHINGS else MINOR
    return severity
PEST_TREATMENT = {"treated": "treated", "not_treated": "not treated", "not_sure": "treatment not confirmed"}
ISSUE_TEXT_MAX = 300
# The detail keys the follow-up questions are stored under.
ISSUE_TYPES_KEY, ISSUE_TEXT_KEY = "conditionIssues", "conditionIssueText"
TREATMENT_KEY, TREATED_ON_KEY = "pestTreatment", "pestTreatedOn"

RISK_WORDS = re.compile(
    r"\b(bed ?bugs?|mou?ld\w*|mildew|cockroach\w*|pests?|lice|fleas?|termites?|odou?rs?|smells?|urine)\b"
)
# Which ticked types already account for a risk word in the donor's own text:
# "slight smell" under a ticked "light odour" is the issue described, not a new one.
RISK_WORD_TYPES = (
    (re.compile(r"odou?rs?|smells?"), {"light_odour", "strong_odour", "odours"}),
    (re.compile(r"mou?ld\w*|mildew"), {"mould", "moulds"}),
    (re.compile(r"urine"), {"bodily_fluids"}),
    (re.compile(r".*"), {"pests"}),  # bedbugs, cockroaches, pests, lice, fleas, termites
)
NEGATORS = re.compile(r"\b(no|not|never|without|none|nil|free of|free from)\b")
# A negation holds to the end of its clause; "but" or "however" starts a new one.
CLAUSE_BREAK = re.compile(r"[.;!?\n]|\bbut\b|\bhowever\b")


def risk_mentions(text):
    """Risk words in free text that are not negated ("no mould" does not count)."""
    found = []
    for clause in CLAUSE_BREAK.split((text or "").lower()):
        negation = NEGATORS.search(clause)
        for match in RISK_WORDS.finditer(clause):
            if negation and negation.start() < match.start():
                continue
            found.append(match.group(1))
    return found


def _covered(word, types):
    for pattern, covering in RISK_WORD_TYPES:
        if pattern.fullmatch(word):
            return bool(covering & set(types))
    return False


def reported_issue(item):
    """What the donor reported about stains, odours, mould or pests:
    {"answer", "types", "text", "treatment", "treatedOn"}. ``answer`` is ABSENT
    for a listing made before the question existed."""
    details = _details(item)
    question = CONDITION_RISK_QUESTION.get(category_key(item))
    types = details.get(ISSUE_TYPES_KEY)
    answer = asked(details, question) if question else ABSENT
    if answer is ABSENT and isinstance(types, list) and types:
        # Today's form: the ticks are the answer ("none" = None of the above).
        answer = "Yes" if any(t != NO_ISSUES for t in types) else "No"
    return {
        "answer": answer,
        "types": [t for t in types if t in ALL_CONDITION_ISSUES] if isinstance(types, list) else [],
        # Older listings described it in the general issues box or the condition note.
        "text": details.get(ISSUE_TEXT_KEY) or details.get("issues") or item.get("conditionNotes") or "",
        "treatment": details.get(TREATMENT_KEY),
        "treatedOn": details.get(TREATED_ON_KEY),
    }


def issue_summary(report):
    """'small stain or mark: "on one cushion"' for cards and reasons."""
    labels = ", ".join(ALL_CONDITION_ISSUES[t][1] for t in report["types"]) or "issue (type not given)"
    text = f': "{report["text"]}"' if report["text"] else ""
    treatment = ""
    if "pests" in report["types"]:
        treatment = f" ({PEST_TREATMENT.get(report['treatment'], 'treatment not confirmed')}"
        treatment += f" on {report['treatedOn']})" if report["treatment"] == "treated" and report["treatedOn"] else ")"
    return f"{labels}{text}{treatment}"


def condition_review_issues(item):
    """What an admin has to see before the listing can be requested: a list of
    short labels, empty when nothing needs review. The one test used by the
    match rule, admin approval, review_condition and donor edits.
      - every ticked type classed "review"
      - "Yes" without any type ticked (older answers): what it is is unknown
      - risk words in the notes or description, not negated and not already
        covered by a ticked type (a safety net for a wrong tick)"""
    report = reported_issue(item)
    issues = []
    if report["answer"] == "Yes":
        if not report["types"]:
            issues.append("issue reported, type not given")
        category = category_key(item)
        issues += [ALL_CONDITION_ISSUES[t][1] for t in report["types"] if issue_severity(t, category) == REVIEW]
    notes = " . ".join(filter(None, [item.get("conditionNotes"), item.get("description"), _details(item).get("issues"),
                                     _details(item).get(ISSUE_TEXT_KEY)]))
    unexplained = [w for w in risk_mentions(notes) if not _covered(w, report["types"])]
    if unexplained:
        issues.append("notes mention " + ", ".join(dict.fromkeys(unexplained)))
    return list(dict.fromkeys(issues))


def condition_signed_off(item):
    """True when an admin's sign-off covers every issue that needs one now."""
    signed = set((item.get("conditionReview") or {}).get("issues") or [])
    return set(condition_review_issues(item)) <= signed


@rule
def condition_risk(item, case, need, today):
    """SC-05: stains, odour, mould or pests the donor declared."""
    report = reported_issue(item)
    checks = []
    question = CONDITION_RISK_QUESTION.get(category_key(item))
    if question and report["answer"] is ABSENT:
        checks.append(not_checked("condition_risk", "stains / odours / mould / pests question"))
    elif question and report["answer"] not in ("Yes", "No"):
        return admin("condition_risk", "Donor has not said whether there are stains, odours, mould or pests")

    issues = condition_review_issues(item)
    if issues:
        summary = issue_summary(report) if report["answer"] == "Yes" else "; ".join(issues)
        review = item.get("conditionReview") or {}
        if not condition_signed_off(item):
            checks.append(admin(
                "condition_risk", f"Waiting for an admin to review the reported condition: {summary}",
                signoff=True,
            ))
        else:
            checks.append(check(
                "condition_risk", ELIGIBLE,
                f"Reported: {summary}. Admin checked: \"{review.get('note', '')}\"",
            ))
    elif report["answer"] == "Yes":
        checks.append(check("condition_risk", ELIGIBLE, f"Reported: {issue_summary(report)}"))
    return checks or None


@rule
def stairs_access(item, case, need, today):
    """SC-13: no lift at the home is a feasibility question, whatever the distance."""
    if category_key(item) not in LARGE:
        return None
    delivery = case.get("delivery") or {}
    difficulties = delivery.get("difficulties") or []
    notes = {"stairs": "Stairs on the way in", "narrow_corridor": "Narrow corridor on the way in",
             "not_sure": "Not known whether delivery is difficult"}
    hard = [notes[d] for d in difficulties if d in notes]
    result = stairs_lift_check(delivery)
    if hard:
        extra = check("stairs_access", ELIGIBLE, "; ".join(hard) + ". Confirm access and movers")
        return [result, extra] if result else extra
    return result


def stairs_lift_check(delivery):
    lift = delivery.get("hasLift")
    if lift is True:
        return None
    if lift == "not_sure":
        return check("stairs_access", ELIGIBLE, "Not known whether the home has a lift. Confirm access")
    floor = delivery.get("floor")
    if isinstance(floor, int) and not isinstance(floor, bool) and floor <= 1:
        return None
    where = f" (floor {floor}" if floor is not None else " (floor not given"
    flights = delivery.get("stairsFlights")
    where += f", {flights} flights of stairs)" if flights is not None else ")"
    return check("stairs_access", ELIGIBLE, f"No lift at delivery{where}. Confirm stairs access and movers")


@rule
def condition(item, case, need, today):
    """An item that needs repairing before use is a question for the worker."""
    stored = item.get("condition")
    # No level at all is the size / photo rules' business, not a repair question.
    level, implies_repair = normalise_condition(stored) if stored else (None, False)
    repair = asked(_details(item), NEEDS_REPAIR_KEY)
    if repair == "Yes" and level == "like_new":
        return admin("condition",
                     "Listed as like new but the donor says it needs repair. Admin to ask the donor which is right")
    if repair == "Yes" or implies_repair:
        return admin("condition", "Donor says it needs repair before use. Admin to check what is wrong")
    # Today's scale carries "Requires repair" itself; only older listings on the
    # previous scale, with no separate repair answer, are unchecked.
    if repair is ABSENT and stored not in CONDITIONS:
        return not_checked("condition", "needs repair")
    return None


TIGHT_FIT_CM = _S["tight_fit_cm"]
APPROXIMATE_MARGIN_CM = _S["approximate_margin_cm"]


def footprint_margin(item_size, space):
    """The spare cm on the tighter side, in the item's better orientation, or
    None when a width or depth is missing. Negative means it does not fit."""
    width, depth = _number((item_size or {}).get("width")), _number((item_size or {}).get("depth"))
    max_width, max_depth = _number((space or {}).get("width")), _number((space or {}).get("depth"))
    if None in (width, depth, max_width, max_depth):
        return None
    return max(
        min(max_width - width, max_depth - depth),
        min(max_width - depth, max_depth - width),
    )


@rule
def size(item, case, need, today):
    """SC-09, SC-10, SC-14, SC-24: the item against the space it must fit in."""
    if need.get("spaceMeasured") is False:
        return check("size", ELIGIBLE, "The space has not been measured yet. Confirm it fits before delivery")
    space = need.get("maxDimensionsCm") or {}
    if not (_number(space.get("width")) and _number(space.get("depth"))):
        return None  # the case gave no space: nothing to check against
    item_size = item.get("dimensionsCm") or {}
    margin = footprint_margin(item_size, space)
    if margin is None:
        return admin("size", "The item's measurements are missing. Admin to ask the donor to measure it")
    footprint = f"{_cm(item_size['width'])} x {_cm(item_size['depth'])}"
    room = f"{_cm(space['width'])} x {_cm(space['depth'])}"
    if margin < 0:
        return check("size", INELIGIBLE, f"Too big for the space: {footprint} vs {room}")
    height, max_height = _number(item_size.get("height")), _number(space.get("height"))
    if height and max_height and height > max_height:
        return check("size", INELIGIBLE, f"Too tall for the space: {_cm(height)} vs {_cm(max_height)}")
    approximate = item.get("dimensionsApproximate")
    if margin < APPROXIMATE_MARGIN_CM and approximate is True:
        return check("size", ELIGIBLE,
                     f"Tight fit ({margin:g} cm spare) and the measurements are approximate. Confirm measurements")
    if margin < APPROXIMATE_MARGIN_CM and approximate is None:
        # A listing from before the question: the margin is small enough to matter.
        return check("size", ELIGIBLE,
                     f"Tight fit ({margin:g} cm spare) and the donor has not said whether the "
                     "measurements are exact. Confirm measurements")
    if margin <= TIGHT_FIT_CM:
        return check("size", ELIGIBLE, f"Tight fit: {margin:g} cm spare ({footprint} in {room})")
    return None


def evaluate(item, case, today):
    """{"verdict", "checks"} for an item the case could take (same category).

    The case-level exclusions (wrong category, closed case, already matched)
    stay in lifecycle.ineligible_reason: those items are not candidates at all.
    """
    need = need_for(item, case) or {}
    item = item_for_case(item, case)
    checks = []
    for rule in RULES:
        result = rule(item, case, need, today)
        if result is None:
            continue
        checks.extend(result if isinstance(result, list) else [result])
    return {"verdict": worst(checks), "checks": checks}


def item_questions(item):
    """The admin questions about the item itself, whatever the case: what an
    admin can chase before any social worker even looks for it."""
    item = with_footprint(item)
    checks = []
    for fn, need in ((condition_risk, {}), (working, {"mustWork": True}), (condition, {}), (photo, {})):
        result = fn(item, {}, need, None)
        checks += result if isinstance(result, list) else [result] if result else []
    size_given = item.get("dimensionsCm") or {}
    if not (_number(size_given.get("width")) and _number(size_given.get("depth"))):
        checks.append(admin("size", "The item's measurements are missing. Admin to ask the donor to measure it"))
    if category_key(item) == "washing_machine" and APPLIANCE_COVERS.get(item_subtype(item)) is None:
        checks.append(admin("subtype", "The donor has not said which type of washing machine this is"))
    if category_key(item) in ("bed", "table") and offered_parts(item) is None:
        checks.append(admin("components", "The listing does not say what is included"))
    return [c for c in checks if c["verdict"] == NEEDS_REVIEW]


def admin_questions(item, cases, today):
    """Every open admin question on an item: its own (item_questions), plus
    those only some open case raises (an item too big for that case's door and
    nobody knows whether it dismantles; a bed base height a case needs). One
    per rule, item-level first."""
    found = {c["rule"]: c for c in item_questions(item)}
    for case in cases:
        if need_for(item, case) is None:
            continue
        for c in evaluate(item, case, today)["checks"]:
            if c["verdict"] == NEEDS_REVIEW:
                found.setdefault(c["rule"], c)
    return list(found.values())


def blocking(checks):
    """The checks that are not plain eligible notes."""
    return [item_check for item_check in checks if item_check["verdict"] != ELIGIBLE]


# ---------- Rules on the new case and listing fields ----------
#
# Never asked vs not sure: a field that is absent altogether means the record
# was made before the question existed. On the case side the rule is then
# skipped, with a "Not checked" line that does not change the verdict; when the
# case asks and the listing has no answer, the rule decides (hidden or admin).

ABSENT = object()
NOT_CHECKED = "record created before this question existed"


def asked(container, key):
    """The value, None for "asked, left blank", or ABSENT for "never asked"."""
    if not isinstance(container, dict) or key not in container:
        return ABSENT
    return container[key]


def not_checked(rule_name, what):
    return check(rule_name, ELIGIBLE, f"Not checked ({what}): {NOT_CHECKED}")


def _delivery(case):
    return case.get("delivery") or {}


def _collection(item):
    return item.get("collection") or {}


def _parse_number(value):
    """29, 29.5 or "29" -> a number; "Not sure", blank or anything else -> None."""
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return None
    return _number(value)


def _date(value):
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _day(value):
    return f"{value.day} {value.strftime('%b')}"


@rule
def halal(item, case, need, today):
    """SC-08, SC-19: a halal requirement is checked against the donor's answer,
    and halal status is never inferred. Fridges only: the donor form asks no
    one else (PRD EPIC 1, F03)."""
    if category_key(item) != "fridge":
        return None
    required = asked(need, "halalRequired")
    if required is ABSENT:
        return not_checked("halal", "halal requirement")
    if required is not True:
        return None
    answer = _details(item).get("halal")
    if answer == "Halal":
        # F03: the donor's own word, not a certification.
        return check("halal", ELIGIBLE, "Donor says it was only used for halal food (self-reported, not certified)")
    if answer == "Non-halal":
        return check("halal", INELIGIBLE, "The household needs an item only used for halal food; the donor says it is non-halal")
    # Unknown is a question, never an automatic pass or fail (PRD EPIC 5a).
    return admin("halal", "The household needs an item only used for halal food; the donor has not confirmed. "
                          "Admin to ask the donor")


APPLIANCE_COVERS = {
    "front_load": {"washer", "front_load"},
    "top_load": {"washer", "top_load"},
    "dryer": {"dryer"},
    "washer_dryer": {"washer", "dryer", "washer_dryer"},
}
SUBTYPE_LABELS = {
    "washer": "washing machine", "front_load": "front-load washing machine",
    "top_load": "top-load washing machine", "dryer": "dryer", "washer_dryer": "washer-dryer",
    "wardrobe": "wardrobe", "cabinet": "cabinet", "bookshelf": "bookshelf",
    "chest_of_drawers": "chest of drawers", "cupboard": "cupboard", "sideboards": "sideboard",
    "shelving_unit": "shelving unit",
}


def item_subtype(item):
    """The donor's item type as a subtype key: "Front Load" -> "front_load"."""
    text = (item.get("subcategory") or "").strip().lower()
    return re.sub(r"[\s\-/]+", "_", text) or None


def subtype_label(key):
    return SUBTYPE_LABELS.get(key) or (key or "").replace("_", " ")


@rule
def subtype(item, case, need, today):
    """SC-31, SC-32 and EPIC 5a Q02 / Q05: the type the household needs, or one
    of the other types it said it would accept. A bed's type is its parts
    (components); a fan has one type."""
    category = category_key(item)
    if category in ("bed", "standing_fan"):
        return None
    wanted = asked(need, "subtype")
    if wanted is ABSENT:
        return not_checked("subtype", "type needed") if category in ("washing_machine", "storage") else None
    if wanted in (None, "either"):
        return None
    alternatives = asked(need, "alternatives")
    accepted = {wanted, *(alternatives if isinstance(alternatives, list) else [])}
    offered = item_subtype(item)
    wanted_label = subtype_label(wanted)
    if alternatives not in (ABSENT, None) and alternatives:
        wanted_label += " (or " + ", ".join(subtype_label(a) for a in alternatives) + ")"
    if category == "washing_machine":
        covers = APPLIANCE_COVERS.get(offered)
        if covers is None:
            return admin("subtype",
                         f"The household needs a {wanted_label}; the donor has not said which type this is. "
                         "Admin to ask the donor")
        if not covers & accepted:
            return check(
                "subtype", INELIGIBLE,
                f"Wrong appliance type: a {subtype_label(offered)} does not fill a {wanted_label} need",
            )
        return None
    if offered in accepted:
        return None
    offered_label = SUBTYPE_LABELS.get(offered) or item.get("subcategory") or "item of another type"
    known = spec.SUBTYPES.get(category, ())
    if alternatives is ABSENT or spec.OTHERS in (wanted, offered) or offered not in known:
        # An older case (no alternatives question), or a type outside the list.
        return check(
            "subtype", ELIGIBLE,
            f"Not an exact match: a {offered_label} offered for a {wanted_label} request. "
            "Confirm the household would accept it",
        )
    return check("subtype", INELIGIBLE, f"Wrong type: a {offered_label}; the household needs a {wanted_label}")


COMPONENT_LABELS = {"frame": "frame", "mattress": "mattress", "chairs": "chairs"}
BED_INCLUDED = {
    # Today's bed item types (Annex A 2a).
    "Bed frame only": {"frame": 1},
    "Mattress only": {"mattress": 1},
    "Bed frame and mattress": {"frame": 1, "mattress": 1},
    # The old form's "What is included?" answers (details.included).
    "Bed frame": {"frame": 1},
    "Mattress": {"mattress": 1},
    "Both": {"frame": 1, "mattress": 1},
}
_BED_INCLUDED_LOWER = {key.lower(): parts for key, parts in BED_INCLUDED.items()}
# Table types that are a set with chairs (Annex A 7, Table: "If it is a dining set").
DINING_SET = "dining set"
NO_CHAIR_TABLES = {"study desk", "coffee table", "console tables", "side tables"}
CHAIRS_INCLUDED = {"None": 0, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6 or more": 6}


def offered_parts(item):
    """What the listing includes, as {part: count}, or None when not stated."""
    details = _details(item)
    if category_key(item) == "bed":
        answer = details.get("included") or item.get("subcategory") or ""
        return _BED_INCLUDED_LOWER.get(str(answer).strip().lower())
    if category_key(item) == "table":
        comes = details.get("comesWithChairs")
        if comes == "No":
            return {"chairs": 0}
        if comes == "Yes":
            count = _parse_number(details.get("chairsCount"))
            return {"chairs": int(count)} if count is not None else None
        if "chairsIncluded" not in details and (item.get("subcategory") or "").strip().lower() in NO_CHAIR_TABLES:
            return {"chairs": 0}  # a study desk or coffee table: no chairs
        answer = details.get("chairsIncluded")
        if answer in CHAIRS_INCLUDED:
            return {"chairs": CHAIRS_INCLUDED[answer]}
        if answer in (0, "0"):
            return {"chairs": 0}
        count = _parse_number(answer)
        return {"chairs": int(count)} if count is not None else None  # "Not sure" or unanswered
    return {}


def remaining_parts(need, case, item_id=None):
    """The parts the need still asks for, after partial matches already made
    (case.partial, written by lifecycle). ``item_id`` is left out of the count."""
    wanted = dict(need.get("components") or {})
    held = ((case.get("partial") or {}).get(need.get("category")) or {})
    for held_id, parts in held.items():
        if held_id == item_id:
            continue
        for part, count in (parts or {}).items():
            if part in wanted:
                wanted[part] = max(wanted[part] - count, 0)
    return {part: count for part, count in wanted.items() if count > 0}


def _parts_text(parts):
    return " and ".join(
        f"{count} {COMPONENT_LABELS.get(part, part)}" if part == "chairs" else COMPONENT_LABELS.get(part, part)
        for part, count in parts.items()
    )


def covered_parts(item, need, case):
    """(covered, missing) parts for this item, or None when the listing does
    not say what it includes."""
    wanted = remaining_parts(need, case, item.get("id"))
    offered = offered_parts(item)
    if offered is None:
        return None
    covered = {part: min(count, offered.get(part, 0)) for part, count in wanted.items() if offered.get(part, 0)}
    missing = {part: count - covered.get(part, 0) for part, count in wanted.items() if count - covered.get(part, 0) > 0}
    return covered, missing


@rule
def components(item, case, need, today):
    """SC-15, SC-21: a frame without a mattress, a table without the chairs."""
    if category_key(item) not in ("bed", "table"):
        return None
    wanted = asked(need, "components")
    if wanted is ABSENT:
        return not_checked("components", "parts needed")
    if not wanted or not remaining_parts(need, case, item.get("id")):
        return None
    result = covered_parts(item, need, case)
    if result is None:
        return admin(
            "components",
            f"The household needs {_parts_text(remaining_parts(need, case, item.get('id')))}; "
            "the listing does not say what is included. Admin to ask the donor",
        )
    covered, missing = result
    if not missing:
        return None
    if not covered:
        return check("components", INELIGIBLE, f"Does not include {_parts_text(missing)}, which the household needs")
    partial = f"Partial: {_parts_text(covered)} only, {_parts_text(missing)} still needed"
    allowed = need.get("partialAcceptable")
    if allowed == "yes":
        return check("components", ELIGIBLE, partial)
    if allowed == "no":
        return check("components", INELIGIBLE, f"{partial}; the household needs a complete set")
    return check("components", ELIGIBLE, f"{partial}. Check a partial offer is acceptable")


BASE_HEIGHT_TOLERANCE_CM = _S["base_height_tolerance_cm"]


@rule
def base_height(item, case, need, today):
    """SC-04: a transfer height is the base, not the headboard."""
    if category_key(item) != "bed":
        return None
    required = asked(need, "baseHeightCm")
    if required is ABSENT:
        return not_checked("base_height", "bed base height")
    required = _number(required)
    if required is None:
        return None
    measured = _parse_number(_details(item).get("baseHeightCm"))
    if measured is None:
        return admin(
            "base_height",
            f"The household needs a {_cm(required)} bed base; its height is not known. "
            "Admin to ask the donor to measure from the floor to the top of the base",
        )
    if abs(measured - required) > BASE_HEIGHT_TOLERANCE_CM:
        return check(
            "base_height", INELIGIBLE,
            f"Base height {_cm(measured)}; the household needs {_cm(required)} (within {BASE_HEIGHT_TOLERANCE_CM} cm)",
        )
    return None


@rule
def time_window(item, case, need, today):
    """SC-03, SC-17: when the item can be handed over vs when it is needed."""
    deliver_by = asked(_delivery(case), "deliverBy")
    if deliver_by is ABSENT:
        return not_checked("time_window", "date needed by")
    deliver_by = _date(deliver_by)
    if deliver_by is None:
        return None
    # A listing from before the question was listed as available there and then.
    available_from = _collection(item).get("availableFrom", "now")
    if available_from == "not_sure":
        return check(
            "time_window", ELIGIBLE,
            f"Needed by {_day(deliver_by)}; the donor is not sure when it can be released",
        )
    release = _date(available_from) or today
    if release > deliver_by:
        return check(
            "time_window", INELIGIBLE,
            f"Item available {_day(release)}, needed by {_day(deliver_by)}. Ask if the household can wait",
        )
    collect_by = _date(item.get("expectedDeliveryDate"))
    if collect_by and collect_by > deliver_by:
        return check(
            "time_window", ELIGIBLE, f"Delivery date to be confirmed: hand over by {_day(deliver_by)}",
        )
    return None


def _too_big(rule_name, label, short, item, measure):
    """The check for an item clearly too big for an opening."""
    disassembly = _collection(item).get("disassembly")
    if disassembly in DISMANTLES:
        return check(rule_name, ELIGIBLE, f"Larger than the {label}; goes through dismantled")
    if disassembly == "no":
        return check(rule_name, INELIGIBLE,
                     f"Does not fit the {label} (about {short:g} cm too big) and cannot be dismantled")
    return admin(rule_name, f"About {short:g} cm too big for the {label}; the donor has not said whether it "
                            f"can be dismantled. Admin to ask the donor (or {measure})")


def _assumed_miss(rule_name, label, spare, item, measure):
    """The checks for a miss against a door or lift nobody measured."""
    short = raw_short(spare)
    if short <= 0:
        return []
    if short > BORDERLINE_CM:
        return [_too_big(rule_name, label, short, item, measure)]
    if _collection(item).get("disassembly") in DISMANTLES:
        return []
    return [check(rule_name, ELIGIBLE,
                  f"Tight for a {label} (about {short:g} cm too big). "
                  "Ask if it can be dismantled or measure it")]


def _missed(rule_name, place, spare, item):
    """The check for a miss through a measured or stated opening. ``spare``
    includes the clearance."""
    short = -spare - OPENING_CLEARANCE_CM
    if short > BORDERLINE_CM:
        return _too_big(rule_name, place, short, item, "measure the opening again")
    why = f"about {short:g} cm too big for the {place}" if short > 0 else f"no room to spare in the {place}"
    if _collection(item).get("disassembly") in DISMANTLES:
        why += ", but it can be dismantled"
    return check(rule_name, ELIGIBLE, f"Check size, turning and dismantling: {why}")


SINGLE_LEAF_CM = 91.4
DOUBLE_LEAF_CM = 121.9
DOOR_HEIGHT_CM = 213.4
DOOR_THICKNESS_CM = 4.5
DOOR_STOP_CM = 0  # frame-stop allowance: 0 until a real door is measured
DOOR_TYPES = ("single", "double", "unknown", "others")
BLOCK_PROFILES = {}

MEASURED, STATED, BLOCK, ASSUMED = "measured", "stated", "block", "assumed"


def block_key(case):
    return (case.get("location") or {}).get("postalCode")


def door_profile(case):
    """The opening an item has to pass at the family's front door:
    {"width", "height", "ceiling", "source", "label"}, or None when the case
    says the entrance is narrow but gives no width.

    Source, most trusted first: "measured" (narrow entrance with its clear
    width), "stated" (door type, gate or heights given), "block"
    (BLOCK_PROFILES), "assumed" (standard single-leaf HDB door). Only an
    assumed door can never make an item not eligible."""
    delivery = _delivery(case)
    door = delivery.get("door") or {}
    ceiling = _number(door.get("corridorCeilingCm"))

    clear = _number(door.get("clearWidthCm"))
    if clear is not None:
        return {"width": clear, "height": _number(door.get("clearHeightCm")), "ceiling": ceiling,
                "source": MEASURED, "label": f"{_cm(clear)} doorway"}
    if delivery.get("narrowEntrance") is True:
        width = _number(delivery.get("entranceWidthCm"))
        if width is None:
            return None
        return {"width": width, "height": _number(delivery.get("entranceHeightCm")), "ceiling": ceiling,
                "source": MEASURED, "label": f"{_cm(width)} entrance"}

    block = BLOCK_PROFILES.get(block_key(case)) or {}
    door_type = door.get("type") if door.get("type") in ("single", "double") else block.get("type")
    stated = door.get("type") in ("single", "double") or any(
        _number(door.get(key)) for key in ("gateWidthCm", "doorHeightCm", "stepHeightCm")
    )
    if door_type == "double" and door.get("doubleLeafOpens") is True:
        leaf, kind = DOUBLE_LEAF_CM, "double-leaf door, both panels open"
    else:
        leaf = _number(block.get("leafWidthCm")) or SINGLE_LEAF_CM
        kind = "double-leaf door, one panel open" if door_type == "double" else "single-leaf door"
    width = round(leaf - DOOR_THICKNESS_CM - DOOR_STOP_CM, 1)
    gate = _number(door.get("gateWidthCm"))
    if gate is not None and gate < width:
        width, kind = gate, f"{kind}, gate {_cm(gate)}"
    height = (_number(door.get("doorHeightCm")) or _number(block.get("heightCm")) or DOOR_HEIGHT_CM) - (
        _number(door.get("stepHeightCm")) or 0
    )
    source = STATED if stated else BLOCK if block else ASSUMED
    prefix = "standard HDB " if source == ASSUMED else ""
    return {"width": width, "height": height, "ceiling": ceiling, "source": source,
            "label": f"{prefix}{kind} ({_cm(width)} clear)"}


@rule
def door_access(item, case, need, today):
    """SC-01, SC-23: deliveries fail at the door, not in the room."""
    profile = door_profile(case)
    if profile is None:
        return check("door_access", ELIGIBLE,
                     "Narrow entrance, but its width is not given. Measure the entrance clear width")
    assumed = profile["source"] == ASSUMED
    checks = []
    spare = opening_spare(item.get("dimensionsCm"), profile["width"], profile["height"])
    if spare is None:
        if not assumed:
            checks.append(admin(
                "door_access",
                f"Door size given ({profile['label']}), but the item's measurements are missing. "
                "Admin to ask the donor to measure it",
            ))
    elif assumed:
        checks += _assumed_miss("door_access", profile["label"], spare, item,
                                "measure the door (and say if a double door's extra panel opens)")
    elif spare < 0:
        checks.append(_missed("door_access", profile["label"], spare, item))
    elif spare < BORDERLINE_CM:
        checks.append(check(
            "door_access", ELIGIBLE,
            f"Tight through the {profile['label']} ({spare:g} cm spare). Check the measurements",
        ))
    elif profile["height"] is None:
        checks.append(check("door_access", ELIGIBLE, "Entrance width checked; entrance height not given"))

    longest = max((_number((item.get("dimensionsCm") or {}).get(k)) or 0 for k in ("width", "depth", "height")),
                  default=0)
    if profile["ceiling"] and longest + OPENING_CLEARANCE_CM > profile["ceiling"]:
        checks.append(check(
            "door_access", ELIGIBLE,
            f"{_cm(longest)} long and the corridor ceiling is {_cm(profile['ceiling'])}: it cannot be "
            "stood on end to turn into the door. Check the corridor turn",
        ))
    return checks or None


@rule
def lift_access(item, case, need, today):
    """SC-06: the lift at the household's block, by its door width and depth."""
    delivery = _delivery(case)
    if delivery.get("hasLift") is not True:
        return None
    profile = lift_profile(delivery)
    spare = opening_spare(item.get("dimensionsCm"), profile["door"], profile["depth"])
    if profile["source"] == LIFT_ASSUMED:
        if spare is None:
            return None
        return _assumed_miss("lift_access", profile["label"], spare, item,
                             "measure the lift door and depth") or None
    if spare is None:
        return admin("lift_access",
                     "Lift size given, but the item's measurements are missing. Admin to ask the donor to measure it")
    if spare < 0:
        return _missed("lift_access", profile["label"], spare, item)
    sides = sorted(s for s in (_number((item.get("dimensionsCm") or {}).get(k)) for k in ("width", "depth", "height")) if s)
    if profile["depth"] is None and sides[1] + OPENING_CLEARANCE_CM > profile["door"]:
        return check(
            "lift_access", ELIGIBLE,
            f"Only fits the {profile['label']} on its side and the lift depth is not given. "
            "Check size, turning and dismantling",
        )
    return None


PREFERENCE_PENALTY = _S["preference_penalty"]
ENVIRONMENT = (
    ("pet_free", "petFree", "petHousehold", "pet", "pet-free"),
    ("smoke_free", "smokeFree", "smokingHousehold", "smoking", "smoke-free"),
)


def environment_answer(item, key):
    """"yes", "no" or None (not stated). Old tick boxes: True was a yes; False
    was never an answer (the box was simply left unticked)."""
    value = (item.get("safety") or {}).get(key)
    if value in ("yes", True):
        return "yes"
    if value == "no":
        return "no"
    return None


def _environment_rule(rule_name, case_key, item_key, noun, wanted):
    def evaluate_environment(item, case, need, today):
        setting = asked(case.get("household") or {}, case_key)
        if setting is ABSENT:
            return not_checked(rule_name, f"{wanted} home")
        if setting in (None, "not_needed", "not_sure"):
            return None
        answer = environment_answer(item, item_key)
        if setting == "required":
            if answer == "yes":
                return check(rule_name, INELIGIBLE, f"Family requires a {wanted} home")
            if answer is None:
                # Unknown needs review, not a false pass or a rejection (PRD EPIC 5a).
                return admin(rule_name, f"Family requires a {wanted} home; the donor has not said. "
                                        "Admin to ask the donor")
            return None
        # preferred
        if answer == "yes":
            note = f"From a {noun} household (the family prefers {wanted})"
        elif answer is None:
            note = f"Household environment not stated (the family prefers {wanted})"
        else:
            return None
        return {**check(rule_name, ELIGIBLE, note), "rankPenalty": PREFERENCE_PENALTY}

    evaluate_environment.__name__ = rule_name
    return evaluate_environment


for _rule_name, _case_key, _item_key, _noun, _wanted in ENVIRONMENT:
    rule(_environment_rule(_rule_name, _case_key, _item_key, _noun, _wanted))


def rank_penalty(checks):
    return sum(c.get("rankPenalty", 0) for c in checks)


# ---------- Rules on the EPIC 5a request form ----------


def _offered_count(item):
    """How many the listing offers: chairs count, else the item quantity."""
    if category_key(item) == "chair":
        count = _parse_number(_details(item).get("numberOfChairs"))
        if count:
            return int(count)
    return int(_parse_number(item.get("quantity")) or 1)


@rule
def quantity(item, case, need, today):
    """Q04: how many the household needs (a dining table's chairs are parts)."""
    wanted = _number(need.get("quantity"))
    if not wanted or wanted <= 1 or category_key(item) == "table":
        return None
    offered = _offered_count(item)
    if offered >= wanted:
        return None
    partial = f"Partial: {offered} offered, the household needs {int(wanted)}"
    if need.get("partialAcceptable") == "no":
        return check("quantity", INELIGIBLE, f"{partial}; the household needs them all")
    return check("quantity", ELIGIBLE, f"{partial}. Check a partial offer is acceptable")


def _within(value, wanted, unit):
    low, high = wanted.get("min"), wanted.get("max")
    if low and value < low:
        return f"{value:g} {unit}, smaller than the {low:g}{f'-{high:g}' if high else '+'} {unit} the household asked for"
    if high and value > high:
        return f"{value:g} {unit}, larger than the {f'{low:g}-' if low else 'up to '}{high:g} {unit} the household asked for"
    return None


@rule
def capacity(item, case, need, today):
    """L02 / F01: the load or fridge size the household asked for. A preference:
    outside the range ranks lower, it does not hide the item."""
    category = category_key(item)
    key, detail, unit = {"washing_machine": ("loadKg", "capacityKg", "kg"),
                         "fridge": ("litres", "capacityLitres", "litres")}.get(category, (None, None, None))
    wanted = need.get(key) if key else None
    if not isinstance(wanted, dict):
        return None
    value = _parse_number(_details(item).get(detail))
    if value is None:
        return check("capacity", ELIGIBLE, f"Capacity not given by the donor. Confirm it suits the household")
    outside = _within(value, wanted, unit)
    if outside:
        return {**check("capacity", ELIGIBLE, f"Capacity {outside}"), "rankPenalty": PREFERENCE_PENALTY}
    return None


def _seats_offered(item):
    details = _details(item)
    text = str(details.get("seats") or details.get("persons") or "")
    if text.lower().startswith("more than"):
        return 11
    match = re.match(r"\s*(\d+)", text)
    return int(match.group(1)) if match else None


@rule
def seats(item, case, need, today):
    """S01: the household's minimum seats (sofa, settee, bench, dining table)."""
    wanted = _number(need.get("seatsMin"))
    if not wanted or category_key(item) not in ("sofa", "table"):
        return None
    offered = _seats_offered(item)
    if offered is None:
        return check("seats", ELIGIBLE, f"The household needs seats for {int(wanted)}; the donor has not said how many")
    if offered < wanted:
        return check("seats", INELIGIBLE, f"Seats {offered}; the household needs at least {int(wanted)}")
    return None


def _mattress_size(item):
    return spec.DONOR_MATTRESS.get(str(_details(item).get("mattressSize") or "").strip())


def _same_size(size_key, measured):
    width, length = spec.MATTRESS_CM[size_key]
    tolerance = spec.MATTRESS_TOLERANCE_CM
    return (abs(width - (measured.get("width") or width)) <= tolerance
            and abs(length - (measured.get("length") or length)) <= tolerance)


@rule
def bed_size(item, case, need, today):
    """B01 / B02 / S04: the bed or mattress size, a frame that takes the
    household's mattress (or a mattress for its frame), and how many sleep on it."""
    if category_key(item) != "bed":
        return None
    wanted, custom, existing = need.get("bedSize"), need.get("bedSizeCm"), need.get("existingSizeCm")
    sleepers = _number(need.get("sleepers"))
    if wanted in (None, "not_sure") and not existing and not sleepers:
        return None
    offered = _mattress_size(item)
    if offered is None:
        return admin("bed_size", "The bed's size is not known. Admin to ask the donor")
    label = offered.replace("_", " ")
    if wanted in spec.MATTRESS_CM and wanted != offered:
        return check("bed_size", INELIGIBLE, f"{label.capitalize()} size; the household needs {wanted.replace('_', ' ')}")
    if wanted == "custom" and isinstance(custom, dict) and not _same_size(offered, custom):
        return check("bed_size", INELIGIBLE, f"{label.capitalize()} size does not match the custom size needed")
    if isinstance(existing, dict) and existing and not _same_size(offered, existing):
        what = "mattress" if need.get("subtype") == "bed_frame_only" else "frame"
        return check("bed_size", INELIGIBLE,
                     f"{label.capitalize()} size does not fit the household's {what} "
                     f"({_cm(existing.get('width', 0))} x {_cm(existing.get('length', 0))})")
    if sleepers and spec.SLEEPS[offered] < sleepers:
        return check("bed_size", INELIGIBLE, f"A {label} bed sleeps {spec.SLEEPS[offered]}; {int(sleepers)} need to sleep on it")
    return None


@rule
def opening(item, case, need, today):
    """ST01: how the storage opens (hinged, sliding, drawers, open)."""
    wanted = need.get("opening")
    if category_key(item) != "storage" or wanted in (None, "any"):
        return None
    offered = spec.STORAGE_OPENING.get(item_subtype(item))
    if offered is None:
        return check("opening", ELIGIBLE, f"The household needs {wanted} doors or drawers. Confirm how it opens")
    if offered != wanted:
        return check("opening", INELIGIBLE, f"Opens with {offered}; the household needs {wanted}")
    return None


# Room needed in front to open or use the item (cm), by category: washer and
# fridge doors swing out; storage doors and drawers come forward.
OPENING_ROOM_CM = {"washing_machine": 50, "fridge": 60, "storage": 50}


@rule
def operating_space(item, case, need, today):
    """Z02: fits closed but there is no room to open it."""
    room = need.get("roomToOpen")
    if room == "no":
        return check("operating_space", ELIGIBLE,
                     "Fits closed, but there may not be room to open or use it. Check the door or drawer direction")
    needed = OPENING_ROOM_CM.get(category_key(item))
    given = _number(need.get("roomToOpenCm"))
    if needed and given and given < needed:
        return check("operating_space", ELIGIBLE,
                     f"Only {_cm(given)} in front to open it; about {_cm(needed)} is usual. Check before delivery")
    return None


@rule
def utilities(item, case, need, today):
    """L03 / L04 / L05: power socket, water and drainage, dryer venting."""
    problems = []
    for key, label in (("powerSocket", "power socket"), ("waterInlet", "water supply"),
                       ("drainage", "drainage point"), ("dryerVentReady", "ventilation or drainage for the dryer")):
        answer = need.get(key)
        if answer == "no":
            problems.append(f"no {label}")
        elif answer == "not_sure":
            problems.append(f"{label} not confirmed")
    if not problems:
        return None
    return check("utilities", ELIGIBLE, "Where it will go: " + ", ".join(problems) + ". Arrange before installing")


@rule
def other_requirement(item, case, need, today):
    """Q06: anything else essential, in the worker's words."""
    text = need.get("otherRequirement")
    if not text:
        return None
    return check("other_requirement", ELIGIBLE, f"The household also needs: \"{text}\". Check this item meets it")


@rule
def photo(item, case, need, today):
    """SC-27: the admin said at approval that the photo does not show the item
    type listed. Flag it; the category is never changed automatically.
    Listings approved before the photo check have no answer and are not flagged."""
    if item.get("photoCheck") != "mismatch":
        return None
    return admin("photo", "The photo may not show the item listed. Admin to confirm the item type with the donor")


# The order the rules run in, and so the order a card lists its reasons: most
# important first (the table at the top of this file). The one place the order
# is set; tests/test_rules.py checks every rule is listed here.
RULE_ORDER = (
    # 1. Safety and health
    "condition_risk", "working", "pet_free", "smoke_free", "halal",
    # 2. Physical access
    "size", "door_access", "lift_access", "stairs_access", "base_height", "operating_space",
    # 3. Fitness for the need
    "subtype", "bed_size", "seats", "opening", "components", "quantity", "capacity", "condition",
    "utilities", "other_requirement",
    # 4. Timing
    "time_window",
    # 5. Data trust
    "photo",
)
RULES.sort(key=lambda fn: RULE_ORDER.index(fn.__name__))


# ---------- Clarification requests (SC-19) ----------
#
# For a needs_review check that asks the donor, the question the donor is sent
# and, where the answer is one of the listing's details, which detail answers
# it (the donor's page shows an answer box for those).

DONOR_QUESTIONS = {
    "halal": "Has this item only been used for halal food?",
    "working": "Is it working normally? If you can, please test it.",
    "base_height": "How high is the bed base, from the floor to the top of the base (in cm)?",
    "condition_risk": "Are there any stains, strong odours, mould or pests (including any history of bedbugs)?",
    "size": "Could you measure the item (width, depth and height, in cm)?",
    "time_window": "From what date can the item be handed over?",
    "subtype": "Which type is it exactly?",
    "pet_free": "Has the item been in a home with pets?",
    "smoke_free": "Has the item been in a home where people smoke?",
    "photo": "Could you add a photo that shows the whole item?",
    "door_access": "Could you measure the item (width, depth and height, in cm), and can it be dismantled?",
    "lift_access": "Could you measure the item (width, depth and height, in cm), and can it be dismantled?",
    "condition": "What needs repairing, and is it still usable as it is?",
    "bed_size": "What size is the mattress or bed: single, super single, queen or king?",
}
COMPONENT_QUESTIONS = {
    "bed": ("included", "What is included: the bed frame, the mattress or both?", ["Bed frame", "Mattress", "Both"]),
    "table": ("chairsIncluded", "How many chairs come with it?", list(CHAIRS_INCLUDED) + ["Not sure"]),
}
DETAIL_ANSWERS = {
    "halal": ("halal", ["Halal", "Non-halal", "Not sure"]),
    "working": ("working", ["Yes", "Yes, with minor issues", "No", "Not sure"]),
    "base_height": ("baseHeightCm", None),  # a number in cm
    "bed_size": ("mattressSize", ["Single", "Super Single", "Queen", "King"]),
}


def clarification(item, rule_name):
    """{"question", "field", "options"} for asking the donor about this rule.
    ``field`` is the details key that answers it, or None (answered another way)."""
    category = category_key(item)
    if rule_name == "components" and category in COMPONENT_QUESTIONS:
        field, question, options = COMPONENT_QUESTIONS[category]
        return {"question": question, "field": field, "options": options}
    if rule_name == "condition_risk" and category in CONDITION_RISK_QUESTION:
        return {"question": DONOR_QUESTIONS[rule_name], "field": CONDITION_RISK_QUESTION[category],
                "options": ["No", "Yes"]}
    field, options = DETAIL_ANSWERS.get(rule_name, (None, None))
    return {"question": DONOR_QUESTIONS.get(rule_name, "Could you tell us more about this item?"),
            "field": field, "options": options}
