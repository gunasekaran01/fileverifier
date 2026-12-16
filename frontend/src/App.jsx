import { useEffect, useState } from "react";
import { supabase, supabaseConfigured } from "./lib/supabase.js";
import Alert from "./components/Alert.jsx";
import Icon from "./components/Icon.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import VerifyPage from "./pages/VerifyPage.jsx";

export default function App() {
  const [session, setSession] = useState(null);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    if (!supabaseConfigured) {
      setChecked(true);
      return;
    }
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setChecked(true);
    });
    const { data } = supabase.auth.onAuthStateChange((_event, next) => setSession(next));
    return () => data.subscription.unsubscribe();
  }, []);

  if (!supabaseConfigured) {
    return (
      <div className="auth">
        <section className="panel auth-card">
          <h1>Not configured</h1>
          <Alert tone="error">
            Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in frontend/.env, then restart the dev server.
          </Alert>
        </section>
      </div>
    );
  }
  if (!checked) return null;

  return (
    <>
      <header className="app-header">
        <div className="container app-header-inner">
          <div className="brand">
            <span className="brand-mark">
              <Icon name="report" size={18} />
            </span>
            <div>
              <div className="brand-name">Typesetting QA</div>
              <div className="brand-sub">Typeset verification</div>
            </div>
          </div>
          {session && (
            <div className="header-actions">
              <span className="user-chip" title={session.user?.email}>
                {session.user?.email}
              </span>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => supabase.auth.signOut()}>
                <Icon name="logout" size={16} />
                Sign out
              </button>
            </div>
          )}
        </div>
      </header>
      <main className="container">{session ? <VerifyPage /> : <LoginPage />}</main>
      <footer className="app-footer container">
        Source files are read-only. Results are written as new files.
      </footer>
    </>
  );
}
