"""Optional site-wide password, for a private pilot on the public internet.

When SITE_PASSWORD is set, every backend route except the ones below answers
401 {"error": "site_locked"} until the browser has unlocked the site with
POST /api/site/unlock. The browser then holds a signed cookie for 30 days.
Unset SITE_PASSWORD and the gate disappears.

Always open: the lock itself (/api/site/*), the health check, and the
internal endpoints, which have their own secrets (bot, scheduler).

The cookie is called "__session" because Firebase Hosting strips every other
cookie before forwarding a request to Cloud Run. It is signed with a key
derived from the password, so changing the password signs everyone out.
"""

import hashlib
import hmac
import time

from flask import Blueprint, current_app, jsonify, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

site_lock_bp = Blueprint("site_lock", __name__, url_prefix="/api/site")

COOKIE = "__session"
MAX_AGE = 30 * 24 * 3600
OPEN_PREFIXES = ("/api/site/", "/api/internal/", "/api/health")
WRONG_PASSWORD_DELAY = 1.0  # seconds; slows down guessing


def _password():
    return current_app.config.get("SITE_PASSWORD") or ""


def _serializer():
    key = hashlib.sha256(f"refurbish-site-lock:{_password()}".encode()).hexdigest()
    return URLSafeTimedSerializer(key, salt="site-unlock")


def is_unlocked():
    token = request.cookies.get(COOKIE)
    if not token:
        return False
    try:
        return _serializer().loads(token, max_age=MAX_AGE) == "unlocked"
    except BadSignature:
        return False


def enforce():
    """before_request hook: refuse locked requests."""
    if not _password() or request.method == "OPTIONS":
        return None
    if request.path.startswith(OPEN_PREFIXES) or is_unlocked():
        return None
    return jsonify({"error": "site_locked"}), 401


@site_lock_bp.get("/status")
def status():
    locked = bool(_password())
    return jsonify({"locked": locked, "unlocked": not locked or is_unlocked()})


@site_lock_bp.post("/unlock")
def unlock():
    if not _password():
        return jsonify({"unlocked": True})
    given = str((request.get_json(silent=True) or {}).get("password") or "")
    if not hmac.compare_digest(given.encode(), _password().encode()):
        time.sleep(WRONG_PASSWORD_DELAY)
        return jsonify({"error": "That password isn't right."}), 401

    response = jsonify({"unlocked": True})
    response.set_cookie(
        COOKIE,
        _serializer().dumps("unlocked"),
        max_age=MAX_AGE,
        httponly=True,
        samesite="Lax",
        # Cloud Run and Firebase Hosting terminate HTTPS in front of the app.
        secure=request.headers.get("X-Forwarded-Proto", request.scheme) == "https",
    )
    return response


@site_lock_bp.post("/lock")
def lock():
    response = jsonify({"unlocked": False})
    response.delete_cookie(COOKIE)
    return response
