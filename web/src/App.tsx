import { useCallback, useEffect, useState } from "react";
import { logOut, me, type User } from "./api";
import { AlertList, FaultPanel, Login, SensorCard } from "./components";
import { useLive } from "./useLive";

export function App() {
  const [user, setUser] = useState<User | null | "checking">("checking");
  const loggedOut = useCallback(() => setUser(null), []);

  useEffect(() => {
    me().then(setUser, loggedOut);
  }, [loggedOut]);

  if (user === "checking") return <p>Loading…</p>;
  if (user === null) return <Login onLogin={setUser} />;
  return <Dashboard user={user} onLoggedOut={loggedOut} />;
}

function Dashboard({ user, onLoggedOut }: { user: User; onLoggedOut: () => void }) {
  const { snapshot, alerts, connected, disconnected, sinceSnapshot } = useLive(onLoggedOut);
  const [problem, setProblem] = useState("");

  async function leave() {
    try {
      await logOut();
      onLoggedOut();
    } catch {
      setProblem("Could not log out: the server cannot be reached.");
    }
  }

  return (
    <>
      <header className="top">
        <strong>Sounding</strong>
        <span>{connected ? "Connected" : disconnected ? "Disconnected" : "Connecting…"}</span>
        <span className="who">
          {user.username} ({user.role})
        </span>
        <button onClick={leave}>Logout</button>
      </header>
      {problem && <p className="error">{problem}</p>}
      {disconnected && <p className="disconnected">CONSOLE DISCONNECTED - values are not live</p>}

      {!disconnected && snapshot?.link === "possible_link_loss" && <p className="banner">Possible link loss</p>}
      {!disconnected && snapshot?.link === "catching_up" && <p className="banner">Catching up on old readings</p>}

      <main className={disconnected ? "stale" : ""}>
        {!snapshot && <p>Waiting for data…</p>}
        <section className="cards">
          {snapshot?.sensors.map((sensor) => (
            <SensorCard
              key={sensor.id}
              sensor={sensor}
              sinceSnapshot={sinceSnapshot}
              disconnected={disconnected}
              serverTime={snapshot.server_time}
            />
          ))}
        </section>
        <AlertList alerts={alerts} isOperator={user.role === "operator"} />
        {user.role === "operator" && (
          <FaultPanel active={disconnected ? null : (snapshot?.active_faults ?? null)} />
        )}
      </main>
    </>
  );
}
