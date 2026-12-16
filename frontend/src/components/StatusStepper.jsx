import Icon from "./Icon.jsx";

const STEPS = [
  { key: "extracting", label: "Reading both documents" },
  { key: "comparing", label: "Comparing content and structure" },
  { key: "writing", label: "Writing annotated PDF and reports" },
  { key: "checking", label: "Confirming sources were not changed" },
];

// Which step is in progress. Done means every step is complete.
function activeIndex(status, stage) {
  if (status === "done") return STEPS.length;
  if (status === "queued" || !stage) return 0;
  const index = STEPS.findIndex((s) => s.key === stage);
  return index === -1 ? 0 : index;
}

export default function StatusStepper({ status, stage }) {
  const active = activeIndex(status, stage);
  const failed = status === "failed";

  return (
    <ol className="stepper" aria-label="Verification progress">
      {STEPS.map((step, i) => {
        let state = "pending";
        if (i < active) state = "complete";
        if (i === active && !failed) state = "current";
        if (i === active && failed) state = "failed";
        return (
          <li key={step.key} className={`step step-${state}`} aria-current={state === "current" ? "step" : undefined}>
            <span className="step-marker">
              {state === "complete" && <Icon name="check" size={14} />}
              {state === "failed" && <Icon name="x" size={14} />}
            </span>
            <span className="step-label">{step.label}</span>
          </li>
        );
      })}
    </ol>
  );
}
