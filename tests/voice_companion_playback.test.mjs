import assert from 'node:assert/strict';
import test from 'node:test';
import {setImmediate as settle} from 'node:timers/promises';
import {HandsFree} from '../app/web/voice_companion/hands-free.js';
import {PcmPlayback} from '../app/web/voice_companion/pcm-playback.js';
import {LiveCamera} from '../app/web/voice_companion/live-camera.js';

test('a short interjection ends promptly and a pause between two phrases keeps one turn', () => {
  const turns = [];
  const listener = new HandsFree({
    changed() {},
    begin() { turns.push([]); return true; },
    audio(bytes) { turns.at(-1).push(new Int16Array(bytes)[0]); },
    end() { turns.at(-1).push('done'); },
  });
  const push = (level, count) => {
    for (let i = 0; i < count; ++i) listener.acceptAudio(new Int16Array(1280).fill(level).buffer);
  };
  listener.listen('request', 6000);
  push(900, 13);
  push(0, 12); // 960 ms between clauses
  assert.equal(listener.state, 'capturing');
  push(1200, 6);
  push(0, 14);
  assert.equal(turns.length, 1);
  assert.equal(turns[0].filter(value => value === 1200).length, 6);
  assert.equal(turns[0].at(-1), 'done');
  listener.listen('request', 6000);
  push(950, 5);
  push(0, 11);
  assert.equal(turns[1].at(-1), 'done');
});

// Drive the actual stream subscriber and playback buttons with a paired, in-flight turn.
async function companion(t, {enable = true, block = false, delayResume = false, fresh = false, decision, previous,
                             supportsWakeHint = true, startup, prepareStatus = 204, lostReceipts = 0} = {}) {
  const elements = new Map();
  function element(id) {
    if (!elements.has(id)) elements.set(id, Object.assign(new EventTarget(), {
      options: [], dataset: {}, setAttribute() {}, focus() {},
      replaceChildren(...options) { this.options = options; },
      scrollIntoView() { this.scrolled = true; },
    }));
    return elements.get(id);
  }
  const saved = {token: 'device', conversation_id: 'chat', wake_name: 'JARVIS',
    turns: fresh ? [] : [{origin: 'one', cursor: 'one', transcript: 'A question'}]};
  if (previous) saved.turns.unshift(previous);
  const requests = [];
  const preparations = [];
  const commits = [];
  const frames = [];
  const resume = Promise.withResolvers();
  let stream, speaker, context, listener;
  class PlaybackContext {
    state = 'running';
    constructor() { context = this; }
    async resume() {
      if (delayResume) await resume.promise;
      throw new DOMException('Blocked', 'NotAllowedError');
    }
    async close() { this.state = 'closed'; }
  }
  class Player extends EventTarget {
    paused = true;
    plays = 0;
    constructor() { super(); speaker = this; }
    removeAttribute() { this.src = ''; }
    pause() { this.paused = true; }
    async play() {
      if (block) { block = false; throw new DOMException('Blocked', 'NotAllowedError'); }
      this.paused = false;
      this.plays++;
    }
  }
  const browser = {
    navigator: {onLine: true},
    location: new URL('https://example.test/voice-companion'),
    WebSocket: class extends EventTarget {
      static OPEN = 1;
      readyState = 1;
      constructor() { super(); queueMicrotask(() => this.dispatchEvent(new Event('open'))); }
      send(data) {
        if (typeof data !== 'string') {
          frames.push([...new Uint8Array(data)]);
          return;
        }
        const command = JSON.parse(data);
        if (command.type === 'photo') {
          frames.push(command);
          return;
        }
        if (command.type === 'commit') commits.push(command);
        if (command.type === 'commit' && commits.length <= lostReceipts) {
          navigator.onLine = false;
          this.readyState = 3;
          this.dispatchEvent(Object.assign(new Event('close'), {code: 1012}));
          return;
        }
        const frame = command.type === 'authenticate'
          ? {type: 'ready', sample_rate_hz: 16000, encoding: 'pcm_s16le', supports_wake_hint: supportsWakeHint, max_photo_bytes: 1000}
          : command.overlap_message_id ? {type: 'accepted', result: {overlap_decision: decision}}
          : {type: 'accepted', result: {message: {id: 'one', plain_text: 'A question'}}};
        const send = value => this.dispatchEvent(new MessageEvent('message', {data: JSON.stringify(value)}));
        if (command.overlap_message_id && decision instanceof Promise) {
          void decision.then(result => send({type: 'accepted', result}));
        } else send(frame);
      }
      close() {}
    },
    window: Object.assign(new EventTarget(), {isSecureContext: true, AudioContext: PlaybackContext}),
    document: Object.assign(new EventTarget(), {getElementById: element, createElement: () => ({})}),
    sessionStorage: {getItem: () => JSON.stringify(saved), setItem() {}, removeItem() {}},
    Option: class { constructor(_, value) { this.value = value; } },
    Audio: Player, AudioContext: PlaybackContext,
    async fetch(url, options) {
      assert.equal(options.headers.get('Authorization'), 'Bearer device');
      if (url.startsWith('/conversations/voice/prepare?')) {
        preparations.push({url, method: options.method, body: options.body, credentials: options.credentials});
        return new Response(null, {status: prepareStatus});
      }
      if (url.includes('/stream?')) return new Response(new ReadableStream({start(c) { stream = c; }}));
      requests.push(url);
      return new Response(new Uint8Array([1, 2]), {headers: {'Content-Type': 'audio/wav'}});
    },
  };
  const prior = new Map();
  t.after(async () => {
    element('forget').dispatchEvent(new Event('click'));
    await settle();
    for (const [name, descriptor] of prior) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  });
  for (const [name, value] of Object.entries(browser)) {
    prior.set(name, Object.getOwnPropertyDescriptor(globalThis, name));
    Object.defineProperty(globalThis, name, {configurable: true, value});
  }
  t.mock.method(HandsFree.prototype, 'start', async function () {
    listener = this;
    if (startup) await startup;
    if (!this.stopped) this.rearm();
  });
  await import(`../app/web/voice_companion/companion.js?test=${encodeURIComponent(t.name)}`);
  const click = async id => { element(id).dispatchEvent(new Event('click')); await settle(); };
  if (enable) {
    await click('hands-free');
    if (fresh) {
      listener.handlers.begin();
      listener.handlers.audio(new ArrayBuffer(2560));
      listener.handlers.end();
      await settle();
    } else context.state = 'suspended';
  }
  async function send(message_type, extra = {}) {
    const message = {id: 'two', message_type, plain_text: 'Four', metadata: {turn_id: 'turn:one'}, ...extra};
    const event = JSON.stringify({event_type: 'message.created', message});
    stream.enqueue(new TextEncoder().encode('data: ' + event + '\n\n'));
    await settle();
  }
  return {send, element, click, requests, speaker, resume, get listener() { return listener; }, commits, preparations, frames};
}

test('a lost receipt retries the same opted-in photo and recording together', async t => {
  let camera;
  t.mock.method(LiveCamera.prototype, 'start', async function () { camera = this; });
  const c = await companion(t, {enable: false, fresh: true, lostReceipts: 1});
  await c.click('camera');
  camera.onTask([Uint8Array.of(1, 2).buffer], true, null, Uint8Array.of(255, 216, 255, 217));
  await settle();
  const packet = [{type: 'photo', size: 4}, [255, 216, 255, 217], [1, 2]];
  assert.deepEqual(c.frames, packet);
  assert.equal(c.commits.length, 1);
  navigator.onLine = true;
  window.dispatchEvent(new Event('online'));
  await settle();
  assert.deepEqual(c.frames, [...packet, ...packet]);
  assert.equal(c.commits.length, 2);
  assert.deepEqual(c.commits[1], c.commits[0]);
});

for (const action of ['recover', 'discard', 'mute', 'hide', 'forget']) {
  test(`offline recording keeps one retry for reconnection (${action})`, async t => {
    const c = await companion(t, {lostReceipts: 1, decision: 'ignore'});
    assert.ok(c.listener.handlers.wake());
    assert.ok(c.listener.handlers.begin());
    c.listener.handlers.audio(new ArrayBuffer(2560));
    c.listener.handlers.end();
    await settle();
    assert.equal(c.commits.length, 1);
    assert.equal(c.element('discard').disabled, false);
    assert.match(c.element('status').textContent, /connection/);
    if (action === 'hide') {
      document.hidden = true;
      document.dispatchEvent(new Event('visibilitychange'));
    } else if (action !== 'recover') await c.click(action === 'mute' ? 'hands-free' : action);
    navigator.onLine = true;
    window.dispatchEvent(new Event('online'));
    await settle();
    assert.equal(c.commits.length, action === 'recover' ? 2 : 1);
    if (action === 'recover') assert.deepEqual(c.commits[1], c.commits[0]);
    if (action === 'mute' || action === 'hide') {
      document.hidden = false;
      assert.equal(c.element('retry').hidden, false);
      await c.click('retry');
      assert.deepEqual(c.commits[1], c.commits[0]);
    }
  });
}

test('a long outage leaves the saved recording available for manual retry without looping', async t => {
  t.mock.timers.enable({apis: ['setTimeout']});
  const c = await companion(t, {lostReceipts: 2, decision: 'ignore'});
  assert.ok(c.listener.handlers.begin());
  c.listener.handlers.audio(new ArrayBuffer(2560));
  c.listener.handlers.end();
  await settle();
  t.mock.timers.tick(11999);
  await settle();
  assert.equal(c.commits.length, 1);
  t.mock.timers.tick(1);
  await settle();
  assert.equal(c.commits.length, 2);
  assert.equal(c.element('retry').hidden, false);
  navigator.onLine = true;
  window.dispatchEvent(new Event('online'));
  t.mock.timers.tick(60000);
  await settle();
  assert.equal(c.commits.length, 2);
  await c.click('retry');
  assert.deepEqual(c.commits, Array(3).fill(c.commits[0]));
  assert.equal(c.element('retry').hidden, true);
});

test('an idle wake can prepare capture without submitting a clip, even if preparation fails', async t => {
  const c = await companion(t, {enable: false, fresh: true, prepareStatus: 503});
  await c.click('hands-free');
  assert.equal(c.listener.state, 'armed');
  assert.equal(c.listener.handlers.wake(), true);
  await settle();
  assert.equal(c.preparations.length, 2);
  assert.deepEqual(c.preparations[1], {url: '/conversations/voice/prepare?conversation_id=chat&standby=false',
    method: 'POST', body: undefined, credentials: 'omit'});
  assert.deepEqual(c.commits, []);
  assert.deepEqual(c.requests, []);
  c.listener.followup();
  assert.equal(c.listener.handlers.wake(), true);
  assert.equal(c.preparations.length, 2);
});

test('hands-free prepares only the paired model after microphone setup and tolerates a failed warmup', async t => {
  const c = await companion(t, {enable: false, fresh: true, prepareStatus: 503});
  assert.deepEqual(c.preparations, []);
  await c.click('hands-free');
  assert.deepEqual(c.preparations, [{url: '/conversations/voice/prepare?conversation_id=chat',
    method: 'POST', body: undefined, credentials: 'omit'}]);
  assert.match(c.element('status').textContent, /Listening for .*Hey JARVIS/);
  assert.deepEqual(c.commits, []);
  await c.click('hands-free');
  assert.equal(c.element('status').textContent, 'Ready to record');
  assert.equal(c.preparations.length, 1);
});

for (const outcome of ['muted', 'denied']) {
  test(`no model preparation when microphone startup is ${outcome}`, async t => {
    const gate = Promise.withResolvers();
    const c = await companion(t, {enable: false, fresh: true, startup: gate.promise});
    await c.click('hands-free');
    assert.equal(c.preparations.length, 0);
    if (outcome === 'muted') {
      await c.click('hands-free');
      gate.resolve();
    } else gate.reject(new DOMException('Blocked', 'NotAllowedError'));
    await settle();
    assert.equal(c.element('status').textContent, 'Ready to record');
    assert.equal(c.preparations.length, 0);
    assert.deepEqual(c.commits, []);
  });
}

async function playingReceipt(t, decision, supportsWakeHint) {
  t.mock.timers.enable({apis: ['setTimeout']});
  const finish = Promise.withResolvers();
  let signal;
  t.mock.method(PcmPlayback.prototype, 'playFile', async function () {
    signal = this.controller.signal;
    this.playing = true;
    this.changed();
    await finish.promise;
  });
  const c = await companion(t, {fresh: true, decision, supportsWakeHint});
  t.mock.timers.tick(650);
  await settle();
  assert.match(c.requests[0], /progress=received/);
  assert.equal(signal.aborted, false);
  return {...c, signal, finish: async () => { finish.resolve(); await settle(); }};
}

test('one waiting cue follows a long silence, then the answer plays once', async t => {
  const c = await playingReceipt(t);
  await c.finish();
  t.mock.timers.tick(11999);
  await settle();
  assert.equal(c.requests.length, 1);
  t.mock.timers.tick(1);
  await settle();
  assert.match(c.requests[1], /messages\/one\/speech\?progress=waiting/);
  t.mock.timers.tick(60000);
  await settle();
  assert.equal(c.requests.length, 2);
  await c.send('assistant_text');
  assert.equal(c.requests.length, 3);
  assert.match(c.requests[2], /messages\/two\/speech/);
});

for (const action of ['answer', 'approval', 'stop', 'hide', 'workflow', 'offline', 'wake', 'speaking', 'quiet']) {
  test(`a pending waiting cue stays silent on ${action}`, async t => {
    const c = await playingReceipt(t, 'quiet');
    await c.finish();
    if (action === 'stop') await c.click('stop');
    if (action === 'answer') await c.send('assistant_text');
    if (action === 'approval') {
      await c.send('approval_request', {approval_request_id: 'review'});
      await c.send('approval_result', {id: 'three', approval_request_id: 'review'});
    }
    if (action === 'workflow') await c.send('execution_started');
    if (action === 'offline') navigator.onLine = false;
    if (action === 'hide') {
      document.hidden = true;
      document.dispatchEvent(new Event('visibilitychange'));
      document.hidden = false;
    }
    if (action === 'wake') {
      assert.ok(c.listener.handlers.wake());
      c.listener.listen('request', 6000);
    }
    if (action === 'speaking' || action === 'quiet') {
      assert.ok(c.listener.handlers.wake());
      assert.ok(c.listener.handlers.begin());
      c.listener.handlers.audio(new ArrayBuffer(2560));
      if (action === 'quiet') c.listener.handlers.end();
      await settle();
    }
    t.mock.timers.tick(60000);
    await settle();
    assert(!c.requests.some(url => url.includes('progress=waiting')));
  });
}

test('the spelling button names the excerpt and replays only the saved message', async t => {
  const c = await companion(t, {enable: false});
  const text = 'The pickup location is Garden Room.';
  await c.send('assistant_text', {plain_text: text, spell_target: 'Garden Room'});
  assert.equal(c.element('spell').hidden, false);
  assert.equal(c.element('spell').textContent, 'Spell Garden Room');
  await c.click('spell');
  assert.match(c.requests.at(-1), /messages\/two\/speech\?.*spell=true/);
  assert.doesNotMatch(c.requests.at(-1), /Garden|Room/);
  assert.equal(c.element('reply').textContent, text);
  assert.equal(c.commits.length, 0);
});

test('a spelling target outside the saved answer is ignored', async t => {
  const c = await companion(t, {enable: false});
  await c.send('assistant_text', {plain_text: 'The alternatives are Hill Street or Oak Road.', spell_target: 'Other'});
  assert.equal(c.element('spell').hidden, true);
});

test('a partial answer stays legible with an incomplete warning on the companion', async t => {
  const c = await companion(t, {enable: false});
  await c.send('assistant_text', {plain_text: 'The first is', metadata: {turn_id: 'turn:one', output_truncated: true}});
  assert.equal(c.element('reply').textContent, 'Reply incomplete. The first is');
  assert.equal(c.commits.length, 0);
});

test('an answer is visible immediately and starts speaking after the receipt finishes', async t => {
  const c = await playingReceipt(t);
  await c.send('assistant_text');
  assert.equal(c.element('reply').textContent, 'Four');
  assert.equal(c.element('play').textContent, 'Play reply');
  assert.equal(c.requests.length, 1);
  assert.equal(c.signal.aborted, false);
  await c.finish();
  assert.match(c.requests[1], /messages\/two\/speech/);
  assert.equal(c.speaker.plays, 1);
});

test('a server without wake hint support still gets the original overlap frame', async t => {
  const c = await playingReceipt(t, 'ignore', false);
  assert.ok(c.listener.handlers.wake());
  assert.ok(c.listener.handlers.begin());
  c.listener.handlers.audio(new ArrayBuffer(2560));
  c.listener.handlers.end();
  await settle();
  assert.equal(c.commits[1].overlap_message_id, 'one');
  assert.equal(c.commits[1].wake_detected, undefined);
  assert.equal(c.signal.aborted, false);
  await c.finish();
});

test('a wake alone leaves the receipt and subsequent result audible', async t => {
  const c = await playingReceipt(t);
  await c.send('assistant_text');
  assert.equal(c.listener.handlers.wake(), true);
  assert.equal(c.preparations.length, 1);
  assert.equal(c.signal.aborted, false);
  await c.finish();
  assert.equal(c.requests.length, 2);
  assert.match(c.requests[1], /messages\/two\/speech/);
});

for (const decision of ['ignore', 'quiet']) {
  test(`paired speech during playback waits for an overlap decision (${decision})`, async t => {
    const c = await playingReceipt(t, decision);
    assert.equal(c.listener.handlers.wake(), true);
    assert.equal(c.listener.handlers.begin(), true);
    c.listener.handlers.audio(new ArrayBuffer(2560));
    assert.equal(c.signal.aborted, false);
    c.listener.handlers.end();
    await settle();
    assert.equal(c.commits[1].overlap_message_id, 'one');
    assert.equal(c.commits[1].wake_detected, true);
    assert.equal(c.signal.aborted, decision === 'quiet');
    assert.equal(c.element('transcript').textContent, 'A question');
    await c.finish();
  });
}

for (const decision of ['ignore', 'quiet']) {
  test(`a reply arriving during microphone capture stays audible until a decision (${decision})`, async t => {
    const c = await playingReceipt(t, decision);
    assert.ok(c.listener.handlers.begin());
    c.listener.handlers.audio(new ArrayBuffer(2560));
    await c.send('assistant_text');
    await c.finish();
    assert.equal(c.speaker.plays, 1);
    assert.equal(c.speaker.paused, false);
    c.listener.handlers.changed();
    assert.equal(c.element('status').textContent, 'Speaking and recording');
    c.listener.handlers.end();
    await settle();
    assert.equal(c.commits[1].overlap_message_id, 'one');
    assert.equal(c.commits[1].wake_detected, undefined);
    assert.equal(c.speaker.paused, decision === 'quiet');
    assert.equal(c.speaker.plays, 1);
  });
}

for (const action of ['quiet', 'request']) {
  for (const target of ['manual replay', 'different answer']) {
    test(`late ${action} preserves ${target}`, async t => {
      const gate = Promise.withResolvers();
      t.after(() => gate.resolve({overlap_decision: 'ignore'}));
      const c = await companion(t, {decision: gate.promise, previous: {
        origin: 'earlier', transcript: 'Previous question', replyId: 'prior', reply: 'Earlier answer', done: true,
      }});
      await c.send('assistant_text');
      assert.ok(c.listener.handlers.begin());
      c.listener.handlers.audio(new ArrayBuffer(2560));
      c.listener.handlers.end();
      await settle();
      assert.equal(c.commits.at(-1).overlap_message_id, 'two');
      const picker = c.element('request-picker');
      if (target === 'manual replay') {
        await c.click('play');
      } else {
        assert.equal(picker.disabled, false);
        picker.value = 'earlier';
        picker.dispatchEvent(new Event('change'));
      }
      await c.click('play');
      assert.equal(c.speaker.plays, 2);
      const src = c.speaker.src;
      gate.resolve(action === 'quiet' ? {overlap_decision: 'quiet'} :
        {message: {id: 'correction', plain_text: 'A correction'}});
      await settle();
      assert.equal(c.speaker.paused, false);
      assert.equal(c.speaker.src, src);
      assert.equal(c.speaker.plays, 2);
      assert.equal(picker.value, target === 'manual replay' ? 'one' : 'earlier');
      assert.equal(picker.options.some(item => item.value === 'correction'), action === 'request');
      if (action === 'request') {
        await c.send('assistant_text', {id: 'answer', plain_text: 'Updated', metadata: {turn_id: 'turn:correction'}});
        assert.equal(c.speaker.src, src);
        assert.equal(c.speaker.plays, 2);
        assert.equal(c.speaker.paused, false);
        picker.value = 'correction';
        picker.dispatchEvent(new Event('change'));
        assert.equal(c.element('reply').textContent, 'Updated');
      }
    });
  }
}

test('hands-free file replay renews the echo reference while resume uses the existing file', async t => {
  const c = await companion(t);
  await c.send('assistant_text');
  const original = c.speaker.src;
  assert.equal(c.requests.length, 1);
  await c.click('play');
  assert.equal(c.speaker.paused, true);
  await c.click('play');
  assert.equal(c.speaker.src, original);
  assert.equal(c.speaker.paused, false);
  assert.equal(c.requests.length, 1);
  c.speaker.paused = true;
  c.speaker.ended = true;
  c.speaker.dispatchEvent(new Event('ended'));
  assert.equal(c.requests.length, 1);
  await c.click('play');
  assert.equal(c.requests.length, 2);
  assert.match(c.requests[1], /messages\/two\/speech/);
  assert.notEqual(c.speaker.src, original);
  assert.equal(c.speaker.plays, 3);
});

test('a wake followed by a request switch cannot target the newly selected review', async t => {
  const c = await companion(t, {decision: 'ignore', previous: {
    origin: 'older', transcript: 'Other request', reviews: [{id: 'other', messageId: 'approval'}],
  }});
  assert.ok(c.listener.handlers.wake());
  c.listener.listen('request', 6000);
  const frame = () => new Int16Array(1280).fill(800).buffer;
  c.listener.acceptAudio(frame()); // First 80 ms still local while confirming onset.
  const picker = c.element('request-picker');
  assert.equal(picker.disabled, false);
  picker.value = 'older';
  picker.dispatchEvent(new Event('change'));
  c.listener.worker = {postMessage() {}, terminate() {}};
  c.listener.acceptAudio(frame());
  if (c.listener.state === 'capturing') c.listener.end();
  await settle();
  assert.deepEqual(c.commits, []);
  assert.equal(c.listener.state, 'armed');
  assert.equal(c.listener.lead.length, 0);
  assert.ok(c.listener.handlers.wake());
  c.listener.listen('request', 6000);
  c.listener.acceptAudio(frame());
  c.listener.acceptAudio(frame());
  c.listener.end();
  await settle();
  assert.equal(c.commits.length, 1);
  assert.equal(c.commits[0].stop_target, 'older');
  assert.equal(c.commits[0].overlap_message_id, 'approval');
});

test('a wake on the last syllable still screens the clip after the speaker goes idle', async t => {
  const c = await companion(t, {decision: 'ignore'});
  await c.send('assistant_text');
  assert.ok(c.listener.handlers.wake());
  c.listener.listen('request', 6000);
  c.speaker.paused = true;
  c.speaker.dispatchEvent(new Event('ended'));
  assert.ok(c.listener.handlers.begin());
  c.listener.handlers.audio(new ArrayBuffer(2560));
  c.listener.handlers.end();
  await settle();
  assert.equal(c.commits[0].overlap_message_id, 'two');
  assert.equal(c.speaker.plays, 1);
});

test('an approval arriving during side speech still plays once', async t => {
  const c = await companion(t, {decision: 'ignore'});
  assert.ok(c.listener.handlers.begin());
  c.listener.handlers.audio(new ArrayBuffer(2560));
  await c.send('approval_request', {approval_request_id: 'pending'});
  assert.equal(c.speaker.plays, 1);
  c.listener.handlers.end();
  await settle();
  assert.equal(c.speaker.paused, false);
  assert.equal(c.speaker.plays, 1);
});

test('a review resolved during the receipt is never read out', async t => {
  const c = await playingReceipt(t);
  await c.send('approval_request', {approval_request_id: 'pending'});
  await c.send('approval_result', {approval_request_id: 'pending'});
  await c.finish();
  assert.equal(c.requests.length, 1);
  assert.ok(c.element('play-approval').hidden);
});

test('switching tabs during a receipt cancels the pending answer even on a quick return', async t => {
  const c = await playingReceipt(t);
  await c.send('assistant_text');
  document.hidden = true;
  document.dispatchEvent(new Event('visibilitychange'));
  document.hidden = false;
  document.dispatchEvent(new Event('visibilitychange'));
  await c.finish();
  assert.equal(c.signal.aborted, true);
  assert.equal(c.requests.length, 1);
  assert.equal(c.element('reply').textContent, 'Four');
});

test('manual replay preempts the receipt without a second automatic playback', async t => {
  const c = await playingReceipt(t);
  await c.send('assistant_text');
  await c.click('play');
  assert.equal(c.signal.aborted, true);
  await c.finish();
  assert.equal(c.requests.length, 2);
  assert.equal(c.speaker.plays, 1);
});

test('a stalled receipt cannot hold up the answer indefinitely', async t => {
  const c = await playingReceipt(t);
  await c.send('assistant_text');
  t.mock.timers.tick(1600);
  await settle();
  assert.equal(c.signal.aborted, true);
  await c.finish();
  assert.equal(c.speaker.plays, 1);
  assert.equal(c.requests.length, 2);
});

test('a restored tab waits for interaction before fetching audio', async t => {
  const c = await companion(t, {enable: false});
  await c.send('assistant_text');
  assert.equal(c.element('reply').textContent, 'Four');
  assert.deepEqual(c.requests, []);
});

test('blocked automatic playback exposes a retry and plays the same file on tap', async t => {
  const c = await companion(t, {block: true});
  await c.send('assistant_text');
  assert.match(c.element('error').textContent, /Play reply/);
  assert.ok(c.element('error').scrolled);
  assert.equal(c.speaker.plays, 0);
  await c.click('play');
  assert.equal(c.speaker.plays, 1);
  assert.equal(c.element('error').hidden, true);
  assert.deepEqual(c.requests, ['/conversations/chat/messages/two/speech']);
});

test('approval fallback checks pending status again and releases its audio on a decision', async t => {
  const c = await companion(t);
  await c.send('approval_request', {approval_request_id: 'pending'});
  assert.equal(c.speaker.plays, 1);
  await c.click('play-approval');
  await c.click('play-approval');
  assert.deepEqual(c.requests, Array(2).fill('/conversations/chat/messages/two/speech?pending_approval=true'));
  await c.send('approval_result', {approval_request_id: 'pending'});
  assert.ok(c.speaker.paused);
  assert.equal(c.speaker.src, '');
  assert.ok(c.element('play-approval').hidden);
});

test('Stop while the audio context is resuming prevents a late approval prompt', async t => {
  const c = await companion(t, {delayResume: true});
  await c.send('approval_request', {approval_request_id: 'pending'});
  await c.click('stop');
  c.resume.resolve();
  await settle();
  assert.deepEqual(c.requests, ['/conversations/chat/turns/one/stop']);
  assert.equal(c.speaker.plays, 0);
});
