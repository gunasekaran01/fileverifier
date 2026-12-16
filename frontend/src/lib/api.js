import { supabase } from "./supabase.js";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function authHeaders() {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  if (!token) throw new ApiError("Your session has expired. Please sign in again.", 401);
  return { Authorization: `Bearer ${token}` };
}

async function errorFrom(response) {
  try {
    const body = await response.json();
    return body.detail || `Request failed (${response.status})`;
  } catch {
    return `Request failed (${response.status})`;
  }
}

async function request(path, options = {}) {
  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: { ...(await authHeaders()), ...(options.headers || {}) },
  });
  if (!response.ok) throw new ApiError(await errorFrom(response), response.status);
  return response;
}

export async function startVerification(docxFile, pdfFile) {
  const form = new FormData();
  form.append("docx", docxFile);
  form.append("pdf", pdfFile);
  const response = await request("/api/verifications", { method: "POST", body: form });
  return response.json();
}

export async function getVerification(jobId) {
  const response = await request(`/api/verifications/${jobId}`);
  return response.json();
}

export async function listVerifications() {
  const response = await request("/api/verifications");
  return response.json();
}

export async function getSetupCheck() {
  const response = await request("/api/verifications/setup-check");
  return response.json();
}

// The API needs the bearer token, so a plain link cannot download the file.
export async function downloadResult(jobId, key, filename) {
  const response = await request(`/api/verifications/${jobId}/files/${key}`);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
