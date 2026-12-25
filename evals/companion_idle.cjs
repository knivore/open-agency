// Run against companion_idle.py with recorded clips and a disposable owner.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const [model, chat, condition, directory, width = '390'] = process.argv.slice(2);
assert(/^\d+$/.test(process.env.TRIAL_PORT || '17843'));
const base = 'http://127.0.0.1:' + (process.env.TRIAL_PORT || '17843');
const root = base + '/conversations/' + encodeURIComponent(chat);
const headers = {authorization: 'Bearer ' + process.env.TRIAL_KEY, 'content-type': 'application/json'};
const control = condition === 'control';

// Only the physical input and output devices are substituted. The page uses
// its shipped worklet, wake detector, encoder, WebSocket and PCM playback.
function recordedMicrophone(clips) {
  let context, destination;
  navigator.mediaDevices.getUserMedia = async () => {
    context = new AudioContext();
    await context.resume();
    destination = context.createMediaStreamDestination();
    window.track = destination.stream.getAudioTracks()[0];
    return destination.stream;
  };
  window.feed = async name => {
    const source = context.createBufferSource();
    const bytes = Uint8Array.from(atob(clips[name]), b => b.charCodeAt(0));
    source.buffer = await context.decodeAudioData(bytes.buffer);
    source.connect(destination);
    await new Promise(resolve => { source.onended = resolve; source.start(); });
  };
  window.played = {starts: 0, ends: 0, stops: 0, nonSilent: 0};
  // Observe the running output graph separately from HTTP receipts and
  // scheduled buffers. Never connect the simulated microphone to this tap.
  const fetch = window.fetch.bind(window);
  let stream;
  window.fetch = async (...args) => {
    const response = await fetch(...args);
    const url = new URL(response.url);
    if (response.ok && url.pathname.endsWith('/speech')) {
      const kind = url.searchParams.get('progress') || (url.searchParams.has('pending_approval') ? 'review' :
        url.searchParams.has('workflow_approval_id') ? 'workflow' : 'final');
      stream = {kind, headers: Date.now()};
      (played.signals ??= []).push(stream);
      // Keep the exact response delivered to the page. DevTools can discard
      // its copy of a streamed body before the host inspects it.
      if (kind === 'final') window.finalAudio = response.clone().arrayBuffer();
    }
    return response;
  };
  const taps = new WeakMap();
  function observe(source, event) {
    if (!event || event.signal) return;
    let tap = taps.get(event);
    if (!tap) {
      tap = source.context.createAnalyser();
      taps.set(event, tap);
      const samples = new Float32Array(tap.fftSize);
      function check() {
        if (event !== stream || source.context.state === 'closed') return;
        tap.getFloatTimeDomainData(samples);
        if (samples.some(x => Math.abs(x) > .005)) event.signal = Date.now();
        else if (Date.now() - event.headers < 10000) requestAnimationFrame(check);
      }
      requestAnimationFrame(check);
    }
    source.connect(tap);
  }
  const prototype = AudioBufferSourceNode.prototype;
  const {start, stop} = prototype;
  prototype.start = function (...args) {
    if (this.context !== context && this.buffer) {
      played.starts++;
      observe(this, stream);
      if (this.context.state === 'running' && this.buffer.getChannelData(0).some(x => Math.abs(x) > .005)) {
        played.nonSilent++;
      }
      this.addEventListener('ended', () => {
        played.ends++;
        if (played.ends === played.starts) played.lastEnd = Date.now();
      }, {once: true});
    }
    return start.apply(this, args);
  };
  prototype.stop = function (...args) {
    if (this.context !== context && this.buffer) {
      played.stops++;
      played.lastStop = Date.now();
    }
    return stop.apply(this, args);
  };
}

async function finalAudio(page) {
  const base64 = await page.evaluate(async () => new Uint8Array(await window.finalAudio).toBase64());
  return Buffer.from(base64, 'base64');
}

async function waitForExpiry(page) {
  const start = Date.now();
  let seen = false;
  while (Date.now() - start < 450000) {
    await page.waitForTimeout(2000);
    const response = await fetch('http://127.0.0.1:11434/api/ps');
    assert(response.ok);
    const loaded = (await response.json()).models.some(entry => entry.model === model);
    assert.match(await page.locator('#status').innerText(), /Listening for .*Hey JARVIS/);
    if (seen && !loaded) return Date.now() - start;
    seen ||= loaded;
  }
  throw Error('Did not observe the specified model load and then expire');
}

async function run(page) {
  assert(process.env.TRIAL_KEY && directory && ['control', 'wake', 'immediate'].includes(condition));
  const clips = Object.fromEntries(['wake', 'math'].map(name =>
    [name, fs.readFileSync(path.join(directory, name + '.wav'), 'base64')]));
  const invite = await fetch(root + '/voice/pairing', {
    method: 'POST', headers, body: JSON.stringify({name: 'Synthetic headset'}),
  });
  assert(invite.ok);
  const errors = [], preparations = [], streams = [];
  let sockets = 0, commits = 0, accepted = 0, opened, committed, prepared, rate, recognized;
  if (control) {
    // Withhold only the wake hint. Initial standby and real capture still run.
    await page.route('**/conversations/voice/prepare?**', route =>
      new URL(route.request().url()).searchParams.get('standby') === 'false'
        ? route.fulfill({status: 204}) : route.continue());
  }
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
  page.on('request', request => {
    const url = new URL(request.url());
    if (url.pathname.endsWith('/voice/prepare') && url.searchParams.get('standby') === 'false') {
      prepared = Date.now();
    }
  });
  page.on('response', response => {
    const url = new URL(response.url());
    if (url.pathname.endsWith('/voice/prepare')) {
      preparations.push([response.status(), url.searchParams.get('conversation_id'),
        response.request().method(), response.request().postData(), url.searchParams.get('standby')]);
    }
    if (url.pathname.endsWith('/speech') && response.ok()) {
      const kind = url.searchParams.get('progress') || 'final';
      streams.push({kind, ms: Date.now() - committed});
      if (kind === 'final') {
        rate = Number(response.headers()['x-agency-audio-sample-rate']);
      }
    }
  });
  page.on('websocket', socket => {
    opened = Date.now();
    sockets++;
    socket.on('framesent', ({payload}) => {
      if (typeof payload === 'string' && JSON.parse(payload).type === 'commit') {
        committed = Date.now();
        commits++;
      }
    });
    socket.on('framereceived', ({payload}) => {
      if (typeof payload === 'string' && JSON.parse(payload).type === 'accepted') {
        accepted++;
        recognized = Date.now() - committed;
      }
    });
  });
  await page.addInitScript(recordedMicrophone, clips);
  await page.goto(base + '/voice-companion');
  await page.getByLabel('Pairing code').fill((await invite.json()).code);
  const click = name => page.getByRole('button', {name, exact: true}).click();
  await click('Pair this device');
  await page.getByText('Ready to record', {exact: true}).waitFor();
  await click('Enable hands-free');
  await page.getByText(/Listening for .*Hey JARVIS/).waitFor();
  const immediate = condition === 'immediate';
  const idleMs = immediate ? 0 : await waitForExpiry(page);
  const standby = [204, chat, 'POST', null, null];
  assert.equal(sockets, 0);
  const messages = await fetch(root + '/messages', {headers});
  assert.deepEqual((await messages.json()).items, []);
  if (!immediate) await page.waitForTimeout(3000);
  await page.evaluate(() => feed('wake'));
  await page.getByText('Listening for your request').waitFor({timeout: 4500});
  await page.waitForTimeout(400);
  await page.evaluate(() => feed('math'));
  await page.waitForFunction(() => document.querySelector('#reply').textContent, null, {timeout: 55000});
  const answerMs = Date.now() - committed;
  const reply = await page.locator('#reply').innerText();
  assert.match(reply.trim(), /\b(?:42|forty[- ]two)[.!]?$/i);
  await page.getByText('Listening for a follow-up', {exact: true}).waitFor();
  assert.deepEqual(preparations, [standby, [204, chat, 'POST', null, 'false']]);
  assert.deepEqual([sockets, commits, accepted], [1, 1, 1]);
  assert(prepared < opened);
  assert.equal(streams.filter(s => s.kind === 'final').length, 1);
  const end = Buffer.concat([Buffer.from([0]), Buffer.from('AGENCY_PCM_END'), Buffer.from([255])]);
  const bytes = await finalAudio(page);
  assert(bytes.subarray(-end.length).equals(end),
    JSON.stringify({bytes: bytes?.length, rate, errors, streams, playback: await page.evaluate(() => played)}));
  const pcm = bytes.subarray(0, -end.length);
  assert(rate > 0 && pcm.length % 2 === 0 && pcm.some(x => x));
  const playback = await page.evaluate(() => window.played);
  assert(playback.nonSilent && playback.starts === playback.ends && !playback.stops,
    JSON.stringify({recognized, answerMs, streams, playback}));
  assert.deepEqual(playback.signals.map(s => s.kind), streams.map(s => s.kind));
  assert(streams.filter(s => s.kind === 'waiting').length <= 1);
  if (process.argv.includes('--expect-waiting')) {
    assert.deepEqual(streams.map(s => s.kind), ['received', 'waiting', 'final']);
  }
  for (const [i, event] of playback.signals.entries()) {
    assert(event.signal >= event.headers, 'Missing Web Audio signal for ' + event.kind);
    streams[i].signalMs = event.signal - committed;
  }
  assert.equal(await page.evaluate(() => track.readyState), 'live');
  await click('Mute microphone');
  await page.getByText('Ready to record', {exact: true}).waitFor();
  assert.equal(await page.evaluate(() => track.readyState), 'ended');
  assert.deepEqual(errors, []);
  if (process.env.TRIAL_PCM) fs.writeFileSync(process.env.TRIAL_PCM, pcm, {flag: 'wx'});
  console.log(JSON.stringify({model, chat, condition, idleMs, rate, leadMs: control ? 0 : opened - prepared,
    recognized, answerMs, streams, playback, reply}));
}

module.exports = {recordedMicrophone, finalAudio};

if (require.main === module) (async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH, args: ['--mute-audio']});
  try {
    await run(await browser.newPage({viewport: {width: Number(width), height: Number(width) > 500 ? 900 : 844}}));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
