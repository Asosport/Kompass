/**
 * Microphone / tab audio -> 16 kHz mono Int16 frames of ~100 ms.
 *
 * Uses an AudioWorklet (off the main thread) and falls back to the
 * deprecated ScriptProcessor only if the worklet module cannot be loaded.
 */

export type PcmCaptureHandle = {
  mode: "worklet" | "script-processor";
  stop: () => void;
};

type FrameHandler = (pcm: Int16Array, level: number) => void;

const TARGET_RATE = 16_000;
const FRAME_SAMPLES = 1600; // 100 ms at 16 kHz
const WORKLET_URL = "/audio-worklet/pcm-downsampler.js";

const loadedContexts = new WeakSet<BaseAudioContext>();

async function loadWorklet(ctx: AudioContext): Promise<boolean> {
  if (loadedContexts.has(ctx)) return true;
  if (!ctx.audioWorklet) return false;
  try {
    await ctx.audioWorklet.addModule(WORKLET_URL);
    loadedContexts.add(ctx);
    return true;
  } catch (err) {
    console.warn("[Kompass] AudioWorklet unavailable, using ScriptProcessor fallback.", err);
    return false;
  }
}

export async function startPcmCapture(
  ctx: AudioContext,
  stream: MediaStream,
  onFrame: FrameHandler
): Promise<PcmCaptureHandle> {
  const source = ctx.createMediaStreamSource(stream);
  const mute = ctx.createGain();
  mute.gain.value = 0;
  mute.connect(ctx.destination);

  if (await loadWorklet(ctx)) {
    const node = new AudioWorkletNode(ctx, "pcm-downsampler", {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      channelCount: 1,
      channelCountMode: "explicit",
      channelInterpretation: "speakers",
    });
    node.port.onmessage = (event: MessageEvent<{ pcm: ArrayBuffer; level: number }>) => {
      onFrame(new Int16Array(event.data.pcm), event.data.level);
    };
    source.connect(node);
    node.connect(mute);
    return {
      mode: "worklet",
      stop: () => {
        node.port.onmessage = null;
        safeDisconnect(source, node, mute);
      },
    };
  }

  return startScriptProcessor(ctx, source, mute, onFrame);
}

function startScriptProcessor(
  ctx: AudioContext,
  source: MediaStreamAudioSourceNode,
  mute: GainNode,
  onFrame: FrameHandler
): PcmCaptureHandle {
  const processor = ctx.createScriptProcessor(4096, 1, 1);
  const ratio = ctx.sampleRate / TARGET_RATE;
  const frame = new Int16Array(FRAME_SAMPLES);
  let idx = 0;
  let acc = 0;
  let count = 0;
  let peak = 0;

  processor.onaudioprocess = (event: AudioProcessingEvent) => {
    const input = event.inputBuffer.getChannelData(0);
    for (let i = 0; i < input.length; i++) {
      acc += input[i];
      count += 1;
      if (count < ratio) continue;
      const avg = acc / count; // box filter: crude anti-aliasing before decimation
      acc = 0;
      count = 0;
      const clipped = Math.max(-1, Math.min(1, avg));
      peak = Math.max(peak, Math.abs(clipped));
      frame[idx++] = clipped < 0 ? clipped * 0x8000 : clipped * 0x7fff;
      if (idx === FRAME_SAMPLES) {
        onFrame(frame.slice(), peak);
        idx = 0;
        peak = 0;
      }
    }
  };

  source.connect(processor);
  processor.connect(mute);
  return {
    mode: "script-processor",
    stop: () => {
      processor.onaudioprocess = null;
      safeDisconnect(source, processor, mute);
    },
  };
}

function safeDisconnect(...nodes: AudioNode[]) {
  for (const node of nodes) {
    try {
      node.disconnect();
    } catch {
      // already disconnected
    }
  }
}

export function describeAudioTrack(stream: MediaStream): string {
  const track = stream.getAudioTracks()[0];
  if (!track) return "No audio track";
  return [
    track.label || "Unknown device",
    track.readyState,
    track.enabled ? "enabled" : "disabled",
    track.muted ? "muted" : "unmuted",
  ].join(" · ");
}
