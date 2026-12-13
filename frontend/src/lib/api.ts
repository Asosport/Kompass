/**
 * Backend URLs. Leave VITE_API_BASE / VITE_WS_URL unset in dev: the Vite
 * proxy forwards /api, /health and /ws to the backend on port 8000.
 */

const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");
const WS_BASE = (import.meta.env.VITE_WS_URL || "").replace(/\/$/, "");

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

export function meetingUrl(meetingId: string, suffix: string): string {
  return apiUrl(`/api/meetings/${encodeURIComponent(meetingId)}${suffix}`);
}

export function audioWsUrl(meetingId: string): string {
  const base =
    WS_BASE || `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}/ws/audio`;
  return `${base}/${encodeURIComponent(meetingId)}`;
}

export function newMeetingId(): string {
  const random = crypto.randomUUID().replace(/-/g, "").slice(0, 12);
  return `mtg-${random}`;
}
