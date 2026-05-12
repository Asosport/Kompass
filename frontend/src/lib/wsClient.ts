/**
 * Audio WebSocket client for Kompass.
 *
 * Wire format committed for the `/ws/audio/{meeting_id}` endpoint that the
 * backend agent will implement against. Every frame on the socket is a
 * single binary message laid out as:
 *
 *   offset  type     field
 *   0       uint8    sourceLabel       0 = consultant, 1 = client
 *   1       uint32   seqNumber         big-endian, monotonic per source
 *   5       uint32   sampleCountN      big-endian, number of int16 samples
 *   9       int16[N] pcm               16 kHz mono, little-endian (host order)
 *
 * The PCM payload is written via `Int16Array`, which uses platform byte
 * order. Every supported target (Chrome / Edge on x86 / ARM) is little-
 * endian, so this matches the spec without byte-by-byte serialisation.
 *
 * The client is intentionally tiny: connect, send, close. No queue, no
 * retries. If the socket is not open when `send()` is called the frame is
 * dropped and a single warning is emitted (callers can also read
 * `status` to surface a banner).
 */

export type SourceLabel = 0 | 1;

export type WsStatus = "idle" | "connecting" | "open" | "closed" | "error";

const HEADER_SIZE = 9;

export class AudioWsClient {
  private ws: WebSocket | null = null;
  private seqByLabel: Record<SourceLabel, number> = { 0: 0, 1: 0 };
  private droppedWarned = false;
  private statusListener: ((status: WsStatus) => void) | null = null;
  private _status: WsStatus = "idle";

  constructor(private url: string) {}

  get status(): WsStatus {
    return this._status;
  }

  onStatus(listener: (status: WsStatus) => void): void {
    this.statusListener = listener;
  }

  connect(): void {
    if (this.ws && this.ws.readyState <= WebSocket.OPEN) {
      return;
    }
    this.setStatus("connecting");
    try {
      this.ws = new WebSocket(this.url);
    } catch (err) {
      this.setStatus("error");
      throw err;
    }
    this.ws.binaryType = "arraybuffer";
    this.ws.onopen = () => this.setStatus("open");
    this.ws.onclose = () => this.setStatus("closed");
    this.ws.onerror = () => this.setStatus("error");
  }

  send(pcm: Int16Array, sourceLabel: SourceLabel): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      if (!this.droppedWarned) {
        this.droppedWarned = true;
        console.warn(
          "[Kompass] WS not open; dropping audio frames. Status:",
          this._status
        );
      }
      return;
    }
    const seq = this.seqByLabel[sourceLabel]++;
    const buf = new ArrayBuffer(HEADER_SIZE + pcm.byteLength);
    const view = new DataView(buf);
    view.setUint8(0, sourceLabel);
    view.setUint32(1, seq, false);
    view.setUint32(5, pcm.length, false);
    new Int16Array(buf, HEADER_SIZE).set(pcm);
    this.ws.send(buf);
  }

  close(): void {
    if (this.ws) {
      try {
        this.ws.close();
      } catch {
        // ignore — close is best-effort during teardown
      }
      this.ws = null;
    }
    this.seqByLabel = { 0: 0, 1: 0 };
    this.droppedWarned = false;
    this.setStatus("closed");
  }

  private setStatus(next: WsStatus): void {
    this._status = next;
    this.statusListener?.(next);
  }
}

export function meetingAudioUrl(baseUrl: string, meetingId: string): string {
  const trimmed = baseUrl.replace(/\/$/, "");
  return `${trimmed}/${encodeURIComponent(meetingId)}`;
}
