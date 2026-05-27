/**
 * Capture mic via MediaRecorder, decode WebM/Opus in the browser, send 16 kHz PCM over WS.
 * Avoids fragile ScriptProcessor / AudioWorklet graphs on Windows virtual devices.
 */

import type { AudioWsClient, SourceLabel } from "./wsClient";

const TARGET_RATE = 16_000;
const FRAME_SAMPLES = 1600;

function floatToInt16(samples: number[]): Int16Array {
  const out = new Int16Array(samples.length);
  for (let i = 0; i < samples.length; i++) {
    const clipped = samples[i] < -1 ? -1 : samples[i] > 1 ? 1 : samples[i];
    out[i] = clipped < 0 ? clipped * 0x8000 : clipped * 0x7fff;
  }
  return out;
}

function resampleTo16k(channel: Float32Array, sampleRate: number): number[] {
  const step = sampleRate / TARGET_RATE;
  const out: number[] = [];
  let carry = 0;
  for (let i = 0; i < channel.length; i++) {
    carry += 1;
    if (carry < step) continue;
    carry -= step;
    out.push(channel[i]);
  }
  return out;
}

export async function decodeBlobToPcmFrames(
  ctx: AudioContext,
  blob: Blob
): Promise<{ frames: Int16Array[]; peak: number }> {
  const buffer = await blob.arrayBuffer();
  const audioBuffer = await ctx.decodeAudioData(buffer.slice(0));
  const channel = audioBuffer.getChannelData(0);
  const resampled = resampleTo16k(channel, audioBuffer.sampleRate);

  let peak = 0;
  for (let i = 0; i < resampled.length; i++) {
    const abs = Math.abs(resampled[i]);
    if (abs > peak) peak = abs;
  }

  const frames: Int16Array[] = [];
  for (let i = 0; i + FRAME_SAMPLES <= resampled.length; i += FRAME_SAMPLES) {
    frames.push(floatToInt16(resampled.slice(i, i + FRAME_SAMPLES)));
  }
  return { frames, peak };
}

export type MediaRecorderCaptureHandle = {
  stop: () => void;
};

export function startMediaRecorderCapture(
  ctx: AudioContext,
  stream: MediaStream,
  ws: AudioWsClient,
  sourceLabel: SourceLabel,
  onLevel: (peak: number) => void,
  onChunkDecoded: (frameCount: number) => void,
  intervalMs = 2000
): MediaRecorderCaptureHandle {
  const mimeCandidates = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
  ];
  const mimeType = mimeCandidates.find((m) => MediaRecorder.isTypeSupported(m)) ?? "";

  const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
  let stopped = false;

  recorder.ondataavailable = (event) => {
    if (stopped || !event.data.size) return;
    void (async () => {
      try {
        const { frames, peak } = await decodeBlobToPcmFrames(ctx, event.data);
        onLevel(peak);
        for (const frame of frames) {
          ws.send(frame, sourceLabel);
        }
        onChunkDecoded(frames.length);
      } catch (err) {
        console.error("[Kompass] Failed to decode audio chunk:", err);
      }
    })();
  };

  recorder.start(intervalMs);

  return {
    stop: () => {
      stopped = true;
      if (recorder.state !== "inactive") {
        try {
          recorder.stop();
        } catch {
          // ignore
        }
      }
    },
  };
}
