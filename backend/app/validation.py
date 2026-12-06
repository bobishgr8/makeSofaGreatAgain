import re
from datetime import date, datetime, timedelta, timezone

from flask import abort

from .categories import CATEGORY_LABELS
from .scoring import CONDITIONS

# Singapore has been UTC+8 with no daylight saving since 1982. A fixed offset
# avoids needing the tz database, which Windows Python doesn't ship.
SINGAPORE = timezone(timedelta(hours=8), "SGT")


def require_fields(data, fields):
    missing = [field for field in fields if data.get(field) in (None, "", [])]
    if missing:
        abort(400, description=f"Missing required fields: {', '.join(missing)}")


def public_patch(data, allowed):
    return {key: value for key, value in data.items() if key in allowed}


def today_sgt():
    """Today's date in Singapore, which is what donors mean by 'today'."""
    return datetime.now(SINGAPORE).date()


def clean_text(value, max_len):
    """Trim a free-text field. Returns None when blank, raises ValueError when invalid."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("must be text")
    text = value.strip()
    if len(text) > max_len:
        raise ValueError(f"must be {max_len} characters or fewer")
    return text or None


def parse_delivery_date(value, today: date, min_days: int = 0):
    """Validate a YYYY-MM-DD date at least ``min_days`` after today. Returns the ISO string."""
    if not isinstance(value, str):
        raise ValueError("Expected delivery date is required")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("Expected delivery date must be YYYY-MM-DD") from None
    if parsed < today:
        raise ValueError("Expected delivery date cannot be in the past")
    if (parsed - today).days < min_days:
        raise ValueError(f"Expected delivery date must be at least {min_days} days from today")
    return parsed.isoformat()


POSTAL_CODE_PATTERN = re.compile(r"\d{6}")


def clean_postal_code(value):
    """A Singapore postal code: six digits, spaces allowed. Raises ValueError."""
    digits = re.sub(r"\s", "", value) if isinstance(value, str) else ""
    if not POSTAL_CODE_PATTERN.fullmatch(digits):
        raise ValueError("Postal code must be 6 digits")
    return digits


# ---------- Furniture listing bounds ----------
# Mirrors the limits enforced client-side in FurnitureForm.tsx. The client can
# always be bypassed by calling the API directly, so these are the real limits.
# Blank values ("", None, a 0 dimension) count as "not given": the admin can turn
# form fields off (platformConfig/formFields), and the form still sends them.

MIN_QUANTITY = 1
MAX_QUANTITY = 20

MIN_DIMENSION_CM = 1
MAX_DIMENSION_CM = 500

MIN_FLOOR = 0
MAX_FLOOR = 150

MIN_TITLE_LENGTH = 3
MAX_TITLE_LENGTH = 120

MAX_SUBCATEGORY_LENGTH = 80
# PRD EPIC 1 Annex A 2c/2d: brand and model number, 30 characters each.
MAX_BRAND_LENGTH = 30
MAX_DESCRIPTION_LENGTH = 1000
MAX_USAGE_YEARS = 50
MAX_DETAILS = 30
MAX_DETAIL_LIST = 12
MAX_DETAIL_KEY_LENGTH = 40
MAX_DETAIL_VALUE_LENGTH = 500

MIN_CONDITION_NOTES_LENGTH = 5
MAX_CONDITION_NOTES_LENGTH = 800

# Annex A 6: at least 5 photos, at most 8.
MIN_PHOTOS = 5
MAX_PHOTOS = 8
# Annex A 2c: brand is required for the appliances.
BRAND_REQUIRED = {"washing_machine", "fridge", "standing_fan"}

# Today's five levels (scoring.CONDITIONS). A value from an older listing is
# never sent back unchanged (the edit page sends only what changed), so it
# stays on the listing and is mapped when read (scoring.normalise_condition).
ALLOWED_CONDITIONS = set(CONDITIONS)
# "Does it need any repair before use?" (details.needsRepair): asked by the old
# form; today's condition scale has "Requires repair" itself. Still read.
NEEDS_REPAIR_KEY = "needsRepair"
YES_NO = ("Yes", "No")
ALLOWED_FITS_IN_LIFT = {"yes", "no", "not_sure"}
ALLOWED_DISASSEMBLY = {"not_sure", "already", "yes", "no"}
ALLOWED_DELIVERY_AREA = {"network", "local", "maybe", "no"}
ALLOWED_DEADLINE_TYPE = {"flexible", "specific"}
# "Has this item been in a home with pets / smoking?" Required Yes/No on the
# form; absent on listings from before (old tick boxes stored true/false).
ALLOWED_ENVIRONMENT = {"yes", "no"}
AVAILABLE_FROM_WORDS = {"now", "not_sure"}


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_int_range(value, label, minimum, maximum, errors):
    if not _is_number(value) or value != int(value):
        errors.append(f"{label} must be a whole number")
        return
    if value < minimum or value > maximum:
        errors.append(f"{label} must be between {minimum} and {maximum}")


def _check_text_length(value, label, minimum, maximum, errors, required=True):
    if value in (None, ""):
        if required:
            errors.append(f"{label} is required")
        return
    if not isinstance(value, str):
        errors.append(f"{label} must be text")
        return
    length = len(value.strip())
    if length < minimum:
        errors.append(f"{label} must be at least {minimum} characters")
    if length > maximum:
        errors.append(f"{label} must be at most {maximum} characters")


def _check_choice(value, label, allowed, errors):
    if value not in (None, "") and value not in allowed:
        errors.append(f"{label} must be one of {', '.join(sorted(allowed))}")


def _check_details(details, errors):
    """The answers to the per-category questions (frontend/src/common/donationSpec.ts):
    a small flat object of short text, numbers or yes/no values."""
    if details is None:
        return
    if not isinstance(details, dict):
        errors.append("Details must be an object")
        return
    if len(details) > MAX_DETAILS:
        errors.append(f"Details can have at most {MAX_DETAILS} answers")
    for key, value in details.items():
        if not isinstance(key, str) or not key or len(key) > MAX_DETAIL_KEY_LENGTH:
            errors.append("Details have an invalid question")
            return
        if isinstance(value, str):
            if len(value) > MAX_DETAIL_VALUE_LENGTH:
                errors.append(f"Details must be at most {MAX_DETAIL_VALUE_LENGTH} characters each")
                return
        elif isinstance(value, list):
            # A tick-all-that-apply answer: a few short keys (the condition issue types).
            if len(value) > MAX_DETAIL_LIST or not all(
                isinstance(entry, str) and 0 < len(entry) <= MAX_DETAIL_KEY_LENGTH for entry in value
            ):
                errors.append("Details lists must be a few short choices")
                return
        elif not (isinstance(value, (int, float, bool)) or value is None):
            errors.append("Details must be text, numbers or yes/no")
            return


def condition_issue_errors(category, details, creating=False, remarks=None):
    """The condition ticks (Annex A 5b) and their follow-ups.

    Today's form asks every item for a tick list (details.conditionIssues): the
    issue types, or ["none"] for None of the above. Any tick needs the remarks
    (Annex A 5c, the item's conditionNotes) and, for pests, the treatment.
    Older bed / sofa listings answered a Yes/No question first
    (rules.CONDITION_RISK_QUESTION); those answers are still checked on edit."""
    from .rules import (
        ALL_CONDITION_ISSUES, CONDITION_ISSUES, CONDITION_RISK_QUESTION, ISSUE_TEXT_KEY,
        ISSUE_TEXT_MAX, ISSUE_TYPES_KEY, NO_ISSUES, PEST_TREATMENT, TREATED_ON_KEY, TREATMENT_KEY,
    )

    details = details if isinstance(details, dict) else {}
    errors = []
    types = details.get(ISSUE_TYPES_KEY)
    question = CONDITION_RISK_QUESTION.get((category or "").lower())
    legacy = bool(question) and question in details

    if legacy:
        answer = details.get(question)
        if answer not in ("Yes", "No"):
            errors.append("Tell us whether there are any stains, odours, mould or pests")
        if answer != "Yes":
            return errors
        if not isinstance(types, list) or not types or any(t not in ALL_CONDITION_ISSUES for t in types):
            errors.append("Choose what kind of issue it is")
        text = details.get(ISSUE_TEXT_KEY)
        if not isinstance(text, str) or not text.strip() or len(text) > ISSUE_TEXT_MAX:
            errors.append(f"Describe the issue in up to {ISSUE_TEXT_MAX} characters")
    else:
        if types is None and not creating:
            return errors
        if not isinstance(types, list) or not types:
            errors.append("Tick any condition issues, or None of the above")
            return errors
        if any(t != NO_ISSUES and t not in CONDITION_ISSUES for t in types):
            errors.append("Choose condition issues from the list")
        if NO_ISSUES in types and len(types) > 1:
            errors.append("None of the above cannot be ticked with an issue")
        if any(t != NO_ISSUES for t in types) and remarks is not None:
            if not isinstance(remarks, str) or len(remarks.strip()) < MIN_CONDITION_NOTES_LENGTH:
                errors.append("Tell us more about the condition issues you ticked")

    if isinstance(types, list) and "pests" in types:
        treatment = details.get(TREATMENT_KEY)
        if treatment not in PEST_TREATMENT:
            errors.append("Say whether the pests were treated")
        elif treatment == "treated":
            try:
                treated_on = date.fromisoformat(str(details.get(TREATED_ON_KEY)))
            except ValueError:
                treated_on = None
            if treated_on is None or treated_on > today_sgt():
                errors.append("Give the date the pests were treated")
    return errors


def validate_furniture(item: dict, creating: bool = False) -> list:
    """Sanity-checks a furniture payload. Returns a list of human-readable
    errors; an empty list means the payload is valid. Only checks fields
    that are present, so it works for both full creates and partial patches.
    """
    errors: list = []

    if "title" in item:
        _check_text_length(item.get("title"), "Title", MIN_TITLE_LENGTH, MAX_TITLE_LENGTH, errors)
    _check_text_length(
        item.get("subcategory"), "Subcategory", 0, MAX_SUBCATEGORY_LENGTH, errors, required=False
    )
    _check_text_length(
        item.get("conditionNotes"),
        "Condition notes",
        MIN_CONDITION_NOTES_LENGTH,
        MAX_CONDITION_NOTES_LENGTH,
        errors,
        required=False,
    )

    _check_text_length(item.get("brand"), "Brand", 0, MAX_BRAND_LENGTH, errors, required=False)
    _check_text_length(
        item.get("modelNumber"), "Model number", 0, MAX_BRAND_LENGTH, errors, required=False
    )
    _check_text_length(
        item.get("description"), "Item description", 0, MAX_DESCRIPTION_LENGTH, errors,
        required=creating,
    )
    if creating and item.get("category") in BRAND_REQUIRED and not (item.get("brand") or "").strip():
        errors.append("Brand is required for this item")
    categories = item.get("categories")
    if categories is not None:
        if (not isinstance(categories, list) or not categories or len(categories) > 4
                or not all(isinstance(c, str) and c in CATEGORY_LABELS and c != "other" for c in categories)):
            errors.append("Categories must be a list of up to 4 categories we collect")
        elif item.get("category") not in (None, "") and item.get("category") != categories[0]:
            errors.append("The first category must be the item's main category")
    usage = item.get("usage")
    if usage is not None:
        if not isinstance(usage, dict):
            errors.append("Usage period must be an object")
        else:
            _check_int_range(usage.get("years", 0), "Years used", 0, MAX_USAGE_YEARS, errors)
            _check_int_range(usage.get("months", 0), "Months used", 0, 11, errors)
    elif creating:
        errors.append("Tell us how long the item has been used")
    _check_details(item.get("details"), errors)
    # Without the category (an edit sends only what changed), lifecycle.plan_edit
    # checks the answers against the stored item's category instead.
    if (creating or "details" in item) and item.get("category"):
        remarks = item.get("conditionNotes", "") if creating or "conditionNotes" in item else None
        errors += condition_issue_errors(item.get("category"), item.get("details"), creating, remarks)
    repair = (item.get("details") or {}).get(NEEDS_REPAIR_KEY) if isinstance(item.get("details"), dict) else None
    if repair is not None and repair not in YES_NO:
        errors.append("Tell us whether it needs any repair before use")

    _check_choice(item.get("condition"), "Condition", ALLOWED_CONDITIONS, errors)

    if "quantity" in item:
        _check_int_range(item.get("quantity"), "Quantity", MIN_QUANTITY, MAX_QUANTITY, errors)

    dimensions = item.get("dimensionsCm")
    if dimensions is not None:
        if not isinstance(dimensions, dict):
            errors.append("Dimensions must be an object")
        else:
            for axis in ("width", "length", "depth", "height"):
                if dimensions.get(axis) not in (None, "", 0):
                    _check_int_range(
                        dimensions.get(axis),
                        f"Dimension ({axis})",
                        MIN_DIMENSION_CM,
                        MAX_DIMENSION_CM,
                        errors,
                    )

    approximate = item.get("dimensionsApproximate")
    if approximate is not None and not isinstance(approximate, bool):
        errors.append("Dimensions approximate must be true or false")

    safety = item.get("safety")
    if safety is not None:
        if not isinstance(safety, dict):
            errors.append("Safety answers must be an object")
        else:
            _check_choice(safety.get("petHousehold"), "Pet household", ALLOWED_ENVIRONMENT, errors)
            _check_choice(safety.get("smokingHousehold"), "Smoking household", ALLOWED_ENVIRONMENT, errors)

    photos = item.get("photos")
    if creating and photos is None:
        errors.append(f"Add at least {MIN_PHOTOS} photos")
    elif photos is not None:
        if not isinstance(photos, list):
            errors.append("Photos must be a list")
        elif len(photos) > MAX_PHOTOS:
            errors.append(f"You can add up to {MAX_PHOTOS} photos")
        elif creating and len(photos) < MIN_PHOTOS:
            errors.append(f"Add at least {MIN_PHOTOS} photos")

    collection = item.get("collection")
    if collection is not None:
        if not isinstance(collection, dict):
            errors.append("Collection details must be an object")
        else:
            if collection.get("floor") not in (None, ""):
                _check_int_range(collection.get("floor"), "Floor", MIN_FLOOR, MAX_FLOOR, errors)
            _check_choice(collection.get("fitsInLift"), "Fits in lift", ALLOWED_FITS_IN_LIFT, errors)
            _check_choice(collection.get("disassembly"), "Disassembly", ALLOWED_DISASSEMBLY, errors)
            _check_choice(
                collection.get("deliveryArea"), "Delivery area", ALLOWED_DELIVERY_AREA, errors
            )
            _check_choice(
                collection.get("deadlineType"), "Deadline type", ALLOWED_DEADLINE_TYPE, errors
            )
            available_from = collection.get("availableFrom")
            if available_from not in (None, "") and available_from not in AVAILABLE_FROM_WORDS:
                try:
                    date.fromisoformat(available_from)
                except (TypeError, ValueError):
                    errors.append("Available from must be now, not sure or a date (YYYY-MM-DD)")

    return errors


# ---------- Donor profile bounds ----------

MAX_DISPLAY_NAME_LENGTH = 80

PHONE_PATTERN = re.compile(r"^\+?[0-9()\-\s]{7,20}$")


def validate_donor_profile(data: dict) -> list:
    """Sanity-checks a donor profile payload. Same empty-list-means-valid
    convention as validate_furniture.
    """
    errors: list = []

    _check_text_length(
        data.get("displayName"), "Contact name", 1, MAX_DISPLAY_NAME_LENGTH, errors, required=False
    )

    phone = data.get("phone")
    if phone not in (None, ""):
        if not isinstance(phone, str) or not PHONE_PATTERN.match(phone.strip()):
            errors.append("WhatsApp number is not a valid phone number")

    # The default pick-up address (PRD: "optional pick up address").
    _check_text_length(data.get("address"), "Pick-up address", 0, 200, errors, required=False)

    consent = data.get("consent")
    if consent is not None and (
        not isinstance(consent, dict)
        or not isinstance(consent.get("contactAllowed", False), bool)
    ):
        errors.append("Consent must say whether we may contact you")

    return errors
