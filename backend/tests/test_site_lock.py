import sys
import unittest
from pathlib import Path
from unittest import mock

from flask import Flask

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import site_lock  # noqa: E402


def make_app(password):
    app = Flask(__name__)
    app.config.update(TESTING=True, SITE_PASSWORD=password)
    app.register_blueprint(site_lock.site_lock_bp)
    app.before_request(site_lock.enforce)

    @app.get("/api/furniture")
    def furniture():
        return {"items": []}

    @app.post("/auth/set-role")
    def set_role():
        return {"ok": True}

    @app.post("/api/internal/whois")
    def whois():
        return {"role": None}

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    return app


@mock.patch.object(site_lock, "WRONG_PASSWORD_DELAY", 0)
class SiteLockTests(unittest.TestCase):
    def test_no_password_means_no_gate(self):
        client = make_app(None).test_client()
        self.assertEqual(client.get("/api/furniture").status_code, 200)
        self.assertEqual(client.get("/api/site/status").get_json(), {"locked": False, "unlocked": True})

    def test_everything_is_locked_until_unlocked(self):
        client = make_app("open sesame").test_client()
        for method, path in (("get", "/api/furniture"), ("post", "/auth/set-role")):
            response = getattr(client, method)(path)
            self.assertEqual(response.status_code, 401, path)
            self.assertEqual(response.get_json(), {"error": "site_locked"})
        self.assertEqual(client.get("/api/site/status").get_json(), {"locked": True, "unlocked": False})

    def test_wrong_password_is_refused(self):
        client = make_app("open sesame").test_client()
        self.assertEqual(client.post("/api/site/unlock", json={"password": "nope"}).status_code, 401)
        self.assertEqual(client.post("/api/site/unlock", json={}).status_code, 401)
        self.assertEqual(client.get("/api/furniture").status_code, 401)

    def test_right_password_unlocks_with_a_cookie(self):
        client = make_app("open sesame").test_client()
        response = client.post("/api/site/unlock", json={"password": "open sesame"})
        self.assertEqual(response.status_code, 200)
        cookie = response.headers["Set-Cookie"]
        self.assertIn("__session=", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertEqual(client.get("/api/furniture").status_code, 200)
        self.assertEqual(client.post("/auth/set-role").status_code, 200)
        self.assertEqual(client.get("/api/site/status").get_json(), {"locked": True, "unlocked": True})

        client.post("/api/site/lock")
        self.assertEqual(client.get("/api/furniture").status_code, 401)

    def test_secure_cookie_behind_https(self):
        client = make_app("open sesame").test_client()
        response = client.post(
            "/api/site/unlock", json={"password": "open sesame"}, headers={"X-Forwarded-Proto": "https"}
        )
        self.assertIn("Secure", response.headers["Set-Cookie"])

    def test_changing_the_password_signs_everyone_out(self):
        app = make_app("first")
        client = app.test_client()
        client.post("/api/site/unlock", json={"password": "first"})
        self.assertEqual(client.get("/api/furniture").status_code, 200)
        app.config["SITE_PASSWORD"] = "second"
        self.assertEqual(client.get("/api/furniture").status_code, 401)

    def test_forged_cookie_is_refused(self):
        client = make_app("open sesame").test_client()
        client.set_cookie("__session", "unlocked")
        self.assertEqual(client.get("/api/furniture").status_code, 401)

    def test_internal_health_and_preflight_stay_open(self):
        client = make_app("open sesame").test_client()
        self.assertEqual(client.post("/api/internal/whois").status_code, 200)
        self.assertEqual(client.get("/api/health").status_code, 200)
        self.assertNotEqual(client.options("/api/furniture").status_code, 401)


if __name__ == "__main__":
    unittest.main()
