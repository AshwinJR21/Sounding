import { useState } from "react";
import { acknowledge, explain, type Alert } from "../api";
import { alertTitle } from "../labels";

const SHORT_LIST = 5; // past alerts shown before "Show all"

const clock = (iso: string) => new Date(iso).toLocaleTimeString();

function when(alert: Alert) {
  if (!alert.resolved_at) return `Since ${clock(alert.opened_at)}`;
  const seconds = (Date.parse(alert.resolved_at) - Date.parse(alert.opened_at)) / 1000;
  return `${clock(alert.opened_at)} to ${clock(alert.resolved_at)} (${seconds.toFixed(0)} s)`;
}

type Props = { alerts: Alert[]; isOperator: boolean; connected: boolean };

export function AlertList({ alerts, isOperator, connected }: Props) {
  const [error, setError] = useState("");
  const [showAll, setShowAll] = useState(false);
  const newest = [...alerts].sort((a, b) => b.id - a.id);
  const open = newest.filter((alert) => !alert.resolved_at);
  const past = newest.filter((alert) => alert.resolved_at);

  async function confirm(alertId: number) {
    setError("");
    try {
      await acknowledge(alertId); // the change comes back to us on /live
    } catch (problem) {
      setError(explain(problem));
    }
  }

  const onConfirm = isOperator ? confirm : null;
  return (
    <section className="alerts">
      <h2>
        Open alerts <span className="count">{open.length}</span>
      </h2>
      {error && <p className="error" role="alert">{error}</p>}
      {!connected && <p className="soft">Not up to date: there is no connection to the server.</p>}
      {connected && open.length === 0 && <p className="soft">Nothing is wrong right now.</p>}
      <Rows title="Link: the whole boat is affected" alerts={open.filter((a) => a.is_link)} onConfirm={onConfirm} />
      <Rows title="Sensors" alerts={open.filter((a) => !a.is_link)} onConfirm={onConfirm} />

      <h2>
        Past alerts <span className="count">{past.length}</span>
      </h2>
      {past.length === 0 && <p className="soft">None yet.</p>}
      <Rows alerts={showAll ? past : past.slice(0, SHORT_LIST)} onConfirm={onConfirm} />
      {past.length > SHORT_LIST && (
        <button onClick={() => setShowAll(!showAll)}>{showAll ? "Show fewer" : `Show all ${past.length}`}</button>
      )}
    </section>
  );
}

type RowsProps = { title?: string; alerts: Alert[]; onConfirm: ((alertId: number) => void) | null };

function Rows({ title, alerts, onConfirm }: RowsProps) {
  if (alerts.length === 0) return null;
  return (
    <>
      {title && <h3>{title}</h3>}
      <ul>
        {alerts.map((alert) => (
          <li key={alert.id} className={alert.resolved_at ? "" : "open"}>
            <div>
              <strong>{alertTitle(alert)}</strong>
              {!title && alert.is_link && <span className="tag">Link</span>}
              <p className="soft">{alert.reason}</p>
            </div>
            <span className="soft">{when(alert)}</span>
            {alert.acknowledged_at ? (
              <span className="soft">
                Acknowledged by {alert.acknowledged_by} at {clock(alert.acknowledged_at)}
              </span>
            ) : onConfirm ? (
              <button onClick={() => onConfirm(alert.id)}>Acknowledge</button>
            ) : (
              <span className="soft">Not acknowledged yet</span>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
