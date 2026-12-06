"""The item header: the listing's title, built from the donor's answers
(PRD EPIC 1, Annex B Table 1 "Item Header"). The donor no longer types a title.

Mirrored by itemHeader in frontend/src/common/furnitureHeader.ts, which the form
preview uses; the server's copy is the one stored.
"""

from .categories import CATEGORY_LABELS

MAX_TITLE_LENGTH = 120


def _text(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:g}"
    return value.strip() if isinstance(value, str) else ""


def _materials(details, key="material", other_key="materialOther"):
    values = details.get(key)
    if not isinstance(values, list):
        values = [values] if values else []
    names = [_text(details.get(other_key)) or "Others" if v == "Others" else _text(v) for v in values]
    return " / ".join(n for n in names if n)


def _with_unit(value, unit):
    text = _text(value)
    return f"{text} {unit}" if text and text != "Not sure" else ""


def header_parts(item):
    details = item.get("details") if isinstance(item.get("details"), dict) else {}
    category = item.get("category")
    brand = _text(item.get("brand"))
    kind = _text(item.get("subcategory"))
    if category == "washing_machine":
        return [brand, kind, _with_unit(details.get("capacityKg"), "kg")]
    if category == "fridge":
        return [brand, kind, _with_unit(details.get("capacityLitres"), "litres")]
    if category == "sofa":
        return [brand, kind, _materials(details), _text(details.get("seats"))]
    if category == "table":
        persons = _text(details.get("persons"))
        return [kind, _materials(details), f"for {persons}" if persons else ""]
    if category == "chair":
        count = _text(details.get("numberOfChairs"))
        return [kind, _materials(details), f"{count} unit{'s' if count != '1' else ''}" if count else ""]
    if category == "bed":
        return [kind, _text(details.get("bedFrameType")), _text(details.get("mattressSize"))]
    if category == "storage":
        return [kind, _materials(details)]
    if category == "standing_fan":
        return [brand, "Standing fan"]
    return [brand, kind]


def item_header(item):
    """"Panasonic, Front load, 8 kg", or "Pre-loved sofa" when nothing is known yet."""
    title = ", ".join(part for part in header_parts(item) if part)
    if len(title) < 3:
        title = f"Pre-loved {CATEGORY_LABELS.get(item.get('category'), 'furniture item')}"
    return title[:MAX_TITLE_LENGTH]
