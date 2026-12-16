import { useRef, useState } from "react";
import Icon from "./Icon.jsx";

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function UploadZone({ label, hint, accept, file, onFile, disabled }) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);

  function take(candidate) {
    if (!candidate || disabled) return;
    if (!candidate.name.toLowerCase().endsWith(accept)) {
      onFile(null, `Choose a ${accept} file for the ${label.toLowerCase()}.`);
      return;
    }
    onFile(candidate, null);
  }

  return (
    <div
      className={`dropzone${dragging ? " is-dragging" : ""}${file ? " has-file" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        take(e.dataTransfer.files[0]);
      }}
    >
      <div className="dropzone-label">{label}</div>
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        hidden
        disabled={disabled}
        onChange={(e) => {
          take(e.target.files[0]);
          e.target.value = "";
        }}
      />
      {file ? (
        <div className="dropzone-file">
          <span className="dropzone-icon">
            <Icon name="file" size={22} />
          </span>
          <div className="dropzone-meta">
            <strong title={file.name}>{file.name}</strong>
            <span className="muted">{formatSize(file.size)}</span>
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            disabled={disabled}
            onClick={() => onFile(null, null)}
          >
            <Icon name="x" size={16} />
            Remove
          </button>
        </div>
      ) : (
        <button
          type="button"
          className="dropzone-empty"
          disabled={disabled}
          onClick={() => inputRef.current?.click()}
        >
          <span className="dropzone-icon">
            <Icon name="upload" size={22} />
          </span>
          <span className="dropzone-title">Drop a {accept.slice(1).toUpperCase()} file here</span>
          <span className="muted">{hint || "or click to browse"}</span>
        </button>
      )}
    </div>
  );
}
