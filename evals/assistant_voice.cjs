// Exercise both real Assistant submission paths on a disposable local stack.
// The caller supplies a synthetic microphone, a fresh account and known answers.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {recordedMicrophone, finalAudio} = require('./companion_idle.cjs');

async function replay(page, clips, emit, saveAudio) {
  const button = name => page.getByRole('button', {name, exact: true});
  // The phase marker has absolutely positioned children and no box of its own.
  const capture = status => page.locator('[data-voice-phase="' + status + '"]').first()
    .waitFor({state: 'attached', timeout: 25000});
  const say = name => page.evaluate(async key => {
    await window.feed(key);
    return Date.now();
  }, name);
  let uploads = 0;
  let rate;
  const decisions = [];
  page.on('response', async response => {
    const url = new URL(response.url());
    const endpoint = url.pathname.split('/').at(-1);
    if (response.status() >= 400) emit({http: endpoint, status: response.status()});
    if (endpoint === 'speech' && !url.searchParams.has('progress')) {
      rate = Number(response.headers()['x-agency-audio-sample-rate']);
    }
    if (endpoint === 'audio') uploads++;
    if (!['audio', 'dispatch', 'preview'].includes(endpoint) || !response.ok()) return;
    const result = await response.json().catch(() => null);
    if (result?.decision) decisions.push(result.decision);
    if (result?.message?.plain_text || result?.decision) {
      emit({endpoint, heard: result.message?.plain_text, decision: result.decision});
    }
  });

  // A progress cue during model load is a different stream from the reply.
  async function reply(name, since, expected) {
    await page.waitForFunction(time => played.signals?.some(item =>
      item.kind === 'final' && item.headers >= time && item.signal), since, {timeout: 90000});
    const first = await page.evaluate(() => played.signals.findLast(s => s.kind === 'final').signal);
    if (!expected) return first;
    await page.waitForFunction(() => played.starts === played.ends &&
      document.querySelector('[data-voice-phase]')?.dataset.voicePhase !== 'speaking', null, {timeout: 20000});
    const matches = await page.locator('main').getByText(expected).all();
    const caption = (await Promise.all(matches.map(item => item.isVisible()))).some(Boolean);
    emit({name, firstRenderMs: first - since, caption});
    if (saveAudio) await saveAudio(name, await finalAudio(page), rate);
  }

  await page.addInitScript(recordedMicrophone, clips);
  await page.goto('/login?callbackUrl=%2Fassistant', {waitUntil: 'domcontentloaded', timeout: 90000});
  await page.getByLabel('Email', {exact: true}).fill(process.env.TRIAL_EMAIL);
  await page.getByLabel('Password', {exact: true}).fill(process.env.TRIAL_PASSWORD);
  await button('Sign in').click();
  await page.waitForURL(url => url.pathname === '/assistant', {timeout: 90000});
  await capture('idle');
  await page.locator('summary[aria-label="Voice options"]').click();
  await button('Type a message').click();
  const chooser = page.waitForEvent('filechooser');
  await button('Attach document or audio').click();
  await (await chooser).setFiles({name: 'note.wav', mimeType: 'audio/wav', buffer: Buffer.from(clips.note, 'base64')});
  await page.getByText('note.wav', {exact: true}).waitFor();
  assert.equal(uploads, 0, 'Selecting a file must wait for Send');
  const sent = await page.evaluate(() => Date.now());
  await button('Send').click();
  await reply('note', sent, /^(19|nineteen)[.!]?$/i);

  await page.setViewportSize({width: 1280, height: 862});
  await page.reload({waitUntil: 'domcontentloaded'});
  await capture('idle');
  await page.locator('main').getByText(/^(19|nineteen)[.!]?$/i).first().waitFor();
  await button('Start live voice').click();
  await capture('standby');
  await page.waitForTimeout(600);
  await say('wake');
  await capture('listening');
  const wakeUpload = uploads !== 1;
  emit({woke: true, wakeUpload});
  await page.waitForTimeout(800);
  for (const key of ['question', 'correction']) {
    await reply(key, await say(key), /^(15|fifteen)[.!]?$/i);
    await capture('listening');
    await page.waitForTimeout(500);
  }
  const started = await say('packing');
  const playing = await reply('packing', started);
  await capture('speaking');
  await page.waitForTimeout(480);
  const before = await page.evaluate(() => played.stops);
  const sentBefore = uploads;
  const idx = decisions.length;
  await say('aside');
  await page.waitForTimeout(2100);
  await capture('speaking');
  const keptPlaying = await page.evaluate(count => played.stops === count, before);
  emit({name: 'aside', keptPlaying, decision: decisions[idx], extraUploads: uploads - sentBefore,
    packingFirstRenderMs: playing - started});
  const stopped = await say('stop');
  await page.waitForFunction(count => played.stops > count, before, {timeout: 8000});
  await capture('listening');
  emit({name: 'stop', decision: decisions.at(-1), stopMs: await page.evaluate(() => played.lastStop) - stopped,
    extraUploads: uploads - sentBefore});
  await button('End live voice').click();
  await page.waitForFunction(() => window.track.readyState === 'ended');
  assert.equal(uploads, 4, 'Expected exactly one recorded and three live requests');
  emit({track: 'ended'});
}

module.exports = {replay};

if (require.main === module) (async () => {
  const {TRIAL_PORT: port, TRIAL_EMAIL, TRIAL_PASSWORD} = process.env;
  assert(/^\d+$/.test(port) && TRIAL_EMAIL && TRIAL_PASSWORD);
  const keys = ['note', 'wake', 'question', 'correction', 'packing', 'aside', 'stop'];
  const clips = Object.fromEntries(keys.map(key => [key, fs.readFileSync(path.join(process.argv[2], key + '.wav'), 'base64')]));
  const browser = await chromium.launch({args: ['--use-fake-device-for-media-stream', '--mute-audio']});
  try {
    const page = await browser.newPage({baseURL: 'http://localhost:' + port, viewport: {width: 390, height: 844}});
    await replay(page, clips, row => {
      console.log(JSON.stringify(row));
      if (row.http || row.caption === false || row.wakeUpload || row.extraUploads ||
          (row.name === 'aside' && (!row.keptPlaying || row.decision !== 'ignore')) ||
          (row.name === 'stop' && row.decision !== 'quiet')) process.exitCode = 1;
    });
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(String(error).replaceAll(process.env.TRIAL_PASSWORD || 'unused', '[redacted]'));
  process.exitCode = 1;
});
