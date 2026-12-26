import { useEffect, useState } from "react";

type Sensor = { id: string; value: Record<string, number>; age_seconds: number };

export function App() {
  const [sensors, setSensors] = useState<Sensor[]>([]);

  useEffect(() => {
    const timer = setInterval(async () => {
      try {
        const response = await fetch("/sensors");
        if (response.ok) setSensors((await response.json()).sensors);
      } catch {
        setSensors([]); // never leave an old value on screen looking current
      }
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  return (
    <main>
      <h1>Sounding</h1>
      {sensors.length === 0 && <p>No data</p>}
      {sensors.map((sensor) => (
        <p key={sensor.id}>
          {sensor.id}: {JSON.stringify(sensor.value)} (age {sensor.age_seconds} s)
        </p>
      ))}
    </main>
  );
}
