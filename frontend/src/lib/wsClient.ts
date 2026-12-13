/**
 * Audio WebSocket client for Kompass.
 *
 * Wire format for the `/ws/audio/{meeting_id}` endpoint (parsed by
 * backend/app/audio_frame.py). Every frame on the socket is a
 * single binary message laid out as:
 *
 *   offset  type     field
 *   0       uint8    sourceLabel       0 = consultant, 1 = client
 *   1       uint32   seqNumber         big-endian, monotonic per source
 *   5       uint32   sampleCountN      big-endian, number of int16 samples
 *   9       int16[N] pcm               16 kHz mono, little-endian (host order)
 */

export type SourceLabel = 0 | 1;

export type WsStatus = "idle" | "connecting" | "open" | "closed" | "error";

export type AudioWsStats = {
  framesSent: number;
  framesDropped: number;
};

const HEADER_SIZE = 9;

export class AudioWsClient {
  private ws: WebSocket | null = null;
  private seqByLabel: Record<SourceLabel, number> = { 0: 0, 1: 0 };
  private droppedWarned = false;
  private statusListener: ((status: WsStatus) => void) | null = null;
  private statsListener: ((stats: AudioWsStats) => void) | null = null;
  private _status: WsStatus = "idle";
  private openPromise: Promise<void> | null = null;
  private framesSent = 0;
  private framesDropped = 0;

  constructor(private url: string) {}

  get status(): WsStatus {
    return this._status;
  }

  get stats(): AudioWsStats {
    return { framesSent: this.framesSent, framesDropped: this.framesDropped };
  }

  onStatus(listener: (status: WsStatus) => void): void {
    this.statusListener = listener;
  }

  onStats(listener: (stats: AudioWsStats) => void): void {
    this.statsListener = listener;
  }

  connect(): void {
    if (this.ws && this.ws.readyState <= WebSocket.OPEN) {
      return;
    }
    this.setStatus("connecting");
    this.openPromise = new Promise<void>((resolve, reject) => {
      try {
        this.ws = new WebSocket(this.url);
      } catch (err) {
        this.setStatus("error");
        reject(err);
        return;
      }
      this.ws.binaryType = "arraybuffer";
      this.ws.onopen = () => {
        this.droppedWarned = false;
        this.setStatus("open");
        resolve();
      };
      this.ws.onclose = () => this.setStatus("closed");
      this.ws.onerror = () => {
        this.setStatus("error");
        reject(new Error("Audio WebSocket connection failed"));
      };
    });
  }

  async waitForOpen(timeoutMs = 15000): Promise<void> {
    if (this.ws?.readyState === WebSocket.OPEN) {
      return;
    }
    if (!this.openPromise) {
      this.connect();
    }
    const timeout = new Promise<never>((_, reject) => {
      window.setTimeout(
        () => reject(new Error("Audio WebSocket timed out — is the backend running?")),
        timeoutMs
      );
    });
    await Promise.race([this.openPromise!, timeout]);
  }

  send(pcm: Int16Array, sourceLabel: SourceLabel): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      this.framesDropped += 1;
      this.emitStats();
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
    // The 9-byte header leaves the samples at an odd offset, where an
    // Int16Array view is illegal; copy the raw (little-endian) bytes instead.
    new Uint8Array(buf, HEADER_SIZE).set(new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength));
    this.ws.send(buf);
    this.framesSent += 1;
    this.emitStats();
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
    this.openPromise = null;
    this.setStatus("closed");
  }

  private emitStats(): void {
    this.statsListener?.(this.stats);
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
