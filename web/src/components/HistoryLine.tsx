import { type PointerEvent, useEffect, useState } from "react";
import { getHistory, type Point, type Sensor } from "../api";
import { SENSORS } from "../labels";

const WIDTH = 300;
const HEIGHT = 64;
const EDGE = 5; // room above and below the line
const WINDOW_MS = 60_000;
const GAP_MS = 1500; // a longer hole in the data is drawn as a hole, not joined up

/** The last 60 seconds of one field, by the time the sensor recorded it. Late points are orange. */
export function HistoryLine({ sensorId, serverTime }: { sensorId: Sensor["id"]; serverTime: string }) {
  const [points, setPoints] = useState<Point[] | null>([]); // null: the last fetch failed
  const [pointer, setPointer] = useState<number | null>(null); // where the mouse is, in drawing units
  const { line, lineName, show } = SENSORS[sensorId];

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

  if (points === null) return <p className="history soft">History unavailable</p>;
  if (points.length === 0) return <p className="history soft">No readings in the last 60 s</p>;

  const end = Date.parse(serverTime); // the server's clock, not the browser's
  const age = (point: Point) => end - Date.parse(point.recorded_at);
  const values = points.map((point) => point.value[line]);
  const low = Math.min(...values);
  const span = Math.max(...values) - low;
  const x = (point: Point) => WIDTH * (1 - age(point) / WINDOW_MS);
  const y = (point: Point) =>
    span === 0 ? HEIGHT / 2 : HEIGHT - EDGE - (HEIGHT - 2 * EDGE) * ((point.value[line] - low) / span);
  const path = points
    .map((point, i) => {
      const gap = i === 0 || Date.parse(point.recorded_at) - Date.parse(points[i - 1].recorded_at) > GAP_MS;
      return `${gap ? "M" : "L"}${x(point).toFixed(1)} ${y(point).toFixed(1)}`;
    })
    .join(" ");

  const distance = (point: Point) => Math.abs(x(point) - pointer!);
  const chosen = pointer === null ? null : points.reduce((a, b) => (distance(b) < distance(a) ? b : a));
  const hasLate = points.some((point) => point.is_late);

  function follow(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    setPointer(((event.clientX - box.left) / box.width) * WIDTH);
  }

  return (
    <figure className="history">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`${lineName} over the last 60 seconds`}
        onPointerMove={follow}
        onPointerLeave={() => setPointer(null)}
      >
        <path d={path} className={sensorId === "imu" ? "dense" : ""} />
        {points.map((point) => point.is_late && <circle key={point.recorded_at} cx={x(point)} cy={y(point)} r="1.5" />)}
        {chosen && <line x1={x(chosen)} x2={x(chosen)} y1="0" y2={HEIGHT} />}
        {chosen && <circle className="chosen" cx={x(chosen)} cy={y(chosen)} r="4" />}
      </svg>
      <figcaption>
        {chosen
          ? `${show(chosen.value[line])}, ${Math.max(0, age(chosen) / 1000).toFixed(0)} s ago${chosen.is_late ? ", arrived late" : ""}`
          : `${lineName}, last 60 s`}
        {!chosen && hasLate && <span className="late">arrived late</span>}
      </figcaption>
    </figure>
  );
}
