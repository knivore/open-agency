// Run only against companion_review.py on the disposable loopback port.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {recordedMicrophone, finalAudio} = require('./companion_idle.cjs');

const [port, chat, first, directory, wake, output] = process.argv.slice(2);
assert(/^\d+$/.test(port) && process.env.TRIAL_KEY && ['lunch', 'dinner'].includes(first));
const base = 'http://127.0.0.1:' + port;
const second = first === 'lunch' ? 'dinner' : 'lunch';
const stopOnly = process.argv.includes('--stop-only');
const losses = process.argv.includes('--lose-receipts') ? Number(process.argv[process.argv.indexOf('--lose-receipts') + 1]) : 0;
const expectedSockets = 3 + losses;
const outage = process.argv.includes('--brief-outage');
const places = {lunch: 'River Park', dinner: 'Maple Hall'};
const trace = row => console.log(JSON.stringify({at: Date.now(), ...row}));

async function run(page) {
  const headers = {authorization: 'Bearer ' + process.env.TRIAL_KEY, 'content-type': 'application/json'};
  const root = base + '/conversations/' + encodeURIComponent(chat);
  const invite = await fetch(root + '/voice/pairing', {
    method: 'POST', headers, body: JSON.stringify({name: 'Disposable review handset'}),
  });
  assert(invite.ok, String(invite.status));
  const clips = {wake: fs.readFileSync(wake, 'base64')};
  if (losses) clips.math = fs.readFileSync(path.join(path.dirname(wake), 'math.wav'), 'base64');
  for (const name of ['launch-' + first, 'aside', 'correct-' + second, 'stop']) {
    clips[name] = fs.readFileSync(path.join(directory, name + '.wav'), 'base64');
  }
  const commits = [], results = [], streams = [], errors = [];
  let sockets = 0;
  let rate;
  page.on('pageerror', error => errors.push(error.message));
  page.on('websocket', socket => {
    sockets++;
    socket.on('framesent', ({payload}) => {
      if (typeof payload !== 'string') return;
      const frame = JSON.parse(payload);
      if (frame.type !== 'commit') return;
      commits.push({...frame, at: Date.now()});
      trace({commit: commits.length, target: frame.stop_target, overlap: frame.overlap_message_id,
        woke: frame.wake_detected});
    });
    socket.on('framereceived', ({payload}) => {
      if (typeof payload !== 'string') return;
      const frame = JSON.parse(payload);
      if (frame.type === 'error') errors.push(frame.detail);
      if (frame.type !== 'accepted') return;
      results.push(frame.result);
      trace({accepted: results.length, ms: Date.now() - commits.at(-1).at,
        heard: frame.result.message?.plain_text, decision: frame.result.overlap_decision,
        stopped: frame.result.stopped_turn_id});
    });
  });
  page.on('response', response => {
    const url = new URL(response.url());
    if (!url.pathname.endsWith('/speech')) return;
    const q = url.searchParams;
    const kind = q.has('workflow_approval_id') ? 'workflow' : q.has('pending_approval') ? 'review'
      : q.get('progress') || 'final';
    trace({speech: kind, status: response.status()});
    if (!response.ok()) return;
    streams.push(kind);
    if (kind === 'final') {
      rate = Number(response.headers()['x-agency-audio-sample-rate']);
    }
  });
  await page.addInitScript(recordedMicrophone, clips);
  await page.goto(base + '/voice-companion');
  await page.getByLabel('Pairing code').fill((await invite.json()).code);
  const click = name => page.getByRole('button', {name, exact: true}).click();
  const status = (regex, timeout = 30000) => page.locator('#status').filter({hasText: regex}).waitFor({timeout});
  const feed = name => page.evaluate(n => feed(n), name);
  const wait = async (check, label, timeout = 30000) => {
    const deadline = Date.now() + timeout;
    while (!check()) {
      if (errors.length || Date.now() >= deadline) throw Error(JSON.stringify({label, errors, streams}));
      await page.waitForTimeout(80);
    }
  };
  async function speak(name, replay = false) {
    await status(/Listening for .*Hey Jarvis/i);
    await feed('wake');
    await status(/Listening for your request/, 5000);
    if (replay) {
      await page.locator('#play-approval').click();
      await wait(() => streams.filter(k => k === 'workflow').length === 2, 'replayed review');
      await page.waitForFunction(() => played.starts > played.ends);
    }
    await page.waitForTimeout(350);
    await feed(name);
    trace({spoken: name, playback: await page.evaluate(() => played)});
  }
  await click('Pair this device');
  await status(/Ready to record/);
  await click('Enable hands-free');
  await status(/Listening for .*Hey Jarvis/i);
  await page.waitForTimeout(3000);
  await speak('launch-' + first);
  await wait(() => streams.includes('workflow'), 'first command review', 65000);
  await page.waitForFunction(() => played.starts > played.ends);
  const stops = await page.evaluate(() => played.stops);
  await speak('aside');
  await wait(() => results.length >= 2, 'aside decision');
  assert.equal(results[1].overlap_decision, 'ignore');
  await status(/Waiting for approval in Workflow Runs/);
  await page.waitForFunction(() => played.starts === played.ends);
  assert.equal(await page.evaluate(() => played.stops), stops, 'Side speech interrupted the review');
  await speak(stopOnly ? 'stop' : 'correct-' + second, true);
  if (outage) {
    await wait(() => commits.length === 3, 'submission before outage');
    await page.context().setOffline(true);
    assert.equal(await page.evaluate(() => navigator.onLine), false);
    await page.waitForTimeout(4000);
    trace({offline: true, sockets, submissions: commits.length, status: await page.locator('#status').innerText()});
    assert.equal(sockets, 3, 'Retry attempted while offline');
    await page.context().setOffline(false);
  }
  if (losses === 2) {
    await status(/Recording ready to retry/);
    // Wait until the work has already finished. A later retry must recover the
    // saved result even if the live message stream moved on before reconnect.
    if (!stopOnly) {
      await page.waitForTimeout(1500);
      const deadline = Date.now() + 55000;
      while (true) {
        const report = await fetch(root + '/messages', {headers});
        assert(report.ok);
        const history = (await report.json()).items;
        if (history.some(m => m.message_type === 'execution_completed' && m.plain_text.includes(places[second]))) break;
        assert(Date.now() < deadline, 'Replacement never completed while disconnected');
        await page.waitForTimeout(250);
      }
    }
    trace({retry: true, accepted: results.length});
    await click('Retry recording');
  }
  await wait(() => results.length >= 3, 'correction acceptance');
  const corrected = await page.evaluate(() => played);
  trace({afterCorrection: corrected, commitAt: commits[2].at});
  if (stopOnly) assert(corrected.stops > stops && corrected.lastStop >= commits[2].at,
    'Review was not interrupted after commit');
  const original = results[0].message.id;
  for (const frame of commits.slice(1)) {
    assert.equal(frame.stop_target, original);
    assert.equal(frame.overlap_message_id, original);
    assert.equal(frame.wake_detected, true);
  }
  assert.equal(results[2].stopped_turn_id, 'turn:' + original);
  assert.match(results[2].message.plain_text.toLowerCase(), stopOnly ? /^stop[.!]?$/ : new RegExp(second));
  await wait(() => streams.includes('final'), 'corrected outcome', 70000);
  await status(/Listening for a follow-up/);
  const reply = await page.locator('#reply').innerText();
  assert(stopOnly ? reply.startsWith('Stop requested') : reply.includes(places[second]) && !reply.includes(places[first]), reply);
  assert.equal(streams.filter(k => k === 'final').length, 1);
  assert.deepEqual([commits.length, results.length], [expectedSockets, 3]);
  for (const retry of commits.slice(3)) assert.equal(retry.recording_id, commits[2].recording_id);
  const history = (await (await fetch(root + '/messages', {headers})).json()).items;
  assert.equal(history.filter(m => m.metadata?.stopped_turn_id === 'turn:' + original).length, 1);
  const starts = history.filter(m => m.message_type === 'execution_started');
  assert.equal(starts.length, stopOnly ? 1 : 2);
  if (!stopOnly) {
    assert.equal(history.filter(m => m.id === results[2].message.id).length, 1);
    assert.equal(history.filter(m => m.message_type === 'execution_completed'
      && m.metadata?.turn_id === 'turn:' + results[2].message.id).length, 1);
  }
  const playback = await page.evaluate(() => played);
  assert(playback.nonSilent && playback.starts === playback.ends);
  const signal = kind => playback.signals.find(s => s.kind === kind &&
    (kind === 'final' ? s.signal > commits[2].at : s.signal < commits[1].at))?.signal;
  assert(signal('workflow') > commits[0].at && signal('final') > commits[2].at);
  const offset = kind => signal(kind) ? signal(kind) - commits[0].at : null;
  trace({receivedMs: offset('received'), waitingMs: offset('waiting'), reviewMs: offset('review'),
    workflowMs: offset('workflow'), correctedReplyMs: signal('final') - commits[2].at});
  const body = await finalAudio(page);
  const end = Buffer.concat([Buffer.from([0]), Buffer.from('AGENCY_PCM_END'), Buffer.from([255])]);
  assert(rate && body.subarray(-end.length).equals(end));
  const pcm = body.subarray(0, -end.length);
  assert(pcm.length % 2 === 0 && pcm.some(x => x));
  fs.writeFileSync(output, pcm, {flag: 'wx'});
  trace({reply, playback, rate, seconds: pcm.length / rate / 2, streams});
  // Change selection while the device is listening after a wake. An old wake
  // must not authorize sending speech against the newly selected turn.
  const picker = page.locator('#request-picker');
  assert.equal(await picker.inputValue(), results[2].message.id);
  await feed('wake');
  await status(/Listening for your request/, 5000);
  await picker.selectOption(original);
  await status(/Listening for .*Hey Jarvis/i, 2000);
  await feed('stop');
  await page.waitForTimeout(1500);
  assert.deepEqual([sockets, commits.length, results.length], [expectedSockets, expectedSockets, 3]);
  assert.equal(await picker.inputValue(), original);
  trace({switched: true, sockets, commits: commits.length});
  if (losses) {
    // A new utterance after recovery must get its own recording and answer.
    await speak('math');
    await wait(() => results.length === 4, 'new recording after reconnect');
    assert.match(results[3].message.plain_text, /\b(?:6|six)\s+(?:times|x|×)\s+(?:7|seven)\b/i,
      'Check that math.wav asks for six times seven');
    assert(!commits.slice(0, -1).some(c => c.recording_id === commits.at(-1).recording_id));
    assert.equal(sockets, expectedSockets + 1);
    assert(!results[3].stopped_turn_id);
    assert(!results.slice(0, 3).some(r => r.message?.id === results[3].message.id));
    await wait(() => streams.filter(k => k === 'final').length === 2, 'answer after reconnect');
    await status(/Listening for a follow-up/);
    const answer = await page.locator('#reply').innerText();
    assert.match(answer.trim(), /\b(?:42|forty[- ]two)[.!]?$/i);
    assert.equal(await picker.inputValue(), results[3].message.id);
    const fresh = await finalAudio(page);
    assert(fresh.subarray(-end.length).equals(end) && fresh.subarray(0, -end.length).some(x => x));
    assert.equal(await page.evaluate(() => track.readyState), 'live');
    assert(await page.evaluate(n => played.nonSilent > n && played.starts === played.ends, playback.nonSilent));
    fs.writeFileSync(output + '.fresh', fresh.subarray(0, -end.length), {flag: 'wx'});
    trace({fresh: answer, freshRate: rate});
  }
  await click('Mute microphone');
  assert.equal(await page.evaluate(() => track.readyState), 'ended');
  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await chromium.launch({args: ['--mute-audio'], executablePath: process.env.CHROMIUM_PATH});
  const page = await browser.newPage({viewport: {width: 390, height: 844}});
  try {
    await run(page);
  } catch (error) {
    trace({status: await page.locator('#status').innerText(), result: await page.locator('#reply').innerText()});
    throw error;
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
