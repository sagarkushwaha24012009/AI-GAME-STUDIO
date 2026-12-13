/**
 * UAGS HTTP API Client with Tauri IPC sidecar bootstrap (Ch. 9, Ch. 11).
 * Bearer token stays strictly in memory — never persisted to localStorage.
 */

export interface ApiMeta {
  request_id: string;
  timestamp: string;
}

export class UagsApiError extends Error {
  code: string;
  hint: string;
  details: Record<string, unknown>;
  status: number;

  constructor(
    code: string,
    message: string,
    hint = "",
    details: Record<string, unknown> = {},
    status = 400
  ) {
    super(message);
    this.name = "UagsApiError";
    this.code = code;
    this.hint = hint;
    this.details = details;
    this.status = status;
  }
}

export interface SidecarEndpoint {
  baseUrl: string;
  token: string;
}

let inMemoryEndpoint: SidecarEndpoint = {
  baseUrl: (import.meta.env.VITE_UAGS_API_URL as string | undefined) || "http://127.0.0.1:0",
  token: "",
};

export function setEndpoint(next: SidecarEndpoint): void {
  inMemoryEndpoint = {
    baseUrl: next.baseUrl.replace(/\/+$/, ""),
    token: next.token,
  };
}

export function getEndpoint(): SidecarEndpoint {
  return inMemoryEndpoint;
}

export async function bootstrapFromTauri(): Promise<SidecarEndpoint | null> {
  const tauri = (window as unknown as {
    __TAURI_INTERNALS__?: { invoke?: (cmd: string, args?: unknown) => Promise<unknown> };
  }).__TAURI_INTERNALS__;

  if (!tauri || typeof tauri.invoke !== "function") {
    return null;
  }
  const res = (await tauri.invoke("get_sidecar_endpoint")) as {
    base_url: string;
    token: string;
  };
  if (res && res.base_url && res.token) {
    const ep = { baseUrl: res.base_url.replace(/\/+$/, ""), token: res.token };
    setEndpoint(ep);
    return ep;
  }
  return null;
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const ep = getEndpoint();
  if (!ep.baseUrl || ep.baseUrl.endsWith(":0") || !ep.token) {
    throw new UagsApiError(
      "UAGS-AUTH-001",
      "Backend session endpoint or token is not connected",
      "Connect to running sidecar or launch inside the desktop shell.",
      {},
      401
    );
  }

  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${ep.token}`);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${ep.baseUrl}${path}`, {
    ...init,
    headers,
  });

  const text = await response.text();
  let parsed: Record<string, unknown> = {};
  if (text) {
    try {
      parsed = JSON.parse(text) as Record<string, unknown>;
    } catch {
      throw new UagsApiError("UAGS-GEN-008", "Invalid JSON from backend", "", { raw: text }, response.status);
    }
  }

  if (!response.ok || parsed.error) {
    const err = (parsed.error || {}) as Record<string, unknown>;
    throw new UagsApiError(
      String(err.code || "UAGS-GEN-008"),
      String(err.message || `HTTP ${response.status}`),
      String(err.hint || ""),
      (err.details as Record<string, unknown>) || {},
      response.status
    );
  }

  return parsed.data as T;
}
