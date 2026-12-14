"""Furniture categories and the other words used for them."""

# The categories the donor and case forms pick from (served as categoryLabels by
# GET /api/config), with the wording used in WhatsApp announcements.
# PRD EPIC 1 lists these (Annex A 1); per-category questions live in
# frontend/src/common/donationSpec.ts.
CATEGORY_LABELS = {
    "washing_machine": "washing machine / dryer",
    "fridge": "fridge",
    "sofa": "sofa",
    "table": "table",
    "chair": "chair",
    "bed": "bed",
    "storage": "storage",
    "standing_fan": "standing fan",
    "other": "furniture item",
}

# Other words for a category, from older listings and free-text entries.
CATEGORY_SYNONYMS = {
    "couch": "sofa",
    "settee": "sofa",
    "sofa bed": "sofa",
    "washer": "washing_machine",
    "dryer": "washing_machine",
    "washing machine": "washing_machine",
    "refrigerator": "fridge",
    "freezer": "fridge",
    "desk": "table",
    "study desk": "table",
    "study table": "table",
    "dining table": "table",
    "stool": "chair",
    "bed frame": "bed",
    "mattress": "bed",
    "wardrobe": "storage",
    "cabinet": "storage",
    "bookshelf": "storage",
    "shelf": "storage",
    "drawers": "storage",
    "chest of drawers": "storage",
    "cupboard": "storage",
    "sideboard": "storage",
    "fan": "standing_fan",
    "standing fan": "standing_fan",
}


def category_for(text):
    """The category key for a category name or one of its synonyms, or None."""
    if not isinstance(text, str):
        return None
    words = " ".join(text.strip().lower().replace("_", " ").replace("-", " ").split())
    if not words:
        return None
    key = words.replace(" ", "_")
    if key in CATEGORY_LABELS:
        return key
    if words in CATEGORY_SYNONYMS:
        return CATEGORY_SYNONYMS[words]
    singular = words[:-1] if words.endswith("s") else words
    return CATEGORY_SYNONYMS.get(singular) or (singular if singular in CATEGORY_LABELS else None)
