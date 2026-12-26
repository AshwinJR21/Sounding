// HTTP calls to the API, and the shapes of what it sends.

export type User = { username: string; role: "viewer" | "operator" };

export type Sensor = {
  id: "gps" | "battery" | "imu";
  value: Record<string, number> | null;
  age_seconds: number | null;
  state: "NO_DATA" | "SILENT" | "DELAYED" | "FROZEN" | "LIVE";
  reason: string;
  same_value_count: number;
  same_value_limit: number;
};

export type Fault = { sensor: string | null; fault: string };

export type Snapshot = {
  type: "snapshot";
  server_time: string;
  sensors: Sensor[];
  link: "ok" | "catching_up" | "possible_link_loss";
  active_faults: Fault[] | null;
};

export type Alert = {
  id: number;
  sensor_id: string;
  type: "silent" | "frozen" | "burst";
  reason: string;
  is_link: boolean;
  opened_at: string;
  resolved_at: string | null;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
};

export type Point = { recorded_at: string; value: Record<string, number>; is_late: boolean };

export class ApiError extends Error {}

/** What to tell the user when a call fails. */
export const explain = (problem: unknown) =>
  problem instanceof ApiError ? problem.message : "Cannot reach the server.";

async function request<T>(path: string, method = "GET", body?: object): Promise<T> {
  const response = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(data?.error?.message ?? `The server answered ${response.status}.`);
  return data as T;
}

export const me = () => request<User>("/auth/me");
export const logIn = (username: string, password: string) =>
  request<User>("/auth/login", "POST", { username, password });
export const logOut = () => request("/auth/logout", "POST");
export const getHistory = (sensorId: string) =>
  request<{ points: Point[] }>(`/sensors/${sensorId}/history?seconds=60`);
export const getAlerts = () => request<{ alerts: Alert[] }>("/alerts");
export const acknowledge = (alertId: number) => request<Alert>(`/alerts/${alertId}/acknowledge`, "POST");
export const setFault = (sensor: string | null, fault: string, action: "start" | "stop") =>
  request("/simulator/faults", "POST", sensor ? { sensor, fault, action } : { fault, action });
