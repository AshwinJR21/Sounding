// The one sentence at the top that answers "can I trust what I see?"

import type { Sensor, Snapshot } from "../api";
import { SENSORS, STATES, type State } from "../labels";
import { Icon } from "./Icon";

type Answer = { state: State; title: string; detail: string };

const nameOf = (sensor: Sensor) => SENSORS[sensor.id].name;

function answer(snapshot: Snapshot | null, disconnected: boolean): Answer {
  if (disconnected) {
    return {
      state: "UNKNOWN",
      title: "CONSOLE DISCONNECTED - values are not live",
      detail: "This page has lost the server. Trying to reconnect.",
    };
  }
  if (!snapshot) return { state: "UNKNOWN", title: "Connecting…", detail: "Waiting for the first readings." };

  const doubtful = snapshot.sensors.filter((sensor) => sensor.state !== "LIVE");
  if (doubtful.length === 0) {
    return {
      state: "LIVE",
      title: "All readings are live",
      detail:
        snapshot.link === "catching_up"
          ? "Catching up on old readings: they went into the history, not the values below."
          : "You can trust what you see.",
    };
  }
  const state = doubtful[0].state;
  if (snapshot.link === "possible_link_loss") {
    return { state, title: "Possible link loss", detail: "Nothing is arriving from the boat. These are the last values we got." };
  }
  if (snapshot.link === "catching_up") {
    return { state, title: "Catching up on old readings", detail: "Wait for LIVE before you trust a value." };
  }
  const names = doubtful.map(nameOf).join(" or ");
  return {
    state,
    title: doubtful.length === snapshot.sensors.length ? "Do not trust any reading" : `Do not trust ${names}`,
    detail: doubtful.map((sensor) => `${nameOf(sensor)}: ${sensor.reason}`).join(". ") + ".",
  };
}

export function Verdict({ snapshot, disconnected }: { snapshot: Snapshot | null; disconnected: boolean }) {
  const { state, title, detail } = answer(snapshot, disconnected);
  return (
    <section className={`verdict ${state}`}>
      <span className="badge">
        <Icon name={STATES[state].icon} />
      </span>
      <div>
        <h1 role="status">{title}</h1>
        <p className="soft">{detail}</p>
      </div>
    </section>
  );
}
