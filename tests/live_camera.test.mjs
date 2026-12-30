import assert from 'node:assert/strict';
import test from 'node:test';
import { LiveCamera } from '../app/web/voice_companion/live-camera.js';

function installCameraDocument() {
  const elements = new Map();
  globalThis.document = {
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, {});
      return elements.get(id);
    },
    createElement: () => ({
      getContext: () => ({drawImage() {}}),
      toDataURL: () => 'data:image/jpeg;base64,/9j/2Q==',
    }),
  };
}

test('the next handoff can include one fresh frame, never a discarded or subsequent request', () => {
  installCameraDocument();
  const tasks = [];
  const camera = new LiveCamera(() => {}, (...args) => tasks.push(args));
  camera.video.videoWidth = 640;
  camera.video.videoHeight = 480;
  camera.video.readyState = 4;
  const track = {readyState: 'live', enabled: true, muted: false};
  camera.stream = {getVideoTracks: () => [track]};
  const share = document.getElementById('share-frame');
  const record = discard => {
    camera.task.onclick();
    camera.recording.push(new ArrayBuffer(64));
    if (discard) camera.cancel.onclick();
    else camera.task.onclick();
  };
  record(false);
  assert.equal(tasks[0][3], undefined);
  share.checked = true;
  record(true);
  assert.equal(tasks.length, 1);
  assert.equal(share.checked, false);
  share.checked = true;
  record(false);
  assert.deepEqual([...tasks[1][3]], [255, 216, 255, 217]);
  assert.equal(share.checked, false);
  record(false);
  assert.equal(tasks[2][3], undefined);
  share.checked = true;
  camera.video.readyState = 0;
  record(false);
  assert.equal(tasks.length, 3);
  assert.match(camera.status.textContent, /not sent/i);

  // The last decoded frame can remain visible after the camera stops supplying video.
  camera.video.readyState = 4;
  track.muted = true;
  share.checked = true;
  record(false);
  assert.equal(tasks.length, 3);
  assert.equal(share.checked, false);
});

test('live packets carry the image, a handoff carries only selected PCM, and discarding sends nothing', () => {
  installCameraDocument();
  const packets = [], tasks = [];
  let stopped = 0;
  const camera = new LiveCamera(() => stopped++, chunks => tasks.push(chunks));
  camera.video.videoWidth = 640;
  camera.video.videoHeight = 480;
  camera.socket = {readyState: WebSocket.OPEN, send: packet => packets.push(packet), close() {}};
  camera.stream = {getTracks: () => [{stop: () => stopped++}, {stop: () => stopped++}]};
  const push = value => camera.pushAudio(new Uint8Array(2560).fill(value).buffer);
  push(1);
  camera.task.onclick();
  push(2);
  camera.cancel.onclick();
  assert.equal(tasks.length, 0);
  camera.task.onclick();
  for (let i = 0; i < 12; i++) push(3);
  camera.task.onclick();
  assert.equal(tasks.length, 1);
  assert.equal(tasks[0].length, 12);
  for (const chunk of tasks[0]) {
    assert.equal(chunk.byteLength, 2560);
    assert.ok(new Uint8Array(chunk).every(value => value === 3));
  }
  assert.equal(packets.length, 1);
  assert.equal(packets[0].length, 32004);
  assert.deepEqual([...packets[0].slice(32000)], [255, 216, 255, 217]);
  for (let i = 0; i < 50; i++) push(4);
  assert.equal(packets.length, 2);
  assert.ok(packets[0].slice(2560, 32000).every(value => value === 0));
  assert.equal(packets[1][0], 0);
  camera.receive({text: 'An unsolicited answer to the task'});
  assert.equal(camera.reply.textContent, '');
  camera.receive({text: 'Another task fragment'});
  camera.ignoreUntil = 0;
  for (let i = 0; i < 25; i++) push(5);
  camera.receive({text: 'A partial task frame'});
  camera.receive({text: 'The circle is blue.'});
  assert.equal(camera.reply.textContent, 'The circle is blue.');
  camera.stop();
  camera.stop();
  assert.equal(stopped, 3);
  push(5);
  assert.equal(packets.length, 4);
});

test('an explicit wake captures one task on the same microphone and releases the detector on stop', async () => {
  const elements = new Map();
  globalThis.document = {
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, {});
      return elements.get(id);
    },
    createElement: () => ({}),
  };
  const tasks = [];
  const camera = new LiveCamera(() => {}, (...args) => tasks.push(args));
  camera.task.disabled = false;
  camera.context = {currentTime: 10, close: async () => {}};
  camera.socket = {readyState: WebSocket.OPEN, close() {}};
  let deviceRequests = 0;
  let detector;
  globalThis.window = globalThis;
  globalThis.AudioWorkletNode = class {};
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: {getUserMedia() { deviceRequests++; throw Error('Unexpected microphone'); }},
  });
  globalThis.Worker = class {
    constructor() {
      detector = this;
      queueMicrotask(() => this.onmessage({data: {type: 'ready'}}));
    }
    postMessage(bytes, transfer) {
      // Match the browser's transfer behavior so the live stream retains its own frame.
      this.last = structuredClone(bytes, {transfer});
      this.onmessage({data: {type: this.trigger ? 'wake' : 'idle'}});
      this.trigger = false;
    }
    terminate() { this.stopped = true; }
  };
  await camera.startDelegation();
  const push = (level, count) => {
    for (let i = 0; i < count; i++) {
      const frame = new Int16Array(1280).fill(level).buffer;
      camera.pushAudio(frame);
      assert.equal(frame.byteLength, 2560);
    }
  };
  assert.equal(deviceRequests, 0);
  push(1600, 4);
  push(0, 15);
  assert.equal(tasks.length, 0);
  camera.playAt = 11;
  detector.trigger = true;
  push(1600, 1);
  assert.equal(new Int16Array(detector.last)[0], 0);
  assert.equal(camera.delegating, false);
  camera.context.currentTime = 12;
  detector.trigger = true;
  push(1300, 1);
  assert.equal(camera.delegating, true);
  push(0, 76);
  assert.equal(camera.silence.hidden, false);
  assert.equal(tasks.length, 0);
  assert.equal(camera.delegating, false);
  // JARVIS owns the output while the camera agent is muted. Its reply
  // remains audible and supplies context for checking the spoken handoff.
  camera.muted = true;
  camera.overlapContext = () => ({overlap: 'speaking'});
  detector.trigger = true;
  push(1300, 1);
  push(0, 4);
  camera.samples.fill(0);
  push(1700, 10);
  assert.ok(camera.samples.every(value => value === 0));
  assert.equal(camera.silence.hidden, true);
  push(0, 10);
  assert.equal(tasks.length, 0);
  push(0, 1);
  assert.equal(tasks.length, 1);
  assert.equal(tasks[0][1], true);
  assert.equal(tasks[0][2].overlap, 'speaking');
  camera.muted = false;
  assert.equal(tasks[0][0].length, 21);
  assert.equal(new Int16Array(tasks[0][0][0])[0], 1700);
  push(2200, 8);
  let replies = 0;
  camera.announce(() => replies++);
  assert.equal(replies, 0);
  push(0, 15);
  assert.equal(replies, 1);
  assert.equal(tasks.length, 1);
  detector.trigger = true;
  push(1300, 1);
  push(2000, 5);
  camera.stop();
  assert.equal(detector.stopped, true);
  assert.equal(tasks.length, 1);
});
