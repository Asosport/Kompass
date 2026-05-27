/**
 * ScriptProcessor-based PCM capture (16 kHz mono, ~100 ms frames).
 * More reliable than AudioWorklet on some Windows headsets / virtual devices.
 */

export type PcmCaptureHandle = {
  stop: () => void;
};

const TARGET_RATE = 16_000;
const FRAME_SAMPLES = 1600; // 100 ms at 16 kHz

export function startPcmCapture(
  ctx: AudioContext,
  stream: MediaStream,
  onFrame: (pcm: Int16Array, level: number) => void
): PcmCaptureHandle {
  const source = ctx.createMediaStreamSource(stream);
  // ScriptProcessor is deprecated but still the most compatible pull-based capture.
  const processor = ctx.createScriptProcessor(4096, 1, 1);
  const mute = ctx.createGain();
  mute.gain.value = 0;

  const step = ctx.sampleRate / TARGET_RATE;
  let decimCarry = 0;
  let pcmAccum: number[] = [];
  let framePeak = 0;

  processor.onaudioprocess = (event: AudioProcessingEvent) => {
    const buffer = event.inputBuffer;
    const ch0 = buffer.getChannelData(0);
    const len = ch0.length;
    if (len === 0) return;
    const ch1 = buffer.numberOfChannels > 1 ? buffer.getChannelData(1) : null;

    for (let i = 0; i < len; i++) {
      decimCarry += 1;
      if (decimCarry < step) continue;
      decimCarry -= step;

      const sample = ch1 ? (ch0[i] + ch1[i]) * 0.5 : ch0[i];
      const abs = Math.abs(sample);
      if (abs > framePeak) framePeak = abs;

      pcmAccum.push(sample);
      if (pcmAccum.length < FRAME_SAMPLES) continue;

      const int16 = new Int16Array(FRAME_SAMPLES);
      for (let j = 0; j < FRAME_SAMPLES; j++) {
        const clipped = pcmAccum[j] < -1 ? -1 : pcmAccum[j] > 1 ? 1 : pcmAccum[j];
        int16[j] = clipped < 0 ? clipped * 0x8000 : clipped * 0x7fff;
      }
      pcmAccum = [];
      onFrame(int16, framePeak);
      framePeak = 0;
    }
  };

  source.connect(processor);
  processor.connect(mute);
  mute.connect(ctx.destination);

  return {
    stop: () => {
      processor.onaudioprocess = null;
      try {
        source.disconnect();
        processor.disconnect();
        mute.disconnect();
      } catch {
        // ignore
      }
    },
  };
}

export function describeAudioTrack(stream: MediaStream): string {
  const track = stream.getAudioTracks()[0];
  if (!track) return "No audio track";
  const parts = [
    track.label || "Unknown device",
    track.readyState,
    track.enabled ? "enabled" : "disabled",
    track.muted ? "muted" : "unmuted",
  ];
  return parts.join(" · ");
}
