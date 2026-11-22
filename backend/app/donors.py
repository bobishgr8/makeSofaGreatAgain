from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request

from .auth import require_auth
from .firebase import get_db, serialise
from .notifications import normalise_phone
from .validation import public_patch, validate_donor_profile

donors_bp = Blueprint("donors", __name__, url_prefix="/api/donors")


@donors_bp.get("/me")
@require_auth({"donor", "admin", "social_worker"})
def get_profile():
    document = get_db().collection("donorProfiles").document(g.user["uid"]).get()
    if not document.exists:
        return jsonify({"id": g.user["uid"], "status": "new"})
    return jsonify(serialise(document))


@donors_bp.patch("/me")
@require_auth({"donor", "admin", "social_worker"})
def update_profile():
    data = public_patch(
        request.get_json(force=True),
        {"displayName", "phone", "preferredContactMethod", "address", "consent"},
    )
    errors = validate_donor_profile(data)
    if errors:
        return jsonify({"error": "; ".join(errors)}), 400
    if "phone" in data:
        # Lets the WhatsApp bot recognise the donor (internal.whois).
        data["phoneDigits"] = normalise_phone(data["phone"])
    data["updatedAt"] = datetime.now(timezone.utc)
    reference = get_db().collection("donorProfiles").document(g.user["uid"])
    reference.set(data, merge=True)
    return jsonify(serialise(reference.get()))