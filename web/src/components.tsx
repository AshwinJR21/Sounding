import { type SyntheticEvent, useEffect, useState } from "react";
import { ApiError, getHistory, logIn, type Point, type Sensor, type User } from "./api";

export function Login({ onLogin }: { onLogin: (user: User) => void }) {
  const [error, setError] = useState("");

  async function submit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      onLogin(await logIn(String(form.get("username")), String(form.get("password"))));
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "Cannot reach the server.");
    }
  }

  return (
    <form className="login" onSubmit={submit}>
      <h1>Sounding</h1>
      <p>Check before you trust.</p>
      <label>
        Username
        <input name="username" autoComplete="username" required />
      </label>
      <label>
        Password
        <input name="password" type="password" autoComplete="current-password" required />
      </label>
      <button>Log in</button>
      {error && <p className="error">{error}</p>}
    </form>
  );
}

const SENSORS = {
  // line: the field the history line draws
  gps: { name: "GPS", line: "lat", label: "latitude" },
  battery: { name: "Battery", line: "voltage", label: "voltage" },
  imu: { name: "Motion (IMU)", line: "az", label: "vertical acceleration" },
};

function readings(id: Sensor["id"], value: Record<string, number>): [string, string][] {
  const list = (names: string[]) => names.map((name) => value[name].toFixed(3)).join(", ");
  if (id === "gps") {
    return [
      ["Latitude", `${value.lat.toFixed(6)}°`],
      ["Longitude", `${value.lon.toFixed(6)}°`],
    ];
  }
  if (id === "battery") {
    return [
      ["Voltage", `${value.voltage.toFixed(2)} V`],
      ["Charge", `${value.percent.toFixed(1)} %`],
    ];
  }
  return [
    ["Acceleration x, y, z", `${list(["ax", "ay", "az"])} m/s²`],
    ["Rotation x, y, z", `${list(["gx", "gy", "gz"])} rad/s`],
  ];
}

type CardProps = { sensor: Sensor; sinceSnapshot: number; disconnected: boolean; serverTime: string };

export function SensorCard({ sensor, sinceSnapshot, disconnected, serverTime }: CardProps) {
  // With no connection we no longer know the state, so we do not claim one.
  const state = disconnected ? "UNKNOWN" : sensor.state;
  const { name, line, label } = SENSORS[sensor.id];

  return (
    <article className={`card ${state}`}>
      <header>
        <h2>{name}</h2>
        <span className="state">{state.replace("_", " ")}</span>
      </header>
      <dl className="value">
        {sensor.value === null && <dd>No value</dd>}
        {sensor.value &&
          readings(sensor.id, sensor.value).map(([what, text]) => (
            <div key={what}>
              <dt>{what}</dt>
              <dd>{text}</dd>
            </div>
          ))}
      </dl>
      <p>{sensor.age_seconds === null ? "No age" : `Age ${(sensor.age_seconds + sinceSnapshot).toFixed(1)} s`}</p>
      <p>{disconnected ? "No connection to the server" : sensor.reason}</p>
      {sensor.same_value_count >= 3 && (
        <p>
          Same value {Math.min(sensor.same_value_count, sensor.same_value_limit)} of {sensor.same_value_limit}
        </p>
      )}
      <HistoryLine sensorId={sensor.id} field={line} label={label} serverTime={serverTime} />
    </article>
  );
}

const WIDTH = 300;
const HEIGHT = 60;
const WINDOW_MS = 60_000;
const GAP_MS = 1500; // a longer hole in the data is drawn as a hole, not joined up

type LineProps = { sensorId: string; field: string; label: string; serverTime: string };

/** The last 60 seconds of one field, by the time the sensor recorded it. Late points are orange. */
function HistoryLine({ sensorId, field, label, serverTime }: LineProps) {
  const [points, setPoints] = useState<Point[] | null>([]); // null: the last fetch failed

  useEffect(() => {
    let gone = false;
    const load = () =>
      getHistory(sensorId).then(
        (data) => !gone && setPoints(data.points),
        () => !gone && setPoints(null),
      );
    load();
    const timer = window.setInterval(load, 5000);
    return () => {
      gone = true;
      window.clearInterval(timer);
    };
  }, [sensorId]);

  if (points === null) return <p className="history">History unavailable</p>;
  if (points.length === 0) return <p className="history">No readings in the last 60 s</p>;

  const end = Date.parse(serverTime); // the server's clock, not the browser's
  const values = points.map((point) => point.value[field]);
  const low = Math.min(...values);
  const span = Math.max(...values) - low;
  const x = (point: Point) => WIDTH * (1 - (end - Date.parse(point.recorded_at)) / WINDOW_MS);
  const y = (point: Point) => (span === 0 ? HEIGHT / 2 : HEIGHT - 4 - (HEIGHT - 8) * ((point.value[field] - low) / span));
  const path = points
    .map((point, i) => {
      const gap = i === 0 || Date.parse(point.recorded_at) - Date.parse(points[i - 1].recorded_at) > GAP_MS;
      return `${gap ? "M" : "L"}${x(point).toFixed(1)} ${y(point).toFixed(1)}`;
    })
    .join(" ");

  return (
    <figure className="history">
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={`${label} over the last 60 seconds`}>
        <path d={path} />
        {points.map((point) => point.is_late && <circle key={point.recorded_at} cx={x(point)} cy={y(point)} r="1.5" />)}
      </svg>
      <figcaption>{label}, last 60 s (orange: arrived late)</figcaption>
    </figure>
  );
}
