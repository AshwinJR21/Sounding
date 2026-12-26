#!/bin/sh
# Sends one good reading (twice) and then one bad reading of each kind, showing /health after each.
# Run it with:  docker compose exec broker sh //samples/send_readings.sh
set -eu

NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
GPS=boat/usv1/sensor/gps
BATTERY=boat/usv1/sensor/battery
IMU=boat/usv1/sensor/imu
PLACE='{"lat":9.96,"lon":76.15}'

reading() { # sensor_id, seq, recorded_at, value
    printf '{"sensor_id":"%s","seq":%s,"recorded_at":"%s","value":%s}' "$1" "$2" "$3" "$4"
}

send() { # description, topic, message, then any extra mosquitto_pub options
    echo "== $1"
    topic=$2
    message=$3
    shift 3
    mosquitto_pub -u sim -P "$MQTT_SIM_PASSWORD" -q 1 -t "$topic" -m "$message" "$@"
    sleep 1
    wget -qO- http://api:8000/health
    echo
}

GOOD=$(reading gps 1 "$NOW" "$PLACE")
send "good reading, recorded_at $NOW" $GPS "$GOOD"
send "the same reading again: accepted, but stored once" $GPS "$GOOD"

# The broker forgets this retained message after 1 second, so nothing is left behind.
send "retained message" $GPS "$GOOD" -V 5 -r -D publish message-expiry-interval 1
send "not valid JSON" $GPS 'not json'
send "missing field" $GPS "{\"sensor_id\":\"gps\",\"recorded_at\":\"$NOW\",\"value\":$PLACE}"
send "extra field" $GPS "{\"sensor_id\":\"gps\",\"seq\":1,\"recorded_at\":\"$NOW\",\"value\":$PLACE,\"extra\":1}"
send "wrong type" $GPS "$(reading gps '"1"' "$NOW" "$PLACE")"
send "unknown sensor" boat/usv1/sensor/sonar "$(reading sonar 1 "$NOW" "$PLACE")"
send "sensor_id does not match the topic" $GPS "$(reading battery 1 "$NOW" "$PLACE")"
send "negative seq" $GPS "$(reading gps -1 "$NOW" "$PLACE")"
send "seq too large" $GPS "$(reading gps 9223372036854775808 "$NOW" "$PLACE")"
send "recorded_at without a timezone" $GPS "$(reading gps 1 "${NOW%Z}" "$PLACE")"
send "recorded_at in the future" $GPS "$(reading gps 1 2099-01-01T00:00:00Z "$PLACE")"
send "NaN" $GPS "$(reading gps 1 "$NOW" '{"lat":NaN,"lon":76.15}')"
send "infinite number" $GPS "$(reading gps 1 "$NOW" '{"lat":1e999,"lon":76.15}')"
send "latitude out of range" $GPS "$(reading gps 1 "$NOW" '{"lat":90.1,"lon":76.15}')"
send "longitude out of range" $GPS "$(reading gps 1 "$NOW" '{"lat":9.96,"lon":180.1}')"
send "voltage out of range" $BATTERY "$(reading battery 1 "$NOW" '{"voltage":60.1,"percent":50}')"
send "percent out of range" $BATTERY "$(reading battery 1 "$NOW" '{"voltage":12,"percent":100.1}')"
send "acceleration out of range" $IMU "$(reading imu 1 "$NOW" '{"ax":200.1,"ay":0,"az":9.8,"gx":0,"gy":0,"gz":0}')"
send "rotation out of range" $IMU "$(reading imu 1 "$NOW" '{"ax":0,"ay":0,"az":9.8,"gx":50.1,"gy":0,"gz":0}')"
