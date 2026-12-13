/**
 * Backend URLs and authenticated fetch. Leave VITE_API_BASE / VITE_WS_URL
 * unset in dev: the Vite proxy forwards /api, /health and /ws to port 8000.
 */

const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");
const WS_BASE = (import.meta.env.VITE_WS_URL || "").replace(/\/$/, "");
const TOKEN_KEY = "kompass_token";

/** Fired whenever the backend answers 401; the AuthGate listens for it. */
export const AUTH_REQUIRED_EVENT = "kompass:auth-required";

export class AuthRequiredError extends Error {
  constructor() {
    super("This Kompass server needs an access token.");
  }
}

export function getToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null): void {
  if (token) {
    window.localStorage.setItem(TOKEN_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_KEY);
  }
}

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

export function meetingUrl(meetingId: string, suffix = ""): string {
  return apiUrl(`/api/meetings/${encodeURIComponent(meetingId)}${suffix}`);
}

/** fetch() with the access token attached. Throws AuthRequiredError on 401. */
export async function apiFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(url, { ...init, headers });
  if (res.status === 401) {
    window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT));
    throw new AuthRequiredError();
  }
  return res;
}

/** The `detail` of a FastAPI error response, or the status text. */
export async function errorDetail(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: unknown; message?: unknown };
    const detail = body.detail ?? body.message;
    if (typeof detail === "string") return detail;
    if (detail) return JSON.stringify(detail);
  } catch {
    /* not JSON */
  }
  return res.statusText || `HTTP ${res.status}`;
}

export function audioWsUrl(meetingId: string): string {
  const base =
    WS_BASE || `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}/ws/audio`;
  const url = `${base}/${encodeURIComponent(meetingId)}`;
  // Browsers cannot set headers on a WebSocket, so the token rides in the query.
  const token = getToken();
  return token ? `${url}?token=${encodeURIComponent(token)}` : url;
}

export function newMeetingId(): string {
  const random = crypto.randomUUID().replace(/-/g, "").slice(0, 12);
  return `mtg-${random}`;
}
