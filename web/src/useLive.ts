// The /live WebSocket: reconnects, and decides whether what is on screen is still live.

import { useEffect, useState } from "react";
import { getAlerts, type Alert, type Snapshot } from "./api";

const STALE_AFTER = 2000; // ms without a snapshot before the screen counts as disconnected
const RETRY_AFTER = 2000;
const CHECK_EVERY = 200;
const LOGGED_OUT = 4401;

export function useLive(onLoggedOut: () => void) {
  const [latest, setLatest] = useState<{ snapshot: Snapshot; at: number } | null>(null);
  const [alerts, setAlerts] = useState(new Map<number, Alert>()); // by id
  const [now, setNow] = useState(() => performance.now());
  const [started] = useState(() => performance.now());

  useEffect(() => {
    let socket: WebSocket | null = null;
    let retry: number | undefined;
    let heardAt = 0; // when this socket last gave a snapshot, or when we began opening it

    function connect() {
      heardAt = performance.now();
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${scheme}://${location.host}/live`);
      const opened = socket;
      socket.onopen = () => {
        setAlerts(new Map()); // they may have changed while we were away
        getAlerts().then(
          // Changes that arrived on the socket meanwhile are newer, so they win.
          ({ alerts }) => {
            if (socket !== opened) return;
            setAlerts((current) => new Map([...alerts.map((a) => [a.id, a] as const), ...current]));
          },
          () => socket === opened && reconnect(),
        );
      };
      socket.onmessage = (event) => {
        const message = JSON.parse(event.data);
        if (message.type === "alert") {
          setAlerts((current) => new Map(current).set(message.alert.id, message.alert));
          return;
        }
        heardAt = performance.now();
        setLatest({ snapshot: message, at: heardAt });
      };
      socket.onclose = (event) => {
        if (event.code === LOGGED_OUT) onLoggedOut();
        else reconnect();
      };
    }

    function drop() {
      if (socket) {
        socket.onopen = socket.onmessage = socket.onclose = null;
        socket.close();
        socket = null;
      }
    }

    function reconnect() {
      drop();
      retry = window.setTimeout(connect, RETRY_AFTER);
    }

    function check() {
      const time = performance.now();
      setNow(time);
      // A connection can stay open and say nothing, so silence alone is enough to give up on it.
      if (socket && time - heardAt > STALE_AFTER) reconnect();
    }

    connect();
    const timer = window.setInterval(check, CHECK_EVERY);
    document.addEventListener("visibilitychange", check); // browsers slow timers in hidden tabs
    return () => {
      window.clearInterval(timer);
      window.clearTimeout(retry);
      document.removeEventListener("visibilitychange", check);
      drop();
    };
  }, [onLoggedOut]);

  return {
    snapshot: latest?.snapshot ?? null,
    alerts: [...alerts.values()],
    connected: latest !== null && now - latest.at < STALE_AFTER,
    disconnected: now - (latest?.at ?? started) >= STALE_AFTER,
    // Seconds since that snapshot, to move ages on between messages. Never the browser's clock time.
    sinceSnapshot: latest ? Math.max(0, now - latest.at) / 1000 : 0,
  };
}
