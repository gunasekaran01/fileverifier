import { useEffect, useState } from "react";
import { ApiError, downloadResult, getVerification, startVerification } from "../lib/api.js";
import Alert from "../components/Alert.jsx";
import Icon from "../components/Icon.jsx";
import SeverityTiles from "../components/SeverityTiles.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import StatusStepper from "../components/StatusStepper.jsx";
import UploadZone from "../components/UploadZone.jsx";
import History from "./History.jsx";

const FAST_POLL_MS = 2000;
const SLOW_POLL_MS = 6000; // used while the tab is in the background
const FINISHED = ["done", "failed"];

const OUTPUT_INFO = {
  annotated_pdf: { label: "Annotated PDF", hint: "Your typeset PDF with each issue marked" },
  errors_csv: { label: "Issues (CSV)", hint: "One row per issue, for filtering in a spreadsheet" },
  report_xlsx: { label: "Report (Excel)", hint: "Summary and details in one workbook" },
  summary_md: { label: "Summary (Markdown)", hint: "Plain-text overview of the run" },
};

const GONE_MESSAGE =
  "These results are no longer on the server. Results are kept for a limited time. Upload the files again to create a new report.";

export default function VerifyPage() {
  const [docx, setDocx] = useState(null);
  const [pdf, setPdf] = useState(null);
  const [fileError, setFileError] = useState(null);
  const [jobId, setJobId] = useState(null);
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    let timer;
    const poll = async () => {
      try {
        const next = await getVerification(jobId);
        if (cancelled) return;
        setStatus(next);
        if (!FINISHED.includes(next.status)) {
          timer = setTimeout(poll, document.hidden ? SLOW_POLL_MS : FAST_POLL_MS);
        }
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof ApiError && err.status === 404 ? GONE_MESSAGE : err.message);
      }
    };
    poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [jobId]);

  async function submit(event) {
    event.preventDefault();
    if (!docx || !pdf) {
      setError("Choose both the original DOCX and the typeset PDF before starting.");
      return;
    }
    setError(null);
    setStatus(null);
    setSubmitting(true);
    try {
      const { job_id } = await startVerification(docx, pdf);
      setDocx(null);
      setPdf(null);
      setJobId(job_id);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  function openJob(id) {
    if (id === jobId) return;
    setError(null);
    setStatus(null);
    setJobId(id);
  }

  async function download(key) {
    try {
      await downloadResult(jobId, key, status.outputs[key]);
    } catch (err) {
      setError(err.message);
    }
  }

  const running = Boolean(jobId) && !error && (!status || !FINISHED.includes(status.status));
  const result = status?.result;

  return (
    <div className="page">
      <div className="page-head">
        <h1>Verify a typeset document</h1>
        <p className="muted">
          Compare a typeset PDF with its original DOCX. Both files are only read and never changed.
        </p>
      </div>

      <div className="grid">
        <section className="panel" aria-labelledby="upload-title">
          <header className="panel-head">
            <h2 id="upload-title">Upload</h2>
            <span className="muted small">Two files</span>
          </header>

          <form onSubmit={submit} className="stack">
            <UploadZone
              label="Original DOCX"
              accept=".docx"
              hint="The source document as written"
              file={docx}
              disabled={submitting || running}
              onFile={(file, message) => {
                setDocx(file);
                setFileError(message);
              }}
            />
            <UploadZone
              label="Typeset PDF"
              accept=".pdf"
              hint="The PDF produced from that document"
              file={pdf}
              disabled={submitting || running}
              onFile={(file, message) => {
                setPdf(file);
                setFileError(message);
              }}
            />
            {fileError && <Alert tone="error">{fileError}</Alert>}
            <button
              type="submit"
              className="btn btn-primary btn-block"
              disabled={submitting || running || !docx || !pdf}
            >
              {submitting ? "Uploading…" : "Start verification"}
            </button>
          </form>

          {error && !status && <Alert tone="error">{error}</Alert>}
        </section>

        <section className="panel" aria-labelledby="result-title">
          <header className="panel-head">
            <h2 id="result-title">Result</h2>
            {status && <StatusBadge status={status.status} />}
          </header>

          {!status && !error && (
            <div className="empty">
              <span className="empty-icon">
                <Icon name="shield" size={28} />
              </span>
              <p className="empty-title">No verification running</p>
              <p className="muted small">Progress and results appear here. Your originals are never modified.</p>
            </div>
          )}

          {error && status && <Alert tone="error">{error}</Alert>}

          {status && (
            <>
              <StatusStepper status={status.status} stage={status.stage} />

              {status.status === "failed" && <Alert tone="error">{status.error}</Alert>}

              {status.status === "done" && result && (
                <>
                  <SeverityTiles total={result.error_count} counts={result.severity_counts} />

                  <h3 className="subhead">Downloads</h3>
                  <ul className="download-list">
                    {Object.keys(status.outputs).map((key) => (
                      <li key={key}>
                        <button type="button" className="download" onClick={() => download(key)}>
                          <span className="download-icon">
                            <Icon name="download" size={18} />
                          </span>
                          <span className="download-text">
                            <strong>{OUTPUT_INFO[key]?.label || key}</strong>
                            <span className="muted small">{OUTPUT_INFO[key]?.hint}</span>
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>

                  {result.warnings?.length > 0 && (
                    <details className="warnings">
                      <summary>Warnings and limits ({result.warnings.length})</summary>
                      <ul>
                        {result.warnings.map((warning, i) => (
                          <li key={i}>{warning}</li>
                        ))}
                      </ul>
                    </details>
                  )}
                </>
              )}
            </>
          )}
        </section>
      </div>

      <History refreshKey={`${jobId}:${status?.status}`} onOpen={openJob} activeJobId={jobId} />
    </div>
  );
}
