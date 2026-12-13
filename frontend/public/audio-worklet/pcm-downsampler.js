/* AudioWorkletProcessor that downsamples the input stream to 16 kHz mono
 * Int16 PCM and posts ~100 ms frames back to the main thread.
 *
 * Downsampling averages each group of input samples (a box filter), which
 * is crude anti-aliasing but fine for speech going into Whisper.
 *
 * Per-frame message shape (cloned, not transferred, to keep the hook simple):
 *   { pcm: ArrayBuffer (Int16 LE), level: number in [0, 1] }
 */
class PCMDownsampler extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetRate = 16000;
    this.ratio = sampleRate / this.targetRate;
    this.frameSamples = 1600;
    this.buffer = new Int16Array(this.frameSamples);
    this.bufferIdx = 0;
    this.frameLevel = 0;
    this.sampleAccum = 0;
    this.sampleCount = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || input.length === 0 || !input[0]) {
      return true;
    }
    const channel = input[0];

    // The node is wired to a muted gain -> destination so Chrome/Edge keep
    // pulling audio through it; the output itself stays silent.

    for (let i = 0; i < channel.length; i++) {
      this.sampleAccum += channel[i];
      this.sampleCount += 1;

      if (this.sampleCount >= this.ratio) {
        const avg = this.sampleAccum / this.sampleCount;
        const clipped = avg < -1 ? -1 : avg > 1 ? 1 : avg;
        const int16 = clipped < 0 ? clipped * 0x8000 : clipped * 0x7fff;
        this.buffer[this.bufferIdx++] = int16;

        const abs = clipped < 0 ? -clipped : clipped;
        if (abs > this.frameLevel) this.frameLevel = abs;

        this.sampleAccum = 0;
        this.sampleCount = 0;

        if (this.bufferIdx >= this.frameSamples) {
          const copy = new Int16Array(this.buffer);
          this.port.postMessage(
            { pcm: copy.buffer, level: this.frameLevel },
            [copy.buffer]
          );
          this.bufferIdx = 0;
          this.frameLevel = 0;
        }
      }
    }
    return true;
  }
}

registerProcessor("pcm-downsampler", PCMDownsampler);
