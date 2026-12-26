// The fault simulator: a small picture of the boat, its sensors and the link, with things to break.

import { useEffect, useState } from "react";
import { explain, setFault, type Alert, type Fault, type Sensor } from "../api";
import { SENSORS } from "../labels";
import { Icon } from "./Icon";

// How long the alert usually takes to appear.
const WAIT: Record<Sensor["id"], { silent: string; frozen: string }> = {
  gps: { silent: "about 3 s", frozen: "about 9 s" },
  battery: { silent: "about 3 s", frozen: "up to 29 s" },
  imu: { silent: "under 1 s", frozen: "about 1 s" },
};

type Props = {
  active: Fault[] | null; // null when we do not know what the simulator is doing
  alerts: Alert[];
  onClose: () => void;
};

export function FaultPanel({ active, alerts, onClose }: Props) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const locked = active === null || busy;

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const isOn = (sensor: string | null, fault: string) =>
    active?.some((f) => f.sensor === sensor && f.fault === fault) ?? false;
  const hasAlert = (sensor: string, type: string) =>
    alerts.some((a) => a.sensor_id === sensor && a.type === type && !a.resolved_at);

  /** Sends one or more commands, one after the other. */
  async function send(faults: Fault[], action: "start" | "stop") {
    setError("");
    setBusy(true);
    try {
      for (const { sensor, fault } of faults) await setFault(sensor, fault, action);
    } catch (problem) {
      setError(explain(problem));
    }
    setBusy(false);
  }

  function faultSwitch(sensor: Sensor["id"], fault: "silent" | "frozen", label: string, what: string) {
    const on = isOn(sensor, fault);
    const wait = WAIT[sensor][fault];
    const hint = !on ? what : hasAlert(sensor, fault) ? "Alert raised" : `Waiting for the alert (${wait})`;
    return (
      <button
        role="switch"
        aria-checked={on}
        aria-label={`${SENSORS[sensor].name}: ${label}`}
        className="switch"
        disabled={locked}
        onClick={() => send([{ sensor, fault }], on ? "stop" : "start")}
      >
        <span>
          {label}
          <small>{hint}</small>
        </span>
        <i />
      </button>
    );
  }

  const cut = isOn(null, "link_drop");
  const link = [{ sensor: null, fault: "link_drop" }];
  return (
    <aside className="faults" aria-label="Fault simulator">
      <header>
        <h2>Fault simulator</h2>
        <button className="bare" onClick={onClose} aria-label="Close the fault simulator">
          <Icon name="close" />
        </button>
      </header>
      <p className="soft">Break something on the simulated boat, then watch the console notice.</p>
      {active === null && <p className="error">Cannot tell what the simulator is doing right now.</p>}
      {error && <p className="error" role="alert">{error}</p>}

      <div className="place">
        <h3>
          <Icon name="boat" /> Boat
        </h3>
        {(Object.keys(SENSORS) as Sensor["id"][]).map((sensor) => (
          <div className="sensor" key={sensor}>
            <h4>
              <Icon name={SENSORS[sensor].icon} /> {SENSORS[sensor].name}
            </h4>
            {faultSwitch(sensor, "silent", "Go silent", "Stops sending")}
            {faultSwitch(sensor, "frozen", "Freeze", "Repeats its last value")}
          </div>
        ))}
      </div>

      <div className={`link ${active === null ? "unknown" : cut ? "cut" : ""}`}>
        <div className="cable" />
        <div>
          <button disabled={locked} onClick={() => send(link, cut ? "stop" : "start")}>
            {cut ? "Reconnect the link" : "Cut the link"}
          </button>
          <p className="soft">
            {cut
              ? "Readings are piling up on the boat. Reconnect after 10 s or more to see them arrive late."
              : "Everything goes silent. Old readings arrive in a burst when you reconnect."}
          </p>
        </div>
      </div>

      <div className="place">
        <h3>
          <Icon name="shore" /> Shore: this console
        </h3>
      </div>

      {active !== null && active.length > 0 && (
        <button className="primary" disabled={locked} onClick={() => send(active, "stop")}>
          Stop all faults ({active.length})
        </button>
      )}
    </aside>
  );
}
