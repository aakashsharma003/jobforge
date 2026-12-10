// The JobForge backend: its address and access token come from the desktop shell (Tauri), which started it.
// Outside Tauri (UI work in a browser), VITE_API and VITE_TOKEN point at a `jobforge serve` you started yourself.

export interface Backend {
  base: string;
  token: string;
}

let backend: Backend | null = null;

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export const inTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export async function connect(): Promise<Backend> {
  if (backend) return backend;
  if (inTauri()) {
    const { invoke } = await import("@tauri-apps/api/core");
    backend = await invoke<Backend>("backend_info");
  } else {
    backend = {
      base: (import.meta.env.VITE_API as string | undefined) ?? "http://127.0.0.1:8765",
      token: (import.meta.env.VITE_TOKEN as string | undefined) ?? "",
    };
  }
  // The shell reports the backend once it has started; wait until it answers.
  for (let i = 0; i < 120; i++) {
    try {
      const r = await fetch(`${backend.base}/api/health`);
      if (r.ok) return backend;
    } catch {
      /* not up yet */
    }
    await new Promise((res) => setTimeout(res, 500));
  }
  throw new Error("The JobForge backend did not start. Check that JobForge is installed (jobforge serve).");
}

export function current(): Backend {
  if (!backend) throw new Error("not connected yet");
  return backend;
}

/** A backend file (a screenshot) as an <img> source: the token goes in the query, as images cannot send headers. */
export function fileUrl(path: string | null | undefined): string {
  if (!path || !backend) return "";
  return `${backend.base}${path}?token=${encodeURIComponent(backend.token)}`;
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { base, token } = current();
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  let body = init.body;
  if (init.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json);
  }
  const r = await fetch(`${base}${path}`, { ...init, headers, body });
  if (!r.ok) {
    let detail = r.statusText;
    try {
      const j = await r.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* not JSON */
    }
    throw new ApiError(r.status, detail || `HTTP ${r.status}`);
  }
  return (await r.json()) as T;
}

export const post = <T>(path: string, json?: unknown) => api<T>(path, { method: "POST", json: json ?? {} });
export const put = <T>(path: string, json: unknown) => api<T>(path, { method: "PUT", json });
export const patch = <T>(path: string, json: unknown) => api<T>(path, { method: "PATCH", json });
export const del = <T>(path: string) => api<T>(path, { method: "DELETE" });

export async function openExternal(target: string): Promise<void> {
  if (inTauri()) {
    const opener = await import("@tauri-apps/plugin-opener");
    if (/^https?:\/\//.test(target)) await opener.openUrl(target);
    else await opener.openPath(target);
  } else {
    window.open(target, "_blank", "noopener");
  }
}
