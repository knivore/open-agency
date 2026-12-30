import {HandsFree, hasSpeech} from './hands-free.js';

const element = (id) => document.getElementById(id);

export class LiveCamera {
  constructor(onClose, onTask) {
    this.onClose = onClose;
    this.onTask = onTask;
    this.video = element('camera-preview');
    this.status = element('camera-status');
    this.reply = element('camera-reply');
    this.task = element('handoff');
    this.shareFrame = element('share-frame');
    this.shareFrame.checked = false;
    this.cancel = element('cancel-task');
    this.cancel.hidden = true;
    this.cancel.onclick = () => this.toggleTask(true);
    this.canvas = document.createElement('canvas');
    this.samples = new Uint8Array(32000);
    this.used = 0;
    this.pending = [];
    this.taskInPacket = false;
    this.playAt = 0;
    this.quietFrames = 0;
    this.silentFrames = 0;
    this.silence = element('camera-silence');
    this.silence.hidden = true;
    element('camera-wake').textContent = '';
    this.reply.hidden = true;
    this.reply.textContent = '';
    this.status.textContent = 'Loading the live model. This can take several minutes…';
    this.task.disabled = true;
    this.task.textContent = 'Record task for JARVIS';
    this.task.onclick = () => this.toggleTask();
  }

  async start(url, token, protocol) {
    this.context = new AudioContext();
    await this.context.resume();
    if (this.closed) return;
    const socket = this.socket = new WebSocket(url, protocol);
    socket.onopen = () => socket.send(JSON.stringify({type: 'authenticate', token}));
    socket.onclose = ({code}) => this.stop(code === 1013 ? 'Another camera session is active.' :
      'Live camera disconnected. Check the local worker and available GPU memory.');
    socket.onmessage = async ({data}) => {
      if (this.closed) return;
      try {
        const result = JSON.parse(data);
        if (result.type === 'ready') await this.capture();
        else this.receive(result);
      } catch (error) {
        this.stop(error.message);
      }
    };
  }

  async capture() {
    this.status.textContent = 'Opening camera and microphone…';
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {channelCount: 1, echoCancellation: true}, video: {width: 640, height: 480},
    });
    if (this.closed) {
      stream.getTracks().forEach(track => track.stop());
      return;
    }
    this.stream = stream;
    for (const track of stream.getTracks()) track.onended = () => this.stop();
    this.video.srcObject = stream;
    await this.video.play();
    await this.context.audioWorklet.addModule('/voice-companion/capture.js');
    if (this.closed) return;
    const node = new AudioWorkletNode(this.context, 'companion-capture', {channelCount: 1});
    node.port.onmessage = ({data}) => this.pushAudio(data);
    this.context.createMediaStreamSource(stream).connect(node).connect(this.context.destination);
    this.status.textContent = 'Camera and microphone live';
    this.ready = true;
    this.task.disabled = false;
    if (this.enableWake) void this.startDelegation();
  }

  async startDelegation() {
    const label = element('camera-wake');
    label.textContent = 'Starting local wake detection…';
    const available = () => !this.closed && !this.task.disabled && !this.recording;
    const failed = () => {
      if (this.closed) return;
      listener.stop();
      this.listener = null;
      this.voiceChunks = null;
      label.textContent = 'Wake detection unavailable. Use Record task for JARVIS.';
    };
    const listener = this.listener = new HandsFree({
      changed: () => {
        label.textContent = listener.state === 'armed' ? 'Say “Hey JARVIS” to hand off a task' :
          listener.state === 'request' ? 'JARVIS is listening. Speak your task now.' :
          'Recording for JARVIS · pause to send';
      },
      wake: () => available() && this.context.currentTime >= this.playAt,
      begin: () => {
        if (!available()) return false;
        this.overlap = this.overlapContext?.();
        this.voiceChunks = [];
        return true;
      },
      audio: chunk => {
        this.voiceChunks.push(chunk);
        if (this.voiceChunks.length >= 650) {
          this.voiceChunks = null;
          this.shareFrame.checked = false;
          listener.rearm();
          label.textContent = 'Task too long. Say “Hey JARVIS” and try a shorter request.';
        }
      },
      end: () => {
        const chunks = this.voiceChunks;
        this.voiceChunks = null;
        this.ignoreUntil = performance.now() + 1000;
        if (chunks?.length && available()) this.sendTask(chunks, true, this.overlap);
        else this.shareFrame.checked = false;
      },
      error: failed,
    });
    try {
      await listener.start('JARVIS', {sharedInput: true});
    } catch {
      failed();
    }
  }

  get delegating() {
    return this.listener?.state === 'request' || this.listener?.state === 'capturing';
  }

  announce(callback) {
    this.announcement = callback;
    this.tryAnnouncement();
  }

  tryAnnouncement() {
    if (!this.announcement || this.closed || this.recording || this.delegating ||
        this.context.currentTime < this.playAt || this.quietFrames < 9) return;
    const play = this.announcement;
    this.announcement = null;
    play();
  }

  toggleTask(discard = false) {
    if (this.delegating) {
      this.voiceChunks = null;
      this.listener.rearm();
    }
    if (!this.recording) {
      this.recording = [];
      this.cancel.hidden = false;
      this.task.textContent = 'Send recording to JARVIS';
      return;
    }
    const chunks = this.recording;
    this.recording = null;
    // The model can answer the task while its last input is still in flight.
    this.ignoreUntil = performance.now() + 1000;
    this.cancel.hidden = true;
    this.task.textContent = 'Record task for JARVIS';
    if (!discard && chunks.length) this.sendTask(chunks);
    else this.shareFrame.checked = false;
  }

  frameJpeg(width, height, quality) {
    this.canvas.width = width;
    this.canvas.height = height;
    this.canvas.getContext('2d').drawImage(this.video, 0, 0, width, height);
    const jpeg = atob(this.canvas.toDataURL('image/jpeg', quality).split(',')[1]);
    return Uint8Array.from(jpeg, char => char.charCodeAt(0));
  }

  sendTask(chunks, spoken = false, overlap = null) {
    if (!this.shareFrame.checked) return this.onTask(chunks, spoken, overlap);
    this.shareFrame.checked = false;
    // Freeze this exact view with the utterance. A connection retry must never recapture a later scene.
    const {videoWidth: width, videoHeight: height, readyState} = this.video;
    let photo;
    try {
      // A video element can retain its last frame after the source goes away.
      const track = this.stream?.getVideoTracks()[0];
      if (document.hidden || this.closed || readyState < 2 || !width || !height ||
          track?.readyState !== 'live' || !track.enabled || track.muted) throw Error();
      const scale = Math.min(1, 1280 / Math.max(width, height));
      photo = this.frameJpeg(Math.round(width * scale), Math.round(height * scale), 0.86);
      if (!photo.length) throw Error();
    } catch {
      this.status.textContent = 'Photo unavailable. Task not sent. Check the camera and try again.';
      return;
    }
    this.onTask(chunks, spoken, overlap, photo);
  }

  pushAudio(buffer) {
    if (this.closed || this.socket.readyState !== WebSocket.OPEN) return;
    if (this.recording && this.recording.length < 650) {
      this.recording.push(buffer);
      if (this.recording.length === 650) this.task.textContent = 'Time limit reached · Send recording to JARVIS';
    }
    // Distinguish digital silence from a quiet room using the original microphone samples.
    this.silentFrames = new Int16Array(buffer).some(sample => Math.abs(sample) > 1) ? 0 : this.silentFrames + 1;
    this.silence.hidden = this.silentFrames < 50;
    const wasDelegating = this.delegating;
    if (this.listener && !this.recording) {
      // The camera agent's own output has no saved reply to check against.
      // During JARVIS playback keep wake detection live and screen the overlap.
      const playback = this.context.currentTime < this.playAt;
      this.listener.acceptAudio(playback ? new ArrayBuffer(buffer.byteLength) : buffer);
    }
    this.quietFrames = hasSpeech(buffer) ? 0 : this.quietFrames + 1;
    this.tryAnnouncement();
    // Keep video and timing continuous, but only JARVIS should answer a directed task.
    const directed = wasDelegating || this.delegating || Boolean(this.recording);
    const data = directed ? new Uint8Array(buffer.byteLength) : new Uint8Array(buffer);
    const taskAudio = directed || performance.now() < this.ignoreUntil;
    this.taskInPacket ||= taskAudio;
    const count = Math.min(data.length, this.samples.length - this.used);
    this.samples.set(data.subarray(0, count), this.used);
    this.used += count;
    if (this.used < this.samples.length) return;
    // Bound delay under GPU contention. Never queue a backlog of old camera frames.
    if (this.pending.length < 2 && this.video.videoWidth) {
      const height = Math.min(800, Math.round(448 * this.video.videoHeight / this.video.videoWidth));
      const jpeg = this.frameJpeg(448, height, 0.76);
      const packet = new Uint8Array(this.samples.length + jpeg.length);
      packet.set(this.samples);
      packet.set(jpeg, this.samples.length);
      this.socket.send(packet);
      this.pending.push(this.taskInPacket);
    } else {
      this.status.textContent = 'Live agent catching up · skipped one second';
    }
    this.used = data.length - count;
    this.taskInPacket = this.used > 0 && taskAudio;
    this.samples.set(data.subarray(count));
  }

  receive(result) {
    const taskFrame = this.pending.shift();
    if (taskFrame || this.recording || this.delegating) {
      this.status.textContent = this.recording ? 'Recording task · camera live' : 'Watching and listening';
      return;
    }
    this.status.textContent = result.listening ? 'Watching and listening' : 'Speaking · microphone live';
    if (result.text) {
      this.reply.hidden = false;
      const previous = this.reply.textContent;
      const space = /[a-z.,!?]$/i.test(previous) && /^[a-z]/i.test(result.text) ? ' ' : '';
      this.reply.textContent = (previous + space + result.text + (result.end ? ' ' : '')).slice(-600);
    }
    if (!result.audio || this.muted) return;
    const pcm = new Int16Array(Uint8Array.from(atob(result.audio), char => char.charCodeAt(0)).buffer);
    const sound = this.context.createBuffer(1, pcm.length, 24000);
    sound.copyToChannel(Float32Array.from(pcm, value => value / 32768), 0);
    const source = this.context.createBufferSource();
    source.buffer = sound;
    source.connect(this.context.destination);
    this.playAt = Math.max(this.context.currentTime, this.playAt);
    source.start(this.playAt);
    this.playAt += sound.duration;
  }

  stop(message = '') {
    if (this.closed) return;
    this.closed = true;
    this.shareFrame.checked = false;
    this.listener?.stop();
    this.voiceChunks = null;
    this.announcement = null;
    this.socket?.close();
    this.stream?.getTracks().forEach(track => track.stop());
    this.video.srcObject = null;
    this.context?.close().catch(() => {});
    this.task.onclick = null;
    this.cancel.onclick = null;
    this.recording = null;
    this.reply.textContent = '';
    this.onClose(message);
  }
}
