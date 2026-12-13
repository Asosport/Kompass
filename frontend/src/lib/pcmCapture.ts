/**
 * Microphone / tab audio -> 16 kHz mono Int16 frames of ~100 ms.
 *
 * Uses an AudioWorklet (off the main thread) and falls back to the
 * deprecated ScriptProcessor if the worklet module cannot be loaded, or if
 * the worklet loads but produces no frames (seen on some Bluetooth and
 * virtual devices). The worklet emits a frame every 100 ms even in silence,
 * so "no frames at all" means it is not running, not that the room is quiet.
 */

export type CaptureMode = "worklet" | "script-processor";

export type PcmCaptureHandle = {
  mode: CaptureMode;
  stop: () => void;
};

type FrameHandler = (pcm: Int16Array, level: number) => void;

/** How long the worklet gets to deliver its first frame before we give up on it. */
const WORKLET_WATCHDOG_MS = 2500;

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
  onFrame: FrameHandler,
  onModeChange?: (mode: CaptureMode) => void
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
    let gotFrame = false;
    node.port.onmessage = (event: MessageEvent<{ pcm: ArrayBuffer; level: number }>) => {
      gotFrame = true;
      onFrame(new Int16Array(event.data.pcm), event.data.level);
    };
    source.connect(node);
    node.connect(mute);

    let fallback: PcmCaptureHandle | null = null;
    const handle: PcmCaptureHandle = {
      mode: "worklet",
      stop: () => {
        window.clearTimeout(watchdog);
        node.port.onmessage = null;
        if (fallback) {
          fallback.stop();
        } else {
          safeDisconnect(source, node, mute);
        }
      },
    };
    const watchdog = window.setTimeout(() => {
      const trackLive = stream.getAudioTracks().some((t) => t.readyState === "live");
      if (gotFrame || !trackLive || ctx.state !== "running") return;
      console.warn("[Kompass] AudioWorklet produced no audio; switching to ScriptProcessor.");
      node.port.onmessage = null;
      safeDisconnect(node);
      source.disconnect();
      fallback = startScriptProcessor(ctx, source, mute, onFrame);
      handle.mode = fallback.mode;
      onModeChange?.(fallback.mode);
    }, WORKLET_WATCHDOG_MS);
    return handle;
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
