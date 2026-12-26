#!/bin/sh
# Good and bad calls to every address. Needs the system running, and curl.
# Run from the project folder (on Windows, in Git Bash):  sh samples/api_requests.sh
# To go straight to the API instead of through nginx:     BASE=http://localhost:8000 sh samples/api_requests.sh
set -u
BASE=${BASE:-http://localhost:3000}
JSON='Content-Type: application/json'

call() { # description, then curl arguments
    echo
    echo "== $1"
    shift
    curl -s -w '\n[HTTP %{http_code}]\n' "$@"
}

token() { # username, password
    curl -s -H "$JSON" -d "{\"username\":\"$1\",\"password\":\"$2\"}" "$BASE/auth/login" |
        sed 's/.*"token":"\([^"]*\)".*/\1/'
}

fault() { # token header, body
    curl -s -w '\n[HTTP %{http_code}]\n' -H "$1" -H "$JSON" -d "$2" "$BASE/simulator/faults"
}

# A WebSocket opening handshake. Shows what comes back in the first second.
live() {
    curl -s -N --max-time 1 --http1.1 -H 'Connection: Upgrade' -H 'Upgrade: websocket' \
        -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' "$@" "$BASE/live"
}

OPERATOR="Authorization: Bearer $(token operator 'Operator@Boat27')"
VIEWER="Authorization: Bearer $(token viewer 'Viewer@Boat27')"

call "log in (good)" -H "$JSON" -d '{"username":"viewer","password":"Viewer@Boat27"}' "$BASE/auth/login"
call "log in: wrong password (401)" -H "$JSON" -d '{"username":"viewer","password":"no"}' "$BASE/auth/login"
call "log in: missing field (422)" -H "$JSON" -d '{"username":"viewer"}' "$BASE/auth/login"
call "log out (good)" -X POST "$BASE/auth/logout"

call "who am I (good)" -H "$VIEWER" "$BASE/auth/me"
call "who am I: no token (401)" "$BASE/auth/me"
call "who am I: made-up token (401)" -H 'Authorization: Bearer abc.def.ghi' "$BASE/auth/me"

call "sensors (good)" -H "$VIEWER" "$BASE/sensors"
call "sensors: no token (401)" "$BASE/sensors"
call "sensors: wrong method (405)" -X DELETE -H "$VIEWER" "$BASE/sensors"

call "history (good)" -H "$VIEWER" "$BASE/sensors/gps/history?seconds=3"
call "history: unknown sensor (404)" -H "$VIEWER" "$BASE/sensors/sonar/history"
call "history: too many seconds (422)" -H "$VIEWER" "$BASE/sensors/gps/history?seconds=601"

echo
echo "== start the GPS silent fault (good)"
fault "$OPERATOR" '{"sensor":"gps","fault":"silent","action":"start"}'
echo "== viewer tries the same (403)"
fault "$VIEWER" '{"sensor":"gps","fault":"silent","action":"start"}'
echo "== viewer claims to be an operator (403)"
fault "$VIEWER" '{"sensor":"gps","fault":"silent","action":"start","role":"operator"}'
echo "== sensor missing (422)"
fault "$OPERATOR" '{"fault":"silent","action":"start"}'
echo "== sensor given for a link drop (422)"
fault "$OPERATOR" '{"sensor":"gps","fault":"link_drop","action":"start"}'
sleep 5 # time for the silent alert to open

call "alerts, newest first (good)" -H "$VIEWER" "$BASE/alerts"
call "alerts: no token (401)" "$BASE/alerts"
ALERT=$(curl -s -H "$VIEWER" "$BASE/alerts" | sed 's/^{"alerts":\[{"id":\([0-9]*\).*/\1/')

call "acknowledge alert $ALERT: viewer (403)" -X POST -H "$VIEWER" "$BASE/alerts/$ALERT/acknowledge"
call "acknowledge alert $ALERT: operator (good)" -X POST -H "$OPERATOR" "$BASE/alerts/$ALERT/acknowledge"
call "acknowledge alert $ALERT again (409)" -X POST -H "$OPERATOR" "$BASE/alerts/$ALERT/acknowledge"
call "acknowledge: no such alert (404)" -X POST -H "$OPERATOR" "$BASE/alerts/999999999/acknowledge"
call "acknowledge: id is not a number (422)" -X POST -H "$OPERATOR" "$BASE/alerts/abc/acknowledge"

echo
echo "== stop the GPS silent fault (good)"
fault "$OPERATOR" '{"sensor":"gps","fault":"silent","action":"stop"}'

call "health (good, no login needed)" "$BASE/health"
call "health: wrong method (405)" -X POST "$BASE/health"
call "unknown address (404)" "$BASE/nope"

echo
echo "== /live with a token: 101, then a snapshot"
live -i -H "$VIEWER" | head -c 400 | tr -c '[:print:]\n' ' '
echo
echo "== /live without login: closed with 4401 (the last two bytes, 11 31)"
live | tail -c 4 | od -An -tx1
echo "== /live from a foreign web page: closed with 4403 (the last two bytes, 11 33)"
live -H "$VIEWER" -H 'Origin: http://evil.example' | tail -c 4 | od -An -tx1
