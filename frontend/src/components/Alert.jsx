import Icon from "./Icon.jsx";

const ICONS = { error: "alert", info: "report", success: "check" };

export default function Alert({ tone = "error", children }) {
  return (
    <div className={`alert alert-${tone}`} role={tone === "error" ? "alert" : "status"}>
      <Icon name={ICONS[tone]} size={18} />
      <div>{children}</div>
    </div>
  );
}
