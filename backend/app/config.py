from flask import Blueprint, current_app, jsonify, request

from .auth import require_auth
from .categories import CATEGORY_LABELS, CATEGORY_SYNONYMS, category_for  # noqa: F401
from .firebase import get_db
from .rules import CONDITION_ISSUES, ISSUE_TEXT_MAX
from .scoring import CONDITIONS

config_bp = Blueprint("config", __name__, url_prefix="/api/config")

FORM_FIELD_KEYS = {
    "category",
    "subcategory",
    "title",
    "condition",
    "conditionNotes",
    "quantity",
    "widthCm",
    "depthCm",
    "heightCm",
    "neighbourhood",
    "floor",
    "hasLift",
    "fitsInLift",
    "disassembly",
    "delivery",
    "deadlineType",
    "collectionDeadline",
    "availability",
    "contactName",
    "whatsapp",
    "safeToUse",
    "offeredFree",
    "petHousehold",
    "smokingHousehold",
    "contactConsent",
    "photos",
}

FORM_FIELDS_DOC = ("platformConfig", "formFields")

# Each one needs a centre in scoring.NEIGHBOURHOOD_CENTROIDS.
NEIGHBOURHOODS = [
    "Ang Mo Kio",
    "Bedok",
    "Bishan",
    "Bukit Batok",
    "Bukit Merah",
    "Bukit Panjang",
    "Bukit Timah",
    "Choa Chu Kang",
    "Clementi",
    "Geylang",
    "Hougang",
    "Jurong East",
    "Jurong West",
    "Kallang",
    "Marine Parade",
    "Pasir Ris",
    "Punggol",
    "Queenstown",
    "Sembawang",
    "Sengkang",
    "Serangoon",
    "Tampines",
    "Toa Payoh",
    "Woodlands",
    "Yishun",
]

# Indicative only: we do not call the providers' APIs, and the ranges exclude
# manpower (carrying, dismantling).
LOGISTICS_ESTIMATES = [
    {"provider": "Ninja Van", "priceRange": "S$38 – S$50", "timing": "1–3 working days"},
    {"provider": "Lalamove", "priceRange": "S$45 – S$60", "timing": "Same day / Next day"},
    {"provider": "GoGoVan", "priceRange": "S$50 – S$70", "timing": "1–3 working days"},
]


def default_form_fields():
    return {key: True for key in FORM_FIELD_KEYS}


def get_form_fields():
    """Platform-wide donor form field visibility, admin-writable.

    Stored server-side (not in a per-browser preference) since it is meant
    to apply to every donor filling in the form, not just the admin who set it.
    """
    collection, document = FORM_FIELDS_DOC
    snapshot = get_db().collection(collection).document(document).get()
    stored = snapshot.to_dict() or {}
    fields = default_form_fields()
    fields.update({key: value for key, value in stored.items() if key in FORM_FIELD_KEYS})
    return fields


@config_bp.get("")
def get_config():
    # Server-authoritative UI configuration and sensible defaults.
    category_labels = CATEGORY_LABELS

    initial_draft = {
        "categories": [],
        "subcategories": {},
        "subcategoryOther": {},
        "description": "",
        "brand": "",
        "modelNumber": "",
        "details": {},
        "condition": "",
        "conditionNotes": "",
        "usageYears": "",
        "usageMonths": "",
        "quantity": 1,
        "widthCm": "",
        "lengthCm": "",
        "depthCm": "",
        "heightCm": "",
        "neighbourhood": "",
        "pickupAddress": "",
        "postalCode": "",
        "expectedDeliveryDate": "",
        "floor": "",
        "hasLift": "",
        "fitsInLift": "",
        "disassembly": "",
        "delivery": "",
        "deadlineType": "flexible",
        "collectionDeadline": "",
        "availability": [],
        "contactName": "",
        "whatsapp": "",
        "safeToUse": False,
        "offeredFree": False,
        # "yes" / "no"; blank until the donor answers (never a default "no").
        "petHousehold": "",
        "smokingHousehold": "",
        "dimensionsApproximate": "",
        "availableFrom": "now",
        "availableFromDate": "",
        "contactConsent": False,
        "deliveryCostAcknowledged": False,
    }

    return jsonify({
        "categoryLabels": category_labels,
        "neighbourhoods": NEIGHBOURHOODS,
        "initialDraft": initial_draft,
        "formFields": get_form_fields(),
        "logisticsEstimates": LOGISTICS_ESTIMATES,
        # The condition ticks asked of every item (rules.py is the one source).
        "conditionIssues": [
            {"value": key, "label": label, "short": short, "kind": kind}
            for key, (label, short, kind) in CONDITION_ISSUES.items()
        ],
        "conditionIssueTextMax": ISSUE_TEXT_MAX,
        # The condition scale with its definitions (scoring.CONDITIONS is the one source).
        "conditionOptions": [
            {"value": value, "label": label, "definition": definition}
            for value, (label, definition, _) in CONDITIONS.items()
        ],
        "pestTreatment": [
            {"value": "treated", "label": "Yes, treated"},
            {"value": "not_treated", "label": "Not treated"},
            {"value": "not_sure", "label": "Not sure"},
        ],
        # The team's WhatsApp number for the Help page, digits only (HELP_WHATSAPP).
        "helpWhatsapp": "".join(ch for ch in (current_app.config.get("HELP_WHATSAPP") or "") if ch.isdigit()),
        # The bot's number for the landing page's WhatsApp buttons (BOT_WHATSAPP).
        "botWhatsapp": "".join(ch for ch in (current_app.config.get("BOT_WHATSAPP") or "") if ch.isdigit()),
    })


@config_bp.patch("/form-fields")
@require_auth({"admin"})
def update_form_fields():
    data = request.get_json(force=True)

    if not isinstance(data, dict) or not data:
        return jsonify({"error": "Expected a map of field name to boolean"}), 400

    invalid_keys = set(data) - FORM_FIELD_KEYS
    if invalid_keys:
        return jsonify({"error": f"Unknown form fields: {', '.join(sorted(invalid_keys))}"}), 400

    if any(not isinstance(value, bool) for value in data.values()):
        return jsonify({"error": "Field values must be booleans"}), 400

    collection, document = FORM_FIELDS_DOC
    get_db().collection(collection).document(document).set(data, merge=True)

    return jsonify(get_form_fields())
