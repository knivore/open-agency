/* global AudioWorkletProcessor, registerProcessor, sampleRate */

class CompanionCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.remaining = this.ratio;
    this.sum = 0;
    this.frame = new DataView(new ArrayBuffer(2560));
    this.offset = 0;
    this.finished = false;
    this.port.onmessage = ({data}) => {
      if (data !== 'flush') return;
      this.finished = true;
      this.sendFrame();
      this.port.postMessage('flushed');
    };
  }

  sendFrame() {
    if (!this.offset) return;
    const buffer = this.frame.buffer.slice(0, this.offset);
    this.port.postMessage(buffer, [buffer]);
    this.offset = 0;
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (this.finished || !channel) return true;
    // Average fractional input samples across output boundaries to keep the whole stream at 16 kHz.
    for (const sample of channel) {
      let width = 1;
      while (width > 1e-8) {
        const part = Math.min(width, this.remaining);
        this.sum += sample * part;
        width -= part;
        this.remaining -= part;
        if (this.remaining > 1e-8) continue;
        const value = Math.max(-1, Math.min(1, this.sum / this.ratio));
        this.frame.setInt16(this.offset, value * 32767, true);
        this.offset += 2;
        this.sum = 0;
        this.remaining = this.ratio;
        if (this.offset === this.frame.byteLength) this.sendFrame();
      }
    }
    return true;
  }
}

registerProcessor('companion-capture', CompanionCapture);
