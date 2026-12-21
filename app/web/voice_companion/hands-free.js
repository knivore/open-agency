const frameMs = 80;
const speechLevel = 380;
const shortSilenceMs = 880;
const phraseSilenceMs = 1120;
const requestWindowMs = 6000;
const followupWindowMs = 10000;
const followupOnsetMs = 2000;
const followupBufferLimitMs = 3000;

// Match Assistant's wake sound. It ends within the two discarded microphone
// frames. The shared camera input has its own playback and no discarded frames.
function playWakeCue(context) {
  if (context?.state !== 'running') return;
  const start = context.currentTime;
  const tone = context.createOscillator();
  const gain = context.createGain();
  tone.frequency.value = 700;
  gain.gain.setValueAtTime(0, start);
  gain.gain.linearRampToValueAtTime(0.09, start + 0.008);
  gain.gain.linearRampToValueAtTime(0, start + 0.06);
  tone.connect(gain).connect(context.destination);
  tone.onended = () => { tone.disconnect(); gain.disconnect(); };
  tone.start(start);
  tone.stop(start + 0.06);
}

export function hasSpeech(bytes) {
  const pcm = new DataView(bytes);
  let power = 0;
  for (let index = 0; index < pcm.byteLength; index += 2) {
    power += pcm.getInt16(index, true) ** 2;
  }
  return power >= speechLevel ** 2 * pcm.byteLength / 2;
}

export class HandsFree {
  state = 'starting';
  stopped = false;
  workerFrames = 0;

  constructor(handlers) {
    this.handlers = handlers;
  }

  async start(name, {sharedInput = false} = {}) {
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode || !window.Worker) {
      throw new Error('This browser cannot use hands-free microphone capture.');
    }
    this.sharedInput = sharedInput;
    if (!sharedInput) this.context = new AudioContext();
    const resumed = this.context?.resume();
    // Keep the original fixed classifier for legacy installations. Other
    // names use the same on-device open-vocabulary worker as the web app.
    const custom = name?.trim() && name.trim().toLowerCase() !== 'jarvis';
    const workerPath = custom ? './wake/agent-worker.js' : './wake-worker.js';
    this.worker = new Worker(new URL(workerPath, import.meta.url), {type: 'module'});
    if (custom) this.worker.postMessage({type: 'configure', name});
    const model = new Promise((resolve, reject) => {
      this.rejectStartup = reject;
      this.worker.onmessage = ({data}) => {
        if (data.type === 'ready') resolve();
        else if (data.type === 'unavailable') reject(new Error('Install local wake assets on the Agency server to use hands-free mode.'));
      };
      this.worker.onerror = () => reject(new Error('The local wake engine could not start.'));
    });
    const mic = sharedInput ? null : navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true}}).then((stream) => {
      if (this.stopped) stream.getTracks().forEach((track) => track.stop());
      else this.mic = stream;
    });
    await Promise.all([model, mic, resumed]);
    this.rejectStartup = null;
    if (this.stopped) return;
    this.worker.onerror = () => this.handlers.error('The local wake engine stopped.');
    this.worker.onmessage = ({data}) => {
      this.workerFrames--;
      if (this.stopped) return;
      if (data.type === 'failed') {
        this.handlers.error('The local wake engine stopped.');
        return;
      }
      if (data.type === 'wake' && (this.state === 'armed' || this.state === 'followup')) {
        if (this.handlers.wake()) {
          this.listen('request', requestWindowMs, sharedInput ? 0 : 2);
          if (!sharedInput) playWakeCue(this.context);
        } else this.rearm();
        return;
      }
      if (this.state === 'followup' && this.followupReady && this.workerFrames === 0) {
        this.beginCapture();
      }
    };
    if (sharedInput) { this.rearm(); return; }
    await this.context.audioWorklet.addModule('/voice-companion/capture.js');
    if (this.stopped) return;
    this.node = new AudioWorkletNode(this.context, 'companion-capture', {channelCount: 1});
    this.node.port.onmessage = ({data}) => {
      if (!this.stopped && data instanceof ArrayBuffer) this.acceptAudio(data);
    };
    for (const track of this.mic.getAudioTracks()) {
      track.addEventListener('ended', () => {
        if (!this.stopped) this.handlers.error('The microphone disconnected.');
      });
    }
    this.context.createMediaStreamSource(this.mic).connect(this.node).connect(this.context.destination);
    this.rearm();
  }

  listen(state, duration, skipFrames = 0) {
    this.waitingMs = duration;
    this.skipFrames = skipFrames;
    this.lead = [];
    this.followupReady = false;
    this.quietMs = 0;
    this.voicedMs = 0;
    this.setState(state);
  }

  followup() {
    if (this.state === 'armed') this.listen('followup', followupWindowMs);
  }

  rearm() {
    this.lead = [];
    this.followupReady = false;
    this.setState('armed');
  }

  setState(state) {
    this.state = state;
    this.handlers.changed();
  }

  trackSpeech(bytes) {
    if (hasSpeech(bytes)) {
      this.voicedMs += frameMs;
      this.quietMs = 0;
    } else this.quietMs += frameMs;
  }

  get finishedSpeaking() {
    // Keep short interjections responsive. Longer utterances often have
    // a one-second pause between the question and a second instruction.
    return this.quietMs >= (this.voicedMs > shortSilenceMs ? phraseSilenceMs : shortSilenceMs);
  }

  acceptAudio(bytes) {
    if (this.stopped || this.state === 'starting') return;
    const followup = this.state === 'followup';
    if (this.state === 'armed' || (followup && !this.followupReady)) {
      // Keep PCM local while the wake worker checks the start of a possible follow-up.
      if (this.workerFrames < 3) {
        const frame = followup || this.sharedInput ? bytes.slice(0) : bytes;
        this.workerFrames++;
        this.worker.postMessage(frame, [frame]);
      }
      if (!followup) return;
    }
    if (this.state === 'capturing') {
      this.trackSpeech(bytes);
      this.handlers.audio(bytes);
      if (this.state === 'capturing' && this.finishedSpeaking) this.end();
      return;
    }
    if (followup && this.lead.length >= 2) {
      this.lead.push(bytes);
      this.trackSpeech(bytes);
      const bufferedMs = this.lead.length * frameMs;
      if (bufferedMs >= followupBufferLimitMs) {
        this.handlers.error('The local wake engine stopped responding.');
      } else if (bufferedMs >= followupOnsetMs || this.finishedSpeaking) {
        // Finish checking frames already sent before forwarding any audio to Agency.
        this.followupReady = true;
        if (this.workerFrames === 0) this.beginCapture();
      }
      return;
    }
    if (this.skipFrames > 0) { this.skipFrames--; return; }
    this.waitingMs -= frameMs;
    if (this.waitingMs <= 0) { this.rearm(); return; }
    if (!hasSpeech(bytes)) { this.lead = []; return; }
    this.lead.push(bytes);
    if (this.lead.length < 2) return;
    this.voicedMs = this.lead.length * frameMs;
    if (!followup) this.beginCapture();
  }

  beginCapture() {
    if (!this.handlers.begin()) { this.rearm(); return; }
    const frames = this.lead;
    this.lead = [];
    this.setState('capturing');
    for (const frame of frames) this.handlers.audio(frame);
    if (this.state === 'capturing' && this.finishedSpeaking) this.end();
  }

  end() {
    this.rearm();
    this.handlers.end();
  }

  stop() {
    this.stopped = true;
    this.lead = [];
    this.rejectStartup?.(new DOMException('Microphone muted', 'AbortError'));
    this.worker?.terminate();
    this.node?.disconnect();
    this.mic?.getTracks().forEach((track) => track.stop());
    void this.context?.close().catch(() => {});
  }
}
