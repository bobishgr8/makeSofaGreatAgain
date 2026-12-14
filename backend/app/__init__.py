import os

import firebase_admin
from firebase_admin import credentials

from flask import Flask, jsonify
from flask_cors import CORS

from .admin import admin_bp
from .auth import auth_bp
from .cases import cases_bp
from .donors import donors_bp
from .furniture import furniture_bp
from .internal import internal_bp
from .matching import matching_bp
from .site_lock import enforce as enforce_site_lock, site_lock_bp
from .social_workers import social_workers_bp
from .thanks import thanks_bp


def _secret(name):
    """An env var holding a secret, without the trailing newline a secret
    manager or a shell pipe can add. None when unset or blank."""
    return (os.getenv(name) or "").strip() or None


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        FIREBASE_PROJECT_ID=os.getenv("FIREBASE_PROJECT_ID"),
        AUTH_DISABLED=os.getenv("AUTH_DISABLED", "0") == "1",
        WEB_ORIGIN=os.getenv("WEB_ORIGIN", "http://localhost:3000"),
        WHATSAPP_BOT_URL=os.getenv("WHATSAPP_BOT_URL"),
        WHATSAPP_BOT_SECRET=_secret("WHATSAPP_BOT_SECRET"),
        INTERNAL_SCHEDULER_TOKEN=_secret("INTERNAL_SCHEDULER_TOKEN"),
        # WhatsApp number (digits, international format) for the Help page (EPIC 13).
        HELP_WHATSAPP=os.getenv("HELP_WHATSAPP"),
        # The bot's WhatsApp number (digits) for the pre-login buttons (PRD EPIC 10a).
        BOT_WHATSAPP=os.getenv("BOT_WHATSAPP"),
        # Optional shared password for the whole site (site_lock.py).
        SITE_PASSWORD=_secret("SITE_PASSWORD"),
    )

    if test_config:
        app.config.update(test_config)

    # Cloud Run sets K_SERVICE. Never run there with token checks switched off.
    if app.config["AUTH_DISABLED"] and os.getenv("K_SERVICE"):
        raise RuntimeError("AUTH_DISABLED=1 is for local development only; refusing to start on Cloud Run")

    # Initialize Firebase Admin SDK once
    if not firebase_admin._apps:
        # Locally: a service-account key file. On Cloud Run: the service's own
        # identity (no key file in the container).
        service_account = os.getenv("FIREBASE_SERVICE_ACCOUNT")
        cred = (
            credentials.Certificate(service_account)
            if service_account
            else credentials.ApplicationDefault()
        )

        firebase_admin.initialize_app(
            cred,
            {
                "projectId": app.config["FIREBASE_PROJECT_ID"],
            },
        )

    CORS(
        app,
        origins=[app.config["WEB_ORIGIN"]],
        # The site-lock cookie travels with API calls from the dev server.
        supports_credentials=True,
        allow_headers=[
            "Content-Type",
            "Authorization",
        ],
    )

    app.register_blueprint(site_lock_bp)
    app.before_request(enforce_site_lock)

    # Auth routes
    app.register_blueprint(auth_bp)

    # Feature routes
    app.register_blueprint(donors_bp)
    app.register_blueprint(social_workers_bp)
    app.register_blueprint(furniture_bp)
    app.register_blueprint(cases_bp)
    app.register_blueprint(matching_bp)
    app.register_blueprint(internal_bp)
    app.register_blueprint(thanks_bp)
    app.register_blueprint(admin_bp)

    # Server-side configuration endpoint
    from .config import config_bp

    app.register_blueprint(config_bp)

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "service": "refurbish-api",
        }

    @app.errorhandler(400)
    def bad_request(error):
        return jsonify({
            "error": str(error.description),
        }), 400

    @app.errorhandler(403)
    def forbidden(error):
        return jsonify({"error": str(error.description)}), 403

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({
            "error": "Resource not found",
        }), 404

    @app.errorhandler(409)
    def conflict(error):
        return jsonify({"error": str(error.description)}), 409

    return app