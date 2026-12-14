const delay = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));
const PCM_COMPLETION_MARKER = new Uint8Array([0, ...new TextEncoder().encode('AGENCY_PCM_END'), 255]);

export class PcmPlayback {
  controller = new AbortController();
  sources = new Set();
  playing = false;
  paused = false;

  constructor(context, changed) {
    this.context = context;
    this.changed = changed;
  }

  async toggle() {
    if (this.paused) {
      await this.context.resume();
      this.paused = false;
    } else {
      await this.context.suspend();
      this.paused = true;
    }
    this.changed();
  }

  stop() {
    this.controller.abort();
    this.clearOutput();
  }

  clearOutput() {
    for (const source of this.sources) {
      source.stop();
      source.disconnect();
    }
    this.sources.clear();
    if (this.paused) void this.context.resume().catch(() => {});
    this.paused = false;
    this.playing = false;
  }

  schedule(buffer, offset) {
    const source = this.context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.context.destination);
    this.sources.add(source);
    source.onended = () => this.sources.delete(source);
    const start = Math.max(offset, this.context.currentTime + .015);
    source.start(start);
    if (!this.playing) {
      this.playing = true;
      this.changed();
    }
    return start + buffer.duration;
  }

  async playFile(response) {
    const {signal} = this.controller;
    try {
      const buffer = await this.context.decodeAudioData(await response.arrayBuffer());
      if (signal.aborted) return;
      this.schedule(buffer, 0);
      while (this.sources.size && !signal.aborted) await delay(40);
    } finally {
      this.stop();
      this.changed();
    }
  }

  async play(response) {
    const sampleRate = Number(response.headers.get('X-Agency-Audio-Sample-Rate'));
    if (!Number.isInteger(sampleRate) || sampleRate < 8000 || sampleRate > 96000 || !response.body) {
      throw new Error('Agency returned an unsupported speech stream.');
    }
    const {signal} = this.controller;
    const reader = response.body.getReader();
    let offset = 0;
    let tail = new Uint8Array(0);
    const marker = response.headers.get('X-Agency-Audio-Completion') === 'sentinel-v1' ? PCM_COMPLETION_MARKER : null;
    try {
      while (!signal.aborted) {
        // Keep only a short queue so Stop and Pause stay responsive during long replies.
        while (!signal.aborted && (this.paused || offset - this.context.currentTime > .65)) await delay(40);
        if (signal.aborted) break;
        const {done, value} = await reader.read();
        if (done) break;
        const bytes = new Uint8Array(value.length + tail.length);
        bytes.set(tail);
        bytes.set(value, tail.length);
        const samples = Math.max(0, Math.floor((bytes.length - (marker?.length ?? 0)) / 2));
        tail = bytes.slice(samples * 2);
        if (!samples) continue;
        const audio = this.context.createBuffer(1, samples, sampleRate);
        const channel = audio.getChannelData(0);
        const pcm = new DataView(bytes.buffer);
        for (let index = 0; index < samples; index++) channel[index] = pcm.getInt16(index * 2, true) / 32768;
        offset = this.schedule(audio, offset);
      }
      const complete = marker ? tail.length === marker.length && marker.every((byte, index) => tail[index] === byte)
        : !tail.length;
      if (!signal.aborted && (!offset || !complete)) {
        throw new Error('Agency returned incomplete speech audio. Try playing it again.');
      }
      while (this.sources.size && !signal.aborted) await delay(40);
    } finally {
      await reader.cancel().catch(() => {});
      reader.releaseLock();
    }
  }
}
