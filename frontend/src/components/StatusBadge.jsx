const TONES = {
  done: ["success", "Completed"],
  completed: ["success", "Completed"],
  failed: ["danger", "Failed"],
  queued: ["neutral", "Queued"],
  running: ["info", "Running"],
  processing: ["info", "Running"],
};

export default function StatusBadge({ status }) {
  const [tone, label] = TONES[status] || ["neutral", status || "Unknown"];
  return <span className={`badge badge-${tone}`}>{label}</span>;
}
