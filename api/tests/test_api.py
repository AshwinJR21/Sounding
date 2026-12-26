"""Tests against the running system. Run them with: docker compose exec api pytest"""

import asyncio
import json
import os
import time
from datetime import datetime, timedelta, timezone

import asyncpg
import httpx
import jwt
import pytest
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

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


# Faults, and the alerts they raise

EVERY_FAULT = [(kind, sensor) for kind in ("silent", "frozen") for sensor in ("gps", "battery", "imu")]
EVERY_FAULT.append(("link_drop", None))


def fault(token, action, kind, sensor=None):
    body = {"fault": kind, "action": action}
    if sensor:
        body["sensor"] = sensor
    return post("/simulator/faults", token, json=body)


@pytest.fixture
def operator():
    """An operator token. Whatever faults a test starts are stopped afterwards."""
    token = log_in("operator")
    yield token
    for kind, sensor in EVERY_FAULT:
        fault(token, "stop", kind, sensor)


def wait_for(check, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := check():
            return found
        time.sleep(0.2)
    pytest.fail("timed out")


def battery_silent_alert(token, newer_than, resolved):
    alerts = get("/alerts", token).json()["alerts"]
    return next((a for a in alerts if a["id"] > newer_than and a["sensor_id"] == "battery"
                 and a["type"] == "silent" and bool(a["resolved_at"]) == resolved), None)


def newest_alert_id(token):
    return max((a["id"] for a in get("/alerts", token).json()["alerts"]), default=0)


def acknowledgement_rows(alert_id):
    async def query():
        connection = await asyncpg.connect()  # uses the PG* variables of the api container
        try:
            return await connection.fetch("SELECT username FROM acknowledgements WHERE alert_id = $1", alert_id)
        finally:
            await connection.close()
    return asyncio.run(query())


def test_a_viewer_cannot_control_faults():
    token = log_in("viewer")
    assert_error(fault(token, "start", "silent", "gps"), 403, "forbidden")
    body = {"fault": "silent", "sensor": "gps", "action": "start", "role": "operator"}
    assert_error(post("/simulator/faults", token, json=body), 403, "forbidden")


def test_faults_start_and_stop_and_repeating_is_fine(operator):
    for _ in range(2):
        response = fault(operator, "start", "silent", "gps")
        assert response.status_code == 200
        assert response.json() == {"active_faults": [{"sensor": "gps", "fault": "silent"}]}
    for _ in range(2):
        assert fault(operator, "stop", "silent", "gps").json() == {"active_faults": []}
    assert fault(operator, "start", "link_drop").json() == {"active_faults": [{"sensor": None, "fault": "link_drop"}]}


def test_bad_fault_requests(operator):
    bodies = [{}, {"fault": "silent", "action": "start"}, {"fault": "link_drop", "action": "stop", "sensor": "gps"},
              {"fault": "explode", "sensor": "gps", "action": "start"},
              {"fault": "silent", "sensor": "sonar", "action": "start"},
              {"fault": "silent", "sensor": "gps", "action": "pause"},
              {"fault": "silent", "sensor": "gps", "action": "start", "extra": 1}]
    for body in bodies:
        assert_error(post("/simulator/faults", operator, json=body), 422, "invalid_input")
    broken = httpx.post(URL + "/simulator/faults", content=b"{oops",
                        headers={**bearer(operator), "Content-Type": "application/json"})
    assert_error(broken, 422, "invalid_input")
    assert_error(get("/simulator/faults", operator), 405, "method_not_allowed")


def test_acknowledge_once_and_log_who_did(operator):
    before = newest_alert_id(operator)
    fault(operator, "start", "silent", "battery")
    alert = wait_for(lambda: battery_silent_alert(operator, before, resolved=False))
    path = f"/alerts/{alert['id']}/acknowledge"
    first = post(path, operator)
    assert first.status_code == 200
    assert first.json()["acknowledged_by"] == "operator" and first.json()["resolved_at"] is None
    second = post(path, operator)
    assert_error(second, 409, "already_acknowledged")
    assert "operator" in second.json()["error"]["message"]
    assert [row["username"] for row in acknowledgement_rows(alert["id"])] == ["operator"]


def test_a_resolved_alert_can_still_be_acknowledged(operator):
    before = newest_alert_id(operator)
    fault(operator, "start", "silent", "battery")
    wait_for(lambda: battery_silent_alert(operator, before, resolved=False))
    fault(operator, "stop", "silent", "battery")
    alert = wait_for(lambda: battery_silent_alert(operator, before, resolved=True))
    response = post(f"/alerts/{alert['id']}/acknowledge", operator)
    assert response.status_code == 200 and response.json()["resolved_at"]


# WebSocket /live

LIVE_URL = URL.replace("http", "ws", 1) + "/live"


def next_message(socket, kind):
    """The next message of that type."""
    while True:
        message = json.loads(socket.recv(timeout=10))
        if message["type"] == kind:
            return message


def close_code(token=None, **options):
    with connect(LIVE_URL, additional_headers=bearer(token), **options) as socket:
        with pytest.raises(ConnectionClosed) as closed:
            socket.recv(timeout=5)
    return closed.value.rcvd.code


def test_live_sends_snapshots():
    with connect(LIVE_URL, additional_headers=bearer(log_in("viewer"))) as socket:
        first, second = next_message(socket, "snapshot"), next_message(socket, "snapshot")
    assert set(first) == {"type", "server_time", "sensors", "link", "active_faults"}
    assert len(first["sensors"]) == 3 and first["link"] in ("ok", "catching_up", "possible_link_loss")
    assert first["active_faults"] == [] and second["server_time"] > first["server_time"]


def test_live_accepts_the_cookie():
    with connect(LIVE_URL, additional_headers={"Cookie": f"session={log_in('viewer')}"}) as socket:
        assert next_message(socket, "snapshot")


def test_live_without_login_closes_with_4401():
    assert close_code() == 4401
    assert close_code(make_token(OWN_SECRET, expires_in=-1)) == 4401


def test_live_refuses_a_foreign_origin_and_accepts_its_own():
    token = log_in("viewer")
    assert close_code(token, origin="http://evil.example") == 4403
    host = URL.split("//")[1]
    with connect(LIVE_URL, additional_headers=bearer(token), origin=f"http://{host}") as socket:
        assert next_message(socket, "snapshot")
    # No Origin at all, as command-line tools send, is the test_live_sends_snapshots case.


def test_live_reports_alert_changes(operator):
    with connect(LIVE_URL, additional_headers=bearer(operator)) as socket:
        next_message(socket, "snapshot")
        fault(operator, "start", "silent", "gps")
        opened = next_message(socket, "alert")["alert"]
        assert (opened["sensor_id"], opened["type"], opened["resolved_at"]) == ("gps", "silent", None)
        post(f"/alerts/{opened['id']}/acknowledge", operator)
        assert next_message(socket, "alert")["alert"]["acknowledged_by"] == "operator"
        fault(operator, "stop", "silent", "gps")
        assert next_message(socket, "alert")["alert"]["resolved_at"]
