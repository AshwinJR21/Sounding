import { useCallback, useEffect, useState } from "react";
import { explain, logOut, me, type User } from "./api";
import { AlertList } from "./components/AlertList";
import { FaultPanel } from "./components/FaultPanel";
import { Icon } from "./components/Icon";
import { Login } from "./components/Login";
import { SensorCard } from "./components/SensorCard";
import { Verdict } from "./components/Verdict";
import { STATES, type State } from "./labels";
import { useLive } from "./useLive";

export function App() {
  const [user, setUser] = useState<User | null | "checking">("checking");
  const loggedOut = useCallback(() => setUser(null), []);

  useEffect(() => {
    me().then(setUser, loggedOut);
  }, [loggedOut]);

  if (user === "checking") return null;
  if (user === null) {
    return (
      <>
        <header className="top">
          <span className="end">
            <ThemeButton />
          </span>
        </header>
        <Login onLogin={setUser} />
      </>
    );
  }
  return <Dashboard user={user} onLoggedOut={loggedOut} />;
}

/** Switches between dark and light, and remembers the choice. main.tsx applies it at start. */
function ThemeButton() {
  const root = document.documentElement;
  const [theme, setTheme] = useState(root.dataset.theme);
  const other = theme === "light" ? "dark" : "light";

  function change() {
    root.dataset.theme = other;
    localStorage.setItem("theme", other);
    setTheme(other);
  }

  return (
    <button className="bare" onClick={change} aria-label={`Use the ${other} theme`} title={`Use the ${other} theme`}>
      <Icon name={other === "light" ? "sun" : "moon"} />
    </button>
  );
}

function Dashboard({ user, onLoggedOut }: { user: User; onLoggedOut: () => void }) {
  const { snapshot, alerts, connected, disconnected, sinceSnapshot } = useLive(onLoggedOut);
  const [problem, setProblem] = useState("");
  const [showFaults, setShowFaults] = useState(false);
  const closeFaults = useCallback(() => setShowFaults(false), []);
  const isOperator = user.role === "operator";
  const activeFaults = disconnected ? null : (snapshot?.active_faults ?? null);

  async function leave() {
    try {
      await logOut();
      onLoggedOut();
    } catch (error) {
      setProblem(`Could not log out. ${explain(error)}`);
    }
  }

  return (
    <>
      <header className="top">
        <strong className="brand">
          <Icon name="sounding" /> Sounding
        </strong>
        <span className={connected ? "connection on" : "connection"}>
          {connected ? "Connected" : disconnected ? "Disconnected" : "Connecting…"}
        </span>
        {isOperator && (
          <button className="end" aria-expanded={showFaults} onClick={() => setShowFaults(!showFaults)}>
            <Icon name="bolt" /> Fault simulator
            {activeFaults !== null && activeFaults.length > 0 && <span className="count">{activeFaults.length} on</span>}
          </button>
        )}
        <span className={isOperator ? "soft" : "soft end"}>Logged in as {user.role}</span>
        <ThemeButton />
        <button onClick={leave}>Log out</button>
      </header>
      {problem && <p className="error" role="alert">{problem}</p>}

      <div className={showFaults ? "layout with-faults" : "layout"}>
        <main>
          <Verdict snapshot={snapshot} disconnected={disconnected} />
          <div className={disconnected ? "stale" : ""}>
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
            <StateGuide />
            <AlertList alerts={alerts} isOperator={isOperator} connected={connected} />
          </div>
        </main>
        {isOperator && showFaults && <FaultPanel active={activeFaults} alerts={alerts} onClose={closeFaults} />}
      </div>
    </>
  );
}

function StateGuide() {
  const shown: State[] = ["LIVE", "DELAYED", "FROZEN", "SILENT"];
  return (
    <details className="guide">
      <summary>What do LIVE, DELAYED, FROZEN and SILENT mean?</summary>
      <dl>
        {shown.map((state) => (
          <div key={state} className={state}>
            <dt className="state">
              <Icon name={STATES[state].icon} /> {state}
            </dt>
            <dd>{STATES[state].meaning}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
