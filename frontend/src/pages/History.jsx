import { useCallback, useEffect, useState } from "react";
import { getSetupCheck, listVerifications } from "../lib/api.js";
import Alert from "../components/Alert.jsx";
import Icon from "../components/Icon.jsx";
import SetupCheck from "../components/SetupCheck.jsx";
import StatusBadge from "../components/StatusBadge.jsx";

export default function History({ refreshKey, onOpen, activeJobId }) {
  const [jobs, setJobs] = useState(null);
  const [error, setError] = useState(null);
  const [setup, setSetup] = useState(null);
  const [checking, setChecking] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      setJobs(await listVerifications());
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  async function runSetupCheck() {
    setChecking(true);
    try {
      setSetup(await getSetupCheck());
    } catch (err) {
      setSetup({ ok: false, checks: [{ name: "Setup check", ok: false, detail: err.message, fix: null }] });
    } finally {
      setChecking(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="history-title">
      <header className="panel-head">
        <h2 id="history-title">Recent verifications</h2>
        <div className="panel-actions">
          <button type="button" className="btn btn-ghost btn-sm" onClick={runSetupCheck} disabled={checking}>
            <Icon name="settings" size={16} />
            {checking ? "Checking…" : "Check setup"}
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={load}>
            <Icon name="refresh" size={16} />
            Refresh
          </button>
        </div>
      </header>

      {setup && (
        <div className="setup-wrap">
          <SetupCheck result={setup} />
        </div>
      )}

      {error && <Alert tone="error">{error}</Alert>}
      {!jobs && !error && <p className="muted">Loading…</p>}

      {jobs?.length === 0 && (
        <div className="empty empty-compact">
          <p className="empty-title">No verifications yet</p>
          <p className="muted small">Completed runs will be listed here.</p>
        </div>
      )}

      {jobs?.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Started</th>
                <th scope="col">Status</th>
                <th scope="col">Issues</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job) => (
                <tr key={job.id} className={job.id === activeJobId ? "is-active" : undefined}>
                  <td>{new Date(job.created_at).toLocaleString()}</td>
                  <td>
                    <StatusBadge status={job.status} />
                  </td>
                  <td className="num">{job.status === "completed" ? job.total_errors : "—"}</td>
                  <td className="table-action">
                    {job.status === "completed" && (
                      <button type="button" className="btn btn-link btn-sm" onClick={() => onOpen(job.id)}>
                        Open
                      </button>
                    )}
                    {job.status === "failed" && (
                      <span className="error-text" title={job.error_message || ""}>
                        {job.error_message}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
