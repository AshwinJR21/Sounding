import { type SyntheticEvent, useState } from "react";
import { ApiError, logIn, type User } from "./api";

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
