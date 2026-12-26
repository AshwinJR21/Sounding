"""Tests against the running system. Run them with: docker compose exec api pytest"""

import os
from datetime import datetime, timedelta, timezone

import httpx
import jwt

from app.auth import Auth, User

URL = os.environ.get("API_URL", "http://127.0.0.1:8000")
PASSWORDS = {
    "operator": os.environ.get("OPERATOR_PASSWORD") or "Operator@Boat27",
    "viewer": os.environ.get("VIEWER_PASSWORD") or "Viewer@Boat27",
}
OWN_SECRET = "a-secret-only-these-tests-know-0123456789"


def log_in(username):
    response = httpx.post(f"{URL}/auth/login", json={"username": username, "password": PASSWORDS[username]})
    response.raise_for_status()
    return response.json()["token"]


def bearer(token):
    return {"Authorization": f"Bearer {token}"} if token else {}


def get(path, token=None, **options):
    return httpx.get(URL + path, headers=bearer(token), **options)


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code and error["message"], error


def make_token(secret, expires_in=60, **claims):
    expires = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
    return jwt.encode({"sub": "viewer", "exp": expires, **claims}, secret, algorithm="HS256")


def own_auth():
    """The server's own token checking, with a secret the test knows."""
    auth = Auth(OWN_SECRET)
    auth.users = {"viewer": (b"", "viewer"), "operator": (b"", "operator")}
    return auth


# Login

def test_login_returns_a_token_and_a_session_cookie():
    response = httpx.post(f"{URL}/auth/login", json={"username": "viewer", "password": PASSWORDS["viewer"]})
    assert response.status_code == 200
    assert response.json()["role"] == "viewer"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/" in cookie


def test_wrong_username_and_wrong_password_look_the_same():
    answers = [httpx.post(f"{URL}/auth/login", json={"username": name, "password": password})
               for name, password in (("viewer", "wrong"), ("nobody", "wrong"), ("viewer", "x" * 100))]
    for answer in answers:
        assert_error(answer, 401, "bad_login")
    assert len({answer.text for answer in answers}) == 1


def test_cookie_works_and_the_header_wins_over_it():
    token = log_in("viewer")
    with httpx.Client(base_url=URL, cookies={"session": token}) as client:
        assert client.get("/auth/me").json() == {"username": "viewer", "role": "viewer"}
        assert_error(client.get("/auth/me", headers=bearer("nonsense")), 401, "not_logged_in")


def test_logout_clears_the_cookie():
    response = httpx.post(f"{URL}/auth/logout")
    assert response.json() == {"ok": True}
    assert 'session=""' in response.headers["set-cookie"]


# Tokens

def test_no_token_is_refused():
    for path in ("/sensors", "/alerts", "/auth/me"):
        assert_error(get(path), 401, "not_logged_in")


def test_a_changed_token_is_refused():
    header, payload, signature = log_in("viewer").split(".")
    changed = signature[:5] + ("A" if signature[5] != "A" else "B") + signature[6:]
    assert_error(get("/sensors", f"{header}.{payload}.{changed}"), 401, "not_logged_in")


def test_an_expired_token_is_refused():
    # The server's secret is random unless JWT_SECRET is set, so the expiry rule is also
    # checked directly in auth.py, with a token that is correct apart from its age.
    auth = own_auth()
    assert auth.user_for(make_token(OWN_SECRET, expires_in=60)) == User("viewer", "viewer")
    assert auth.user_for(make_token(OWN_SECRET, expires_in=-1)) is None
    server_secret = os.environ.get("JWT_SECRET") or OWN_SECRET
    assert_error(get("/sensors", make_token(server_secret, expires_in=-1)), 401, "not_logged_in")


def test_an_unsigned_token_is_refused():
    unsigned = jwt.encode({"sub": "operator", "exp": 4_000_000_000}, None, algorithm="none")
    assert own_auth().user_for(unsigned) is None
    assert_error(get("/sensors", unsigned), 401, "not_logged_in")


# Bad input

def test_bad_login_bodies():
    bodies = [b"{not json", b"[]", b'{"username":"viewer"}', b'{"username":"viewer","password":5}',
              b'{"username":"viewer","password":"x","role":"operator"}']
    for body in bodies:
        response = httpx.post(f"{URL}/auth/login", content=body, headers={"Content-Type": "application/json"})
        assert_error(response, 422, "invalid_input")


def test_unknown_addresses_and_wrong_methods():
    for path in ("/nope", "/docs", "/redoc"):
        assert_error(get(path), 404, "not_found")
    for method, path in (("GET", "/auth/login"), ("GET", "/auth/logout"), ("POST", "/auth/me"),
                         ("POST", "/sensors"), ("DELETE", "/alerts"), ("POST", "/health")):
        assert_error(httpx.request(method, URL + path), 405, "method_not_allowed")


# Sensors and history

def test_sensors_have_every_field():
    body = get("/sensors", log_in("viewer")).json()
    assert body["server_time"].endswith("Z")
    assert [s["id"] for s in body["sensors"]] == ["gps", "battery", "imu"]
    fields = {"id", "value", "recorded_at", "received_at", "age_seconds", "state", "reason",
              "same_value_count", "same_value_limit"}
    assert all(set(sensor) == fields and sensor["age_seconds"] >= 0 for sensor in body["sensors"])


def test_history_is_oldest_first():
    body = get("/sensors/imu/history?seconds=5", log_in("viewer")).json()
    times = [point["recorded_at"] for point in body["points"]]
    assert body["sensor_id"] == "imu" and len(times) > 20 and times == sorted(times)
    assert set(body["points"][0]) == {"recorded_at", "value", "is_late"}


def test_bad_history_requests():
    token = log_in("viewer")
    assert_error(get("/sensors/sonar/history", token), 404, "not_found")
    for seconds in ("0", "601", "abc", "1.5"):
        assert_error(get(f"/sensors/gps/history?seconds={seconds}", token), 422, "invalid_input")
    assert_error(get("/sensors/gps/history"), 401, "not_logged_in")
    assert_error(httpx.post(URL + "/sensors/gps/history"), 405, "method_not_allowed")


# Acknowledging

def post(path, token=None, **options):
    return httpx.post(URL + path, headers=bearer(token), **options)


def test_a_viewer_cannot_acknowledge_even_by_claiming_to_be_an_operator():
    token = log_in("viewer")
    assert_error(post("/alerts/1/acknowledge", token), 403, "forbidden")
    assert_error(post("/alerts/1/acknowledge", token, json={"role": "operator"}), 403, "forbidden")


def test_a_role_inside_the_token_is_ignored():
    forged = make_token(OWN_SECRET, role="operator")
    assert own_auth().user_for(forged).role == "viewer"
    if os.environ.get("JWT_SECRET"):  # then the test can sign a token the server accepts
        forged = make_token(os.environ["JWT_SECRET"], role="operator")
        assert_error(post("/alerts/1/acknowledge", forged), 403, "forbidden")


def test_bad_acknowledge_requests():
    token = log_in("operator")
    assert_error(post("/alerts/999999999/acknowledge", token), 404, "not_found")
    assert_error(post("/alerts/abc/acknowledge", token), 422, "invalid_input")
    assert_error(post("/alerts/1/acknowledge"), 401, "not_logged_in")
    assert_error(get("/alerts/1/acknowledge", token), 405, "method_not_allowed")
