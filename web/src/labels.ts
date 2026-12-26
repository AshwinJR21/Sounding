// The words and icons used across the page, in one place.

import type { Alert, Sensor } from "./api";
import type { IconName } from "./components/Icon";

type SensorLabel = {
  name: string;
  icon: IconName;
  line: string; // the field the history line draws
  lineName: string;
  show: (value: number) => string; // writes that field with its unit
};

export const SENSORS: Record<Sensor["id"], SensorLabel> = {
  gps: { name: "GPS", icon: "pin", line: "lat", lineName: "Latitude", show: (v) => `${v.toFixed(6)}°` },
  battery: { name: "Battery", icon: "battery", line: "voltage", lineName: "Voltage", show: (v) => `${v.toFixed(2)} V` },
  imu: { name: "Motion", icon: "motion", line: "az", lineName: "Vertical acceleration", show: (v) => `${v.toFixed(3)} m/s²` },
};

export type State = Sensor["state"] | "UNKNOWN"; // UNKNOWN: the page has lost the server

export const STATES: Record<State, { icon: IconName; meaning: string }> = {
  LIVE: { icon: "check", meaning: "Fresh and changing. You can trust it." },
  DELAYED: { icon: "clock", meaning: "Data is arriving, but it is old." },
  FROZEN: { icon: "snowflake", meaning: "The same value keeps repeating. The sensor may be stuck." },
  SILENT: { icon: "silent", meaning: "Nothing is arriving. This is the last value we got." },
  NO_DATA: { icon: "question", meaning: "This sensor has never reported." },
  UNKNOWN: { icon: "question", meaning: "This page has lost the server, so it cannot tell." },
};

export function alertTitle(alert: Alert) {
  if (alert.type === "burst") return "Old readings arrived in a burst";
  const name = SENSORS[alert.sensor_id as Sensor["id"]].name;
  return alert.type === "silent" ? `${name} went silent` : `${name} is stuck on one value`;
}
