import { type SyntheticEvent, useState } from "react";
import { explain, logIn, type User } from "../api";
import { Icon } from "./Icon";

export function Login({ onLogin }: { onLogin: (user: User) => void }) {
  const [error, setError] = useState("");

  async function submit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      onLogin(await logIn(String(form.get("username")), String(form.get("password"))));
    } catch (problem) {
      setError(explain(problem));
    }
  }

  return (
    <form className="login" onSubmit={submit}>
      <h1>
        <Icon name="sounding" /> Sounding
      </h1>
      <p className="soft">Check before you trust.</p>
      <label>
        Username
        <input name="username" autoComplete="username" autoFocus required />
      </label>
      <label>
        Password
        <input name="password" type="password" autoComplete="current-password" required />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary">Log in</button>
    </form>
  );
}
