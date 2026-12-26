#!/bin/sh
set -eu

PASSWORD_FILE=/mosquitto/passwd

rm -f "$PASSWORD_FILE"
mosquitto_passwd -b -c "$PASSWORD_FILE" sim "$MQTT_SIM_PASSWORD"
mosquitto_passwd -b "$PASSWORD_FILE" api "$MQTT_API_PASSWORD"
chown mosquitto:mosquitto "$PASSWORD_FILE"
chmod 0600 "$PASSWORD_FILE"

exec mosquitto -c /mosquitto/config/mosquitto.conf
