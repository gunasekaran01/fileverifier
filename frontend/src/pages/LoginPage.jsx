import { useState } from "react";
import { supabase } from "../lib/supabase.js";
import Alert from "../components/Alert.jsx";
import Icon from "../components/Icon.jsx";

export default function LoginPage() {
  const [mode, setMode] = useState("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    const action =
      mode === "signin"
        ? supabase.auth.signInWithPassword({ email, password })
        : supabase.auth.signUp({ email, password });
    const { error, data } = await action;
    setBusy(false);
    if (error) {
      setMessage({ tone: "error", text: error.message });
    } else if (mode === "signup" && !data.session) {
      setMessage({ tone: "info", text: "Check your email to confirm your account, then sign in." });
    }
  }

  const signingIn = mode === "signin";

  return (
    <div className="auth">
      <section className="panel auth-card">
        <div className="auth-head">
          <span className="auth-icon">
            <Icon name="shield" size={24} />
          </span>
          <h1>{signingIn ? "Sign in" : "Create your account"}</h1>
          <p className="muted small">Verify typeset documents against their originals.</p>
        </div>

        <form onSubmit={submit} className="stack">
          <label className="field">
            <span>Email</span>
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
          </label>
          <label className="field">
            <span>Password</span>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={6}
              autoComplete={signingIn ? "current-password" : "new-password"}
            />
          </label>
          <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
            {busy ? "Please wait…" : signingIn ? "Sign in" : "Create account"}
          </button>
        </form>

        {message && <Alert tone={message.tone}>{message.text}</Alert>}

        <button
          type="button"
          className="btn btn-link btn-block"
          onClick={() => {
            setMessage(null);
            setMode(signingIn ? "signup" : "signin");
          }}
        >
          {signingIn ? "No account? Create one" : "Have an account? Sign in"}
        </button>
      </section>
    </div>
  );
}
