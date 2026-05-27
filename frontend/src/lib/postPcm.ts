/** Send 16 kHz mono PCM to the backend (same path as demo inject — no WebSocket). */

const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");

export async function postPcmFrame(
  meetingId: string,
  pcm: Int16Array,
  source: "consultant" | "client"
): Promise<void> {
  const base = API_BASE
    ? `${API_BASE}/api/meetings/${encodeURIComponent(meetingId)}/audio/pcm`
    : `/api/meetings/${encodeURIComponent(meetingId)}/audio/pcm`;
  const url = `${base}?source=${encodeURIComponent(source)}`;
  const body = pcm.buffer.slice(pcm.byteOffset, pcm.byteOffset + pcm.byteLength);

  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(`Audio upload failed (${res.status}): ${text}`);
  }
}
