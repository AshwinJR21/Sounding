import type { Sensor } from "../api";
import { SENSORS, STATES, type State } from "../labels";
import { HistoryLine } from "./HistoryLine";
import { Icon } from "./Icon";

/** Two decimals. Adding 0 turns "-0.00" into "0.00". */
const short = (n: number) => (Number(n.toFixed(2)) + 0).toFixed(2);

/** Each row is a label and one or more numbers with their unit. */
function rows(id: Sensor["id"], v: Record<string, number>): [string, string[], string][] {
  if (id === "gps") {
    return [
      ["Latitude", [v.lat.toFixed(6)], "°"],
      ["Longitude", [v.lon.toFixed(6)], "°"],
    ];
  }
  if (id === "battery") {
    return [
      ["Charge", [v.percent.toFixed(1)], "%"],
      ["Voltage", [v.voltage.toFixed(2)], "V"],
    ];
  }
  return [
    ["Acceleration x, y, z", [v.ax, v.ay, v.az].map(short), "m/s²"],
    ["Rotation x, y, z", [v.gx, v.gy, v.gz].map(short), "rad/s"],
  ];
}

type Props = { sensor: Sensor; sinceSnapshot: number; disconnected: boolean; serverTime: string };

export function SensorCard({ sensor, sinceSnapshot, disconnected, serverTime }: Props) {
  // With no connection we no longer know the state, so we do not claim one.
  const state: State = disconnected ? "UNKNOWN" : sensor.state;
  const { name, icon } = SENSORS[sensor.id];
  const repeats = Math.min(sensor.same_value_count, sensor.same_value_limit);

  return (
    <article className={`card ${state}`}>
      <header>
        <h2>
          <Icon name={icon} /> {name}
        </h2>
        <span className="state" title={STATES[state].meaning}>
          <Icon name={STATES[state].icon} /> {state.replace("_", " ")}
        </span>
      </header>

      <dl className="value">
        {sensor.value === null && <dd>No value yet</dd>}
        {sensor.value &&
          rows(sensor.id, sensor.value).map(([label, numbers, unit]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd className={numbers.length > 1 ? "several" : ""}>
                {numbers.map((number, i) => <span key={i}>{number}</span>)}
                <small>{unit}</small>
              </dd>
            </div>
          ))}
      </dl>

      <p className="reason">{disconnected ? "No connection to the server" : sensor.reason}</p>
      <dl className="facts">
        <dt>Age of reading</dt>
        <dd>{sensor.age_seconds === null ? "none" : `${(sensor.age_seconds + sinceSnapshot).toFixed(1)} s`}</dd>
        <dt title="Reaching the limit means the sensor is frozen">Same value in a row</dt>
        <dd>
          {repeats} of {sensor.same_value_limit}
        </dd>
      </dl>
      <progress value={repeats} max={sensor.same_value_limit} aria-label="Same value in a row, up to the frozen limit" />
      <HistoryLine sensorId={sensor.id} serverTime={serverTime} />
    </article>
  );
}
