import Icon from "./Icon.jsx";

export default function SetupCheck({ result }) {
  return (
    <div className="setup">
      <p className={result.ok ? "setup-summary is-ok" : "setup-summary is-fail"}>
        <Icon name={result.ok ? "check" : "alert"} size={18} />
        {result.ok ? "Everything is set up correctly." : "Some setup steps are missing."}
      </p>
      <ul className="setup-list">
        {result.checks.map((check) => (
          <li key={check.name} className={check.ok ? "is-ok" : "is-fail"}>
            <span className="setup-icon">
              <Icon name={check.ok ? "check" : "x"} size={14} />
            </span>
            <div>
              <strong>{check.name}</strong>
              <div className="muted small">{check.detail}</div>
              {check.fix && <div className="setup-fix">{check.fix}</div>}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
