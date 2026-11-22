import hmac
from datetime import datetime, timezone

from flask import Blueprint, abort, current_app, jsonify, request

from . import jobs, lifecycle, notifications
from .firebase import get_db

internal_bp = Blueprint("internal", __name__, url_prefix="/api/internal")


def _check_token():
    """Disabled (404) unless INTERNAL_SCHEDULER_TOKEN is set; 401 on a wrong token."""
    token = current_app.config.get("INTERNAL_SCHEDULER_TOKEN")
    if not token:
        abort(404)
    if not hmac.compare_digest(request.headers.get("X-Internal-Token", ""), token):
        return jsonify({"error": "unauthorized"}), 401
    return None


@internal_bp.post("/expire")
def expire():
    """Withdraw matches whose donor did not connect within 5 days. Kept for
    existing callers; /run-jobs does this and everything else."""
    denied = _check_token()
    if denied:
        return denied
    lapsed = lifecycle.lapse_overdue(get_db(), datetime.now(timezone.utc))
    return jsonify({"lapsed": lapsed})


def _phone_variants(digits):
    """The ways a Singapore number may have been typed into an older donor
    profile, before phoneDigits was stored."""
    variants = {digits, f"+{digits}"}
    if digits.startswith("65") and len(digits) == 10:
        local = digits[2:]
        variants |= {local, f"{local[:4]} {local[4:]}", f"+65 {local[:4]} {local[4:]}", f"+65{local}"}
    return list(variants)


@internal_bp.post("/whois")
def whois():
    """Who a WhatsApp number belongs to, for the bot's greeting and menu:
    {"role": "social_worker" | "donor" | None, "name": str | None}.
    Authenticated with the bot's shared secret (X-Internal-Secret =
    WHATSAPP_BOT_SECRET); 404 when the bot is not configured."""
    secret = current_app.config.get("WHATSAPP_BOT_SECRET")
    if not secret:
        abort(404)
    if not hmac.compare_digest(request.headers.get("X-Internal-Secret", ""), secret):
        return jsonify({"error": "unauthorized"}), 401
    digits = notifications.normalise_phone((request.get_json(silent=True) or {}).get("phone"))
    if not digits:
        return jsonify({"role": None, "name": None})

    db = get_db()
    for snapshot in (
        db.collection(lifecycle.PROFILES).where("whatsapp", "==", digits).limit(1).stream()
    ):
        return jsonify({"role": "social_worker", "name": _auth_name(snapshot.id)})

    donors = db.collection(notifications.DONOR_PROFILES)
    found = list(donors.where("phoneDigits", "==", digits).limit(1).stream()) or list(
        donors.where("phone", "in", _phone_variants(digits)).limit(1).stream()
    )
    if found:
        profile = found[0].to_dict() or {}
        return jsonify({"role": "donor", "name": profile.get("displayName") or _auth_name(found[0].id)})
    return jsonify({"role": None, "name": None})


def _auth_name(uid):
    try:
        from firebase_admin import auth

        return auth.get_user(uid).display_name
    except Exception:  # noqa: BLE001 - a greeting without a name is fine
        return None


@internal_bp.post("/run-jobs")
def run_jobs():
    """Run every background job (see jobs.py). Meant for a scheduler: locally,
    backend/scripts/scheduler.py runs them without this endpoint."""
    denied = _check_token()
    if denied:
        return denied
    return jsonify(jobs.run_all(get_db(), datetime.now(timezone.utc)))
