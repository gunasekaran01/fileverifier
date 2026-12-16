const SEVERITIES = [
  { key: "critical", label: "Critical", tone: "danger" },
  { key: "major", label: "Major", tone: "warning" },
  { key: "minor", label: "Minor", tone: "info" },
  { key: "needs_manual_review", label: "Needs review", tone: "neutral" },
];

export default function SeverityTiles({ total, counts = {} }) {
  return (
    <div className="kpis">
      <div className="kpi kpi-total">
        <span className="kpi-label">Total issues</span>
        <span className="kpi-value">{total}</span>
      </div>
      {SEVERITIES.map((s) => (
        <div key={s.key} className={`kpi kpi-${s.tone}`}>
          <span className="kpi-label">{s.label}</span>
          <span className="kpi-value">{counts[s.key] ?? 0}</span>
        </div>
      ))}
    </div>
  );
}
