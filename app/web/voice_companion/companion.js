import {PcmPlayback} from './pcm-playback.js';
import {HandsFree} from './hands-free.js';
import {LiveCamera} from './live-camera.js';

const protocol = 'agency.voice.browser.v1';
const storageKey = 'open-agency.voice-companion';
const byId = (id) => document.getElementById(id);
const pair = byId('pair');
const code = byId('code');
const record = byId('record');
const requestPicker = byId('request-picker');
const newRequest = byId('new-request');
const handsFreeButton = byId('hands-free');
const playApprovalButton = byId('play-approval');
const speaker = new Audio();
const secureOrigin = window.isSecureContext;
const maxCaptureBytes = 55 * 32000;
const maxRecentFinished = 12;
let saved;
try {
  saved = JSON.parse(sessionStorage.getItem(storageKey) ?? 'null');
} catch {
  saved = null;
}
let device = saved ? {token: saved.token, wake_name: saved.wake_name, conversation_id: saved.conversation_id} : null;
const restored = Array.isArray(saved?.turns) ? saved.turns : saved?.turn ? [saved.turn] : [];
const turns = new Map(restored.map((item) => [item.origin, item]));
const turnStreams = new Map();
let turn = turns.get(saved?.selectedOrigin) ?? Array.from(turns.values()).at(-1) ?? null;
let capture = null;
let camera = null;
let handsFree = null;
let pendingClip = null;
let stoppingTurn = null;
let audioUrl = null;
let spelling = false;
let replyLoad = null;
let replyContext = null;
let outputEnabled = false;
let outputRevision = 0;
let pcmPlayback = null;
let acknowledgmentTimer = null;
let acknowledgment = null;
let loadingAudio = false;
let busy = false;
let notice = secureOrigin ? '' : 'Open the companion on your server’s HTTPS address to pair and record.';
let speechNotice = '';

class RequestError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function remember() {
  let archived = 0;
  for (const item of Array.from(turns.values()).reverse()) {
    if (item !== turn && item.done && ++archived > maxRecentFinished) turns.delete(item.origin);
  }
  if (device) sessionStorage.setItem(storageKey, JSON.stringify({
    ...device, turns: Array.from(turns.values()), selectedOrigin: turn?.origin,
  }));
  else sessionStorage.removeItem(storageKey);
}

function renderRequestPicker() {
  const items = Array.from(turns.values()).reverse();
  byId('requests').hidden = items.length < 2;
  requestPicker.disabled = Boolean(capture || stoppingTurn || (!pendingClip?.overlap && (pendingClip || busy)));
  if (items.length !== requestPicker.options.length ||
      items.some((item, index) => requestPicker.options[index].value !== item.origin)) {
    requestPicker.replaceChildren(...items.map((item) => new Option('', item.origin)));
  }
  for (const [index, item] of items.entries()) {
    const status = item.stopped ? 'Stopped' : item.done ? 'Finished' : activeReview(item) ? 'Needs approval' : 'Working';
    const transcript = item.transcript.trim();
    const label = `${status} · ${transcript.length > 48 ? transcript.slice(0, 48) + '…' : transcript}`;
    const option = requestPicker.options[index];
    if (option.text !== label) option.text = label;
  }
  if (turn && requestPicker.value !== turn.origin) requestPicker.value = turn.origin;
}

function render() {
  pair.hidden = Boolean(device);
  code.disabled = !secureOrigin;
  if (!secureOrigin) pair.querySelector('button').disabled = true;
  byId('voice').hidden = !device;
  byId('forget').hidden = !device;
  byId('camera').textContent = camera ? 'End live camera' : 'Start live camera';
  byId('camera').disabled = !camera && Boolean(!byId('camera-agent').value || busy || capture || handsFree || pendingClip || stoppingTurn);
  byId('camera-agent').disabled = Boolean(camera);
  byId('live').hidden = !camera;
  byId('handoff').disabled = !camera?.ready || busy || Boolean(pendingClip || stoppingTurn);
  record.disabled = busy || Boolean(camera || handsFree || pendingClip || stoppingTurn);
  record.textContent = capture?.node ? 'Finish recording' : turn && !turn.done ? 'Speak Stop' : 'Record';
  newRequest.hidden = !turn || turn.done || Boolean(handsFree || capture);
  newRequest.disabled = busy || Boolean(camera || pendingClip || stoppingTurn);
  renderRequestPicker();
  handsFreeButton.textContent = handsFree ? 'Mute microphone' : 'Enable hands-free';
  handsFreeButton.disabled = !handsFree && Boolean(camera || capture || pendingClip || busy);
  handsFreeButton.setAttribute('aria-pressed', String(Boolean(handsFree)));
  byId('discard').hidden = !capture && !pendingClip;
  byId('discard').disabled = busy && !capture && !pendingClip?.reconnect;
  byId('retry').hidden = !pendingClip || busy;
  byId('stop').hidden = !turn || turn.done;
  byId('stop').disabled = Boolean(capture || pendingClip || busy || stoppingTurn);
  playApprovalButton.hidden = turn?.done || !activeReview(turn);
  playApprovalButton.disabled = loadingAudio || Boolean(capture || recordingBlocksOutput() || stoppingTurn);
  playApprovalButton.textContent = (!acknowledgment && pcmPlayback?.playing && !pcmPlayback.paused) || !speaker.paused ?
    'Pause approval request' : 'Play approval request';
  const recording = capture?.node || capture?.handsFree;
  const playing = (pcmPlayback?.playing && !pcmPlayback.paused) || !speaker.paused;
  const micState = handsFree?.state;
  byId('indicator').dataset.state = recording ? 'recording' : handsFree ? 'listening' :
    busy || (turn && !turn.done) ? 'busy' : 'ready';
  const listening = camera ? 'Live camera session' : micState === 'starting' ? 'Opening hands-free microphone' :
    micState === 'request' ? 'Listening for your request' : micState === 'followup' ? 'Listening for a follow-up' :
    handsFree ? `Listening for “Hey ${device.wake_name || 'JARVIS'}”` : 'Ready to record';
  const activeStatus = turn && !turn.done && turn.status;
  const recordingStatus = playing ? 'Speaking and recording' : 'Recording';
  const submittingStatus = pendingClip?.reconnect ? 'Waiting for connection to retry recording' :
    pendingClip?.overlap ? 'Checking for an interruption' : 'Submitting recording';
  byId('status').textContent = recording ? recordingStatus : capture ? 'Opening microphone' : busy ? submittingStatus :
    pendingClip ? 'Recording ready to retry' : activeStatus && micState !== 'request' ?
      (handsFree ? `${activeStatus} · ${listening}` : activeStatus) : listening;
  byId('preview').hidden = !capture?.preview;
  byId('preview-text').textContent = capture?.preview ?? '';
  byId('history').hidden = !turn;
  byId('transcript').textContent = turn?.transcript ?? '';
  byId('answer').hidden = !turn?.reply;
  byId('reply').textContent = turn?.reply ?? '';
  byId('play').hidden = !turn?.replyId;
  byId('play').disabled = loadingAudio;
  if (camera) camera.muted = playing || loadingAudio;
  byId('spell').hidden = !turn?.replyId || !turn.spellable;
  byId('spell').textContent = turn?.spellTarget ? `Spell ${turn.spellTarget}` : 'Spell reply';
  byId('spell').disabled = Boolean(loadingAudio || playing || capture || pendingClip);
  byId('play').textContent = playing && !acknowledgment ? 'Pause reply' : 'Play reply';
  byId('error').hidden = !(notice || speechNotice);
  byId('error').textContent = notice || speechNotice;
}

function endpoint(suffix) {
  return `/conversations/${encodeURIComponent(device.conversation_id)}${suffix}`;
}

async function request(path, options = {}, authorization = true) {
  const headers = new Headers(options.headers);
  if (authorization) headers.set('Authorization', `Bearer ${device.token}`);
  const response = await fetch(path, {...options, headers, credentials: 'omit', cache: 'no-store'});
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new RequestError(typeof problem.detail === 'string' ? problem.detail : 'Agency could not complete this request.',
      response.status);
  }
  return response;
}

function sayError(error, duringPlayback = false) {
  if (device && [401, 403].includes(error.status)) {
    forget('This pairing has ended. Enter a new code to reconnect.');
    return;
  }
  const message = error.message || 'The connection was interrupted.';
  if (duringPlayback) speechNotice = message;
  else notice = message;
  render();
  if (duringPlayback) byId('error').scrollIntoView({block: 'nearest'});
}

function playbackError(error, action) {
  if (error.name === 'AbortError') return;
  sayError(error.name === 'NotAllowedError' ? new Error(`Audio was blocked. Select ${action} to listen.`) : error, true);
}

pair.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!secureOrigin) return;
  const button = pair.querySelector('button');
  button.disabled = true;
  notice = '';
  render();
  try {
    const result = await request('/conversations/voice/pair', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({code: code.value.trim()}),
    }, false);
    device = await result.json();
    code.value = '';
    remember();
    render();
    record.focus();
  } catch (error) {
    sayError(error);
  } finally {
    button.disabled = false;
  }
});

function socketFrame(socket, waitMs) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => done(reject, new Error('The voice connection took too long.')), waitMs);
    function done(settle, value) {
      clearTimeout(timer);
      socket.removeEventListener('message', received);
      socket.removeEventListener('close', closed);
      settle(value);
    }
    function received(event) {
      try {
        const frame = JSON.parse(event.data);
        if (frame.type !== 'transcript_preview') done(resolve, frame);
      }
      catch { done(reject, new Error('Agency returned an unreadable voice response.')); }
    }
    function closed(event) {
      done(reject, new RequestError('The voice connection closed.', event.code === 1008 ? 401 : 0));
    }
    socket.addEventListener('message', received);
    socket.addEventListener('close', closed);
  });
}

async function connectClip(clip) {
  clip.socket?.close();
  const url = new URL(endpoint('/voice/input'), location.href);
  url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const token = device.token;
  const socket = new WebSocket(url, protocol);
  clip.socket = socket;
  clip.sent = 0;
  clip.ready = false;
  const opened = socketFrame(socket, 8000);
  socket.addEventListener('open', () => socket.send(JSON.stringify({type: 'authenticate', token})), {once: true});
  try {
    const ready = await opened;
    if (ready.type !== 'ready' || ready.sample_rate_hz !== 16000 || ready.encoding !== 'pcm_s16le') {
      throw new Error('This server does not support the companion audio format.');
    }
    if (clip.photo) {
      if (!(ready.max_photo_bytes >= clip.photo.byteLength)) {
        throw new RequestError('This server cannot accept the photo. Record a new task.', 413);
      }
      if (pendingClip !== clip || document.hidden || !device) throw new RequestError('Photo upload cancelled.', 409);
      socket.send(JSON.stringify({type: 'photo', size: clip.photo.byteLength}));
      socket.send(clip.photo);
    }
    clip.ready = true;
    clip.supportsWakeHint = ready.supports_wake_hint === true;
    if (ready.transcript_preview && !clip.overlap && capture === clip) {
      socket.addEventListener('message', ({data}) => {
        if (capture !== clip || typeof data !== 'string') return;
        let frame;
        try { frame = JSON.parse(data); } catch { return; }
        if (frame.type === 'transcript_preview') {
          clip.preview = frame.text;
          render();
        }
      });
      socket.send(JSON.stringify({type: 'preview'}));
    }
    sendChunks(clip);
  } catch (error) {
    socket.close();
    throw error;
  }
}

function sendChunks(clip) {
  if (!clip.ready || clip.socket.readyState !== WebSocket.OPEN) return;
  while (clip.sent < clip.chunks.length) clip.socket.send(clip.chunks[clip.sent++]);
}

function releaseMicrophone(clip) {
  clip.mic?.getTracks().forEach((track) => track.stop());
  clip.context?.close().catch(() => {});
}

function discard() {
  if (capture?.handsFree) handsFree?.rearm();
  if (capture) {
    releaseMicrophone(capture);
    capture.socket?.close();
  }
  pendingClip?.reconnect?.abort();
  pendingClip?.socket?.close();
  capture = null;
  pendingClip = null;
  notice = '';
  render();
}

function connectDuringCapture(clip) {
  // A temporary network drop can be recovered from the buffered recording at commit.
  clip.opened = connectClip(clip).catch((error) => {
    clip.connectionError = error;
    if (error.status === 401 && capture === clip) sayError(error);
  });
}

async function startRecording(independent = false) {
  if (!secureOrigin || !navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) {
    throw new Error('Open the companion on your server’s HTTPS address to use the microphone.');
  }
  const target = !independent && turn && (!turn.done || loadingAudio || pcmPlayback?.playing || !speaker.paused)
    ? turn : null;
  stopOutput();
  void unlockReplyAudio();
  notice = '';
  const clip = {id: crypto.randomUUID(), chunks: [], bytes: 0, stopTarget: target?.origin,
                allowFollowup: target?.done === true};
  capture = clip;
  busy = true;
  render();
  try {
    clip.context = new AudioContext();
    const resume = clip.context.resume();
    void resume.catch(() => {});
    connectDuringCapture(clip);
    clip.mic = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true}});
    if (capture !== clip) { releaseMicrophone(clip); return; }
    await resume;
    await clip.context.audioWorklet.addModule('/voice-companion/capture.js');
    if (capture !== clip) return;
    clip.node = new AudioWorkletNode(clip.context, 'companion-capture', {channelCount: 1});
    clip.node.port.onmessage = ({data}) => {
      if (data === 'flushed') { clip.flushed?.(); return; }
      if (capture !== clip || !(data instanceof ArrayBuffer)) return;
      clip.chunks.push(data);
      clip.bytes += data.byteLength;
      sendChunks(clip);
      if (clip.bytes >= maxCaptureBytes) void finishRecording();
    };
    clip.context.createMediaStreamSource(clip.mic).connect(clip.node).connect(clip.context.destination);
  } catch (error) {
    if (capture !== clip) return;
    discard();
    const denied = error.name === 'NotAllowedError' || error.name === 'NotFoundError';
    sayError(denied ? new Error('Allow a microphone for this site, then select Record again.') : error);
  } finally {
    busy = false;
    render();
  }
}

async function finishRecording() {
  const clip = capture;
  if (!clip?.node || busy) return;
  busy = true;
  render();
  await new Promise((resolve) => {
    const timer = setTimeout(resolve, 500);
    clip.flushed = () => { clearTimeout(timer); resolve(); };
    clip.node.port.postMessage('flush');
  });
  if (capture !== clip) { busy = false; render(); return; }
  releaseMicrophone(clip);
  capture = null;
  pendingClip = clip.bytes ? clip : null;
  busy = false;
  if (pendingClip) await commit();
  else {
    clip.socket?.close();
    sayError(new Error('No microphone audio was captured. Try recording again.'));
  }
}

function canStartHandsFreeClip() {
  return device && handsFree && !capture && !pendingClip && !busy && !stoppingTurn;
}

function overlapTarget() {
  if (!turn || (turn.done && !pcmPlayback?.playing && speaker.paused && !loadingAudio)) return null;
  return turn.replyId || activeReview(turn)?.messageId || turn.origin;
}

function recordingBlocksOutput() {
  // While screening an interruption, keep playing the selected answer.
  const clip = capture ?? pendingClip;
  return Boolean(clip && !clip.overlap);
}

function beginHandsFreeClip(wake) {
  if (!canStartHandsFreeClip()) return false;
  // The last syllable can finish while the detector is confirming speech.
  const atWake = wake?.turn === turn && wake?.revision === outputRevision ? wake.overlap : null;
  const clip = {handsFree: true, id: crypto.randomUUID(), chunks: [], bytes: 0, stopTarget: turn?.origin,
                allowFollowup: true, overlap: overlapTarget() ?? atWake, outputRevision, woke: Boolean(wake)};
  capture = clip;
  connectDuringCapture(clip);
  return true;
}

function muteHandsFree() {
  const listener = handsFree;
  if (!listener) return;
  handsFree = null;
  listener.stop();
  if (pendingClip?.handsFree) pendingClip.reconnect?.abort();
  if (capture?.handsFree) discard();
  render();
}

function prepareVoice(standby) {
  const query = new URLSearchParams({conversation_id: device.conversation_id});
  if (!standby) query.set('standby', 'false');
  void request(`/conversations/voice/prepare?${query}`, {method: 'POST'}).catch(() => {
    // Capture can still prepare the model. Never delay the microphone.
  });
}

async function toggleHandsFree() {
  if (handsFree) { muteHandsFree(); return; }
  if (!device || capture || pendingClip || busy) return;
  void unlockReplyAudio();
  let wake;
  const listener = new HandsFree({
    changed() {
      if (listener.state !== 'request') wake = null;
      render();
    },
    wake() {
      // A wake hit only opens the microphone window. commit() switches
      // playback after the server accepts a real utterance.
      if (!canStartHandsFreeClip()) return false;
      wake = {turn, revision: outputRevision, overlap: overlapTarget()};
      // A runner can expire during a long silence. Use the normal capture
      // check while the user starts speaking, without sending microphone data.
      if (!wake.overlap && listener.state === 'armed') prepareVoice(false);
      return true;
    },
    begin: () => beginHandsFreeClip(wake),
    audio(bytes) {
      const clip = capture;
      if (!clip?.handsFree) return;
      clip.chunks.push(bytes);
      clip.bytes += bytes.byteLength;
      sendChunks(clip);
      if (clip.bytes >= maxCaptureBytes) listener.end();
    },
    end() {
      if (!capture?.handsFree) return;
      pendingClip = capture;
      capture = null;
      void commit();
    },
    error(message) {
      if (handsFree !== listener) return;
      muteHandsFree();
      sayError(new Error(message));
    },
  });
  notice = '';
  handsFree = listener;
  render();
  try {
    await listener.start(device.wake_name);
    if (handsFree === listener && device) prepareVoice(true);
  } catch (error) {
    if (handsFree !== listener) return;
    muteHandsFree();
    sayError(error);
  }
}

async function commit() {
  if (!pendingClip || !device || busy) return;
  const clip = pendingClip;
  busy = true;
  notice = '';
  render();
  try {
    await clip.opened;
    if (clip.connectionError?.status === 401) throw clip.connectionError;
    for (let attempt = 0; attempt < 2; attempt++) {
      if (!device || pendingClip !== clip) return;
      // Keep the existing second attempt for the returning connection. The
      // original recording ID, buffered samples and Stop target stay together.
      if (attempt && navigator.onLine === false) {
        if (document.hidden || (clip.handsFree && !handsFree)) return;
        const controller = new AbortController();
        clip.reconnect = controller;
        render();
        await waitForConnection(controller.signal);
        clip.reconnect = null;
        if (controller.signal.aborted || pendingClip !== clip) return;
        render();
      }
      try {
        if (!clip.ready || clip.socket.readyState !== WebSocket.OPEN) await connectClip(clip);
        if (!device || pendingClip !== clip) return;
        sendChunks(clip);
        const response = socketFrame(clip.socket, 60000);
        clip.socket.send(JSON.stringify({
          type: 'commit', recording_id: clip.id,
          ...(clip.overlap ? {overlap_message_id: clip.overlap} : {}),
          ...(clip.overlap && clip.woke && clip.supportsWakeHint ? {wake_detected: true} : {}),
          ...(clip.stopTarget ? {stop_target: clip.stopTarget, allow_followup: clip.allowFollowup} : {}),
        }));
        const frame = await response;
        if (frame.type !== 'accepted') {
          throw new RequestError(frame.detail || 'Agency could not transcribe that recording.', frame.status || 422);
        }
        if (!device || pendingClip !== clip) return;
        const superseded = clip.overlap && (clip.outputRevision !== outputRevision || clip.stopTarget !== turn?.origin);
        if (frame.result.overlap_decision) {
          if (frame.result.overlap_decision === 'quiet' && !superseded) stopOutput();
          pendingClip = null;
          return;
        }
        const {message, assistant_message: reply, stopped_turn_id: stoppedId} = frame.result;
        const stopped = stoppedId && turns.get(stoppedId.slice('turn:'.length));
        if (stopped && !stopped.done) {
          markStopped(stopped);
          turnStreams.get(stopped.origin)?.abort();
        }
        const accepted = turns.get(message.id) ?? {
          origin: message.id, cursor: message.id, transcript: message.plain_text, status: 'Agency is working',
        };
        if (clip.spokenHandoff) accepted.spokenHandoff = true;
        turns.set(accepted.origin, accepted);
        if (stoppedId && reply) {
          accepted.done = true;
          accepted.reply = replyCaption(reply);
          accepted.replyId = reply.id;
          setSpelling(accepted, reply);
        }
        pendingClip = null;
        // Keep the accepted correction in the request list. A newer manual
        // selection or replay owns the speaker until the user changes it.
        if (superseded) {
          remember();
          void watchTurn(accepted);
          return;
        }
        resetPlayer();
        turn = accepted;
        remember();
        if (turn.done) {
          void playReply(true);
        } else {
          void watchTurn(turn);
          if (!camera) scheduleAcknowledgment(turn);
        }
        return;
      } catch (error) {
        clip.socket?.close();
        if (error.status || attempt === 1) throw error;
      }
    }
  } catch (error) {
    // A rejected clip needs a new recording. Network failures can reuse the same id and bytes.
    if ([409, 413, 422].includes(error.status)) pendingClip = null;
    sayError(error);
  } finally {
    clip.socket?.close();
    busy = false;
    render();
  }
}

async function* readEvents(body) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let unread = '';
  try {
    for (;;) {
      const {done, value} = await reader.read();
      if (done) return;
      unread += value;
      let split;
      while ((split = unread.indexOf('\n\n')) !== -1) {
        const data = unread.slice(0, split).split('\n').filter((line) => line.startsWith('data: '));
        unread = unread.slice(split + 2);
        if (data.length) yield JSON.parse(data.map((line) => line.slice(6)).join('\n'));
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}

async function watchTurn(current) {
  if (!device || current.done || turnStreams.has(current.origin)) return;
  const controller = new AbortController();
  turnStreams.set(current.origin, controller);
  try {
    while (!controller.signal.aborted && !current.done) {
      try {
        const query = new URLSearchParams({after: current.cursor, voice_origin: current.origin});
        const response = await request(endpoint(`/stream?${query}`), {signal: controller.signal});
        if (controller.signal.aborted) return;
        current.status = waitingStatus(current);
        render();
        for await (const event of readEvents(response.body)) {
          if (controller.signal.aborted) return;
          const previousReview = activeReview(current)?.id;
          if (event.event_type === 'voice.workflow_reviews' && event.origin_message_id === current.origin) {
            current.workflowReviewIds = event.approval_ids;
            current.status = waitingStatus(current);
          } else if (event.event_type === 'message.created' && event.message?.id) {
            applyTurnMessage(current, event.message);
          } else {
            continue;
          }
          remember();
          render();
          if (turn === current && (current.done || previousReview !== activeReview(current)?.id)) {
            void announceUpdate(current);
          }
          if (current.done) return;
        }
      } catch (error) {
        if (controller.signal.aborted) return;
        if ([401, 403].includes(error.status)) { sayError(error); return; }
      }
      if (controller.signal.aborted) return;
      current.status = 'Reconnecting to the request';
      render();
      await waitForConnection(controller.signal);
    }
  } finally {
    if (turnStreams.get(current.origin) === controller) turnStreams.delete(current.origin);
  }
}

function markStopped(current) {
  current.stopped = true;
  current.done = true;
  current.reply = 'Stop requested.';
  current.replyId = null;
}

function replyCaption(message) {
  return message.metadata?.output_truncated === true ? 'Reply incomplete. ' + message.plain_text : message.plain_text;
}

function applyTurnMessage(current, message) {
  current.cursor = message.id;
  const reviewId = message.approval_request_id;
  const approvalEvent = message.metadata?.approval_event;
  const reviewDecision = message.message_type === 'approval_result' ||
    (message.message_type === 'system_note' && ['revision_requested', 'split'].includes(approvalEvent));
  const reviewIndex = reviewDecision ? current.reviews?.findIndex(({id}) => id === reviewId) ?? -1 : -1;
  if (reviewIndex >= 0) {
    current.reviews.splice(reviewIndex, 1);
    current.status = waitingStatus(current);
    if (!current.reviews.length && !current.workflowRunning &&
        (message.content?.status === 'rejected' || approvalEvent === 'revision_requested')) {
      current.reply = message.plain_text;
      current.replyId = message.id;
      current.spellable = false;
      current.spellTarget = null;
      current.done = true;
    }
  }
  if (message.metadata?.turn_id !== `turn:${current.origin}`) return;
  if (message.message_type === 'system_note' && message.metadata.assistant_turn_control === 'stop_requested') {
    markStopped(current);
  }
  const reviewMessage = ['approval_request', 'workflow_proposal', 'workflow_update_proposal'].includes(message.message_type);
  if (reviewMessage && reviewId && !current.reviews?.some(({id}) => id === reviewId)) {
    current.reviews ??= [];
    current.reviews.push({id: reviewId, messageId: message.id});
    current.status = waitingStatus(current);
  }
  if (message.message_type === 'execution_started') {
    current.workflowRunning = true;
    current.status = waitingStatus(current);
  }
  if (message.message_type === 'execution_completed' ||
      (message.message_type === 'assistant_text' && !message.metadata.turn_handoff)) {
    current.reply = replyCaption(message);
    current.replyId = message.id;
    setSpelling(current, message);
    current.done = true;
  }
}

function waitForConnection(signal) {
  const offline = !navigator.onLine;
  return new Promise((resolve) => {
    function resume() {
      clearTimeout(timer);
      window.removeEventListener('online', resume);
      signal.removeEventListener('abort', resume);
      resolve();
    }
    // OS network state may lag behind access to the private Agency host. Keep a fallback probe.
    const timer = setTimeout(resume, offline ? 12000 : 1200);
    if (offline) window.addEventListener('online', resume, {once: true});
    signal.addEventListener('abort', resume, {once: true});
    if (signal.aborted || (offline && navigator.onLine)) resume();
  });
}

function activeReview(current) {
  const review = current?.reviews?.[0];
  if (review) return review;
  const id = current?.workflowReviewIds?.[0];
  return id ? {id, messageId: current.origin, workflow: true} : null;
}

async function announceUpdate(current) {
  const review = current.done ? null : activeReview(current);
  // Keep reading turn events while an audible receipt finishes. Never queue a
  // Stop behind it or wait for a receipt that hasn't started playing yet.
  if ((review || current.replyId) && acknowledgment && pcmPlayback?.playing) {
    const revision = outputRevision;
    let timer;
    await Promise.race([acknowledgment, new Promise(resolve => { timer = setTimeout(resolve, 1600); })]);
    clearTimeout(timer);
    if (revision !== outputRevision || turn !== current ||
        (review && (current.done || activeReview(current)?.id !== review.id))) return;
  }
  // Carry a pending quiet command across the automatic receipt → answer
  // transition only. A manual replay or a different turn supersedes it.
  const clip = capture ?? pendingClip;
  const sameOutput = clip?.overlap && clip.stopTarget === current.origin && clip.outputRevision === outputRevision;
  resetPlayer();
  if (sameOutput) clip.outputRevision = outputRevision;
  render();
  if (stoppingTurn === current) return;
  if (review) void playReview(true);
  else if (current.done) void playReply(true);
}

function setSpelling(current, message) {
  const text = message.plain_text?.trim() ?? '';
  const target = message.spell_target;
  current.spellTarget = target && text.includes(target) ? target : null;
  current.spellable = message.message_type === 'assistant_text' && (Boolean(current.spellTarget) ||
    (text.length <= 24 && /^[a-z]+(?: [a-z]+)*[.!?]?$/i.test(text) && text.replace(/[.!?]$/, '').length >= 2));
}

function waitingStatus(current) {
  if (current.reviews?.length) return 'Waiting for approval in Assistant';
  if (current.workflowReviewIds?.length) return 'Waiting for approval in Workflow Runs';
  return current.workflowRunning ? 'Workflow is running' : 'Agency is working';
}

function resetPlayer() {
  stopOutput();
  spelling = false;
  speaker.removeAttribute('src');
  if (audioUrl) URL.revokeObjectURL(audioUrl);
  audioUrl = null;
}

function stopOutput() {
  outputRevision++;
  speechNotice = '';
  clearTimeout(acknowledgmentTimer);
  acknowledgmentTimer = null;
  acknowledgment = null;
  if (handsFree?.state === 'followup') handsFree.rearm();
  const playback = pcmPlayback;
  pcmPlayback = null;
  if (playback) {
    playback.stop();
    loadingAudio = false;
  }
  if (replyLoad) {
    replyLoad.abort();
    replyLoad = null;
    loadingAudio = false;
  }
  speaker.pause();
}

function scheduleAcknowledgment(current, progress = 'received') {
  // Fast replies can speak for themselves. Replay and reconnect never schedule this message again.
  acknowledgmentTimer = setTimeout(() => {
    acknowledgmentTimer = null;
    if (turn !== current || current.done || current.status !== 'Agency is working' || recordingBlocksOutput() ||
        document.hidden) return;
    if (progress === 'waiting' && (handsFree?.state === 'request' || capture || pendingClip || !navigator.onLine)) return;
    const receipt = playStream(current, {messageId: current.origin, progress}).catch((error) => {
      if (turn === current && [401, 403].includes(error.status)) sayError(error);
    });
    acknowledgment = receipt;
    receipt.then(played => {
      if (acknowledgment !== receipt) return;
      acknowledgment = null;
      // Offer one update after a long silence. Stop, replay and review changes
      // cancel this timer through the same path as the original receipt.
      if (played && progress === 'received' && !current.done && !activeReview(current)) {
        scheduleAcknowledgment(current, 'waiting');
      }
    });
  }, progress === 'received' ? 650 : 12000);
}

async function unlockReplyAudio() {
  outputEnabled = true;
  try {
    if ((!replyContext || replyContext.state === 'closed') && window.AudioContext) replyContext = new AudioContext();
    if (replyContext && replyContext.state !== 'running') {
      await Promise.race([replyContext.resume(), new Promise((resolve) => setTimeout(resolve, 400))]);
    }
  } catch {
    // A browser can still play the rendered file if its Web Audio context cannot start.
  }
}

async function loadReply(current, source) {
  if (loadingAudio || audioUrl) return;
  const controller = new AbortController();
  replyLoad = controller;
  loadingAudio = true;
  render();
  try {
    const audio = typeof source === 'string' ? await request(source, {signal: controller.signal}) : source;
    const blob = await audio.blob();
    if (replyLoad !== controller || turn !== current) return;
    audioUrl = URL.createObjectURL(blob);
    speaker.src = audioUrl;
  } finally {
    if (replyLoad === controller) {
      replyLoad = null;
      loadingAudio = false;
      render();
    }
  }
}

async function playStream(current, {messageId = current.replyId, progress = null, review = false, workflowApproval = null, spell = false} = {}) {
  // Resume a previously unlocked output after a device interruption. A Stop
  // or change of request while resume is pending must cancel both playback paths.
  if (outputEnabled && replyContext?.state !== 'running') {
    const revision = ++outputRevision;
    await unlockReplyAudio();
    if (revision !== outputRevision || turn !== current || recordingBlocksOutput() || document.hidden) return true;
  }
  const path = endpoint(`/messages/${encodeURIComponent(messageId)}/speech`);
  const query = new URLSearchParams();
  if (spell) query.set('spell', 'true');
  if (progress) query.set('progress', progress);
  if (review) query.set('pending_approval', 'true');
  if (workflowApproval) query.set('workflow_approval_id', workflowApproval);
  if (replyContext?.state !== 'running') {
    if (progress) return;
    await loadReply(current, query.size ? `${path}?${query}` : path);
    return;
  }
  const playback = new PcmPlayback(replyContext, () => {
    if (pcmPlayback !== playback) return;
    loadingAudio = !playback.playing;
    render();
  });
  pcmPlayback = playback;
  loadingAudio = true;
  render();
  try {
    query.set('format', 'pcm');
    query.set('verify_completion', 'true');
    const {signal} = playback.controller;
    const speech = () => request(`${path}?${query}`, {signal});
    const response = await speech();
    if (turn !== current || pcmPlayback !== playback) return true;
    if (response.headers.get('content-type')?.startsWith('audio/pcm')) {
      try {
        await playback.play(response);
      } catch {
        if (signal.aborted || turn !== current || pcmPlayback !== playback) return true;
        playback.clearOutput();
        loadingAudio = true;
        render();
        query.set('format', 'file');
        query.delete('verify_completion');
        await playback.playFile(await speech());
      }
    } else if (progress || review || workflowApproval) await playback.playFile(response);
    else return response;
    if (!(progress || review || workflowApproval) && pcmPlayback === playback && turn === current) handsFree?.followup();
    return true;
  } finally {
    // File responses handed to the HTML player keep their fetch alive until loadReply consumes them.
    if (pcmPlayback === playback && playback.playing) playback.stop();
    if (pcmPlayback === playback) {
      pcmPlayback = null;
      loadingAudio = false;
      render();
    }
  }
}

async function playReview(automatic = false) {
  if (automatic && (camera || !outputEnabled)) return;
  const current = turn;
  const review = activeReview(current);
  if (!review || current.done || stoppingTurn === current || loadingAudio || recordingBlocksOutput() || document.hidden) return;
  if (!automatic) outputRevision++;
  if (!automatic && acknowledgment) resetPlayer();
  try {
    if (!speaker.paused) { speaker.pause(); return; }
    if (pcmPlayback?.playing) { await pcmPlayback.toggle(); return; }
    if (!automatic) outputEnabled = true;
    speechNotice = '';
    // Check pending status again on every replay, even after file playback.
    if (audioUrl) resetPlayer();
    const result = await playStream(current, {messageId: review.messageId, review: !review.workflow,
                                             workflowApproval: review.workflow ? review.id : null});
    if (result !== true && turn === current && activeReview(current)?.id === review.id &&
        !recordingBlocksOutput() && audioUrl) await speaker.play();
  } catch (error) {
    // A decision can be saved before its stream event reaches the browser.
    if (turn === current && activeReview(current)?.id === review.id && error.status !== 409) playbackError(error, 'Play approval request');
  }
}

async function playReply(automatic = false, spell = false, announced = false) {
  if (automatic && (!outputEnabled || document.hidden)) return;
  if (camera && automatic && !announced) {
    const target = turn;
    if (target?.spokenHandoff) camera.announce(() => {
      if (turn === target && !document.hidden) void playReply(true, false, true);
    });
    return;
  }
  if (!turn?.replyId || loadingAudio || recordingBlocksOutput()) return;
  if (spell && (!turn.spellable || capture || pendingClip)) return;
  if (!automatic) outputRevision++;
  if (!automatic && acknowledgment) resetPlayer();
  if (!speaker.paused) { speaker.pause(); return; }
  const current = turn;
  try {
    if (pcmPlayback?.playing && !pcmPlayback.paused) { await pcmPlayback.toggle(); return; }
    // A completed file can outlive the server's echo reference. Refresh it on
    // hands-free replay, but keep the current position on pause and resume.
    // Waiting until replay also preserves wake cues heard on the last syllable.
    if (spelling !== spell || (handsFree && audioUrl && speaker.ended)) resetPlayer();
    spelling = spell;
    if (pcmPlayback?.playing) { await pcmPlayback.toggle(); return; }
    if (!automatic) outputEnabled = true;
    if (turn !== current || recordingBlocksOutput() || spelling !== spell) return;
    speechNotice = '';
    render();
    if (!audioUrl) {
      const result = await playStream(current, {spell});
      if (result === true || turn !== current || recordingBlocksOutput()) return;
      if (result) await loadReply(current, result);
    }
    if (turn === current && !recordingBlocksOutput() && audioUrl) await speaker.play();
  } catch (error) {
    if (turn === current) playbackError(error, 'Play reply');
  }
}

async function stopTurn() {
  const current = turn;
  if (!current || current.done || stoppingTurn) return;
  stoppingTurn = current;
  resetPlayer();
  render();
  try {
    await request(endpoint(`/turns/${encodeURIComponent(current.origin)}/stop`), {method: 'POST'});
    if (turns.get(current.origin) !== current) return;
    if (!current.done) markStopped(current);
    turnStreams.get(current.origin)?.abort();
    remember();
  } catch (error) {
    if (turns.get(current.origin) === current) sayError(error);
  } finally {
    if (stoppingTurn === current) stoppingTurn = null;
    render();
  }
}

function forget(message = '') {
  camera?.stop();
  for (const controller of turnStreams.values()) controller.abort();
  turnStreams.clear();
  muteHandsFree();
  discard();
  resetPlayer();
  void replyContext?.close().catch(() => {});
  replyContext = null;
  outputEnabled = false;
  turns.clear();
  turn = null;
  stoppingTurn = null;
  device = null;
  notice = message;
  remember();
  render();
  code.focus();
}

byId('camera').addEventListener('click', () => {
  if (camera) return camera.stop();
  stopOutput();
  void unlockReplyAudio();
  notice = '';
  const current = new LiveCamera(message => {
    camera = null;
    notice = message;
    render();
  }, (chunks, spokenHandoff = false, overlap = null, photo = undefined) => {
    if (!device || busy || pendingClip) return;
    pendingClip = {id: crypto.randomUUID(), chunks, photo, spokenHandoff, woke: spokenHandoff, ...overlap,
      bytes: chunks.reduce((n, chunk) => n + chunk.byteLength, 0)};
    void commit();
  });
  current.enableWake = device.wake_name?.trim().toLowerCase() === 'jarvis';
  current.overlapContext = () => ({overlap: overlapTarget(), outputRevision, stopTarget: turn?.origin, allowFollowup: true});
  camera = current;
  render();
  const url = new URL(endpoint('/voice/input'), location.href);
  url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  url.searchParams.set('live_agent', byId('camera-agent').value);
  void current.start(url, device.token, protocol).catch(error => current.stop(error.message));
});
record.addEventListener('click', () => {
  if (capture?.node) void finishRecording();
  else void startRecording().catch(sayError);
});
newRequest.addEventListener('click', () => void startRecording(true).catch(sayError));
requestPicker.addEventListener('change', () => {
  const selected = turns.get(requestPicker.value);
  if (!selected || selected === turn) return;
  // A wake and any buffered speech belong to the request selected at onset.
  if (handsFree?.state === 'request') handsFree.rearm();
  resetPlayer();
  turn = selected;
  notice = '';
  remember();
  render();
});
handsFreeButton.addEventListener('click', () => void toggleHandsFree());
playApprovalButton.addEventListener('click', () => void playReview());
byId('discard').addEventListener('click', discard);
byId('retry').addEventListener('click', () => void commit());
byId('forget').addEventListener('click', () => forget());
byId('stop').addEventListener('click', () => void stopTurn());
byId('play').addEventListener('click', () => void playReply());
byId('spell').addEventListener('click', () => void playReply(false, true));
for (const event of ['playing', 'pause', 'ended']) speaker.addEventListener(event, render);
speaker.addEventListener('ended', () => {
  if (turn?.done && turn.replyId) handsFree?.followup();
});
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) return;
  camera?.stop();
  pendingClip?.reconnect?.abort();
  if (acknowledgment || (turn && !turn.done)) stopOutput();
  muteHandsFree();
  if (capture) discard();
});
window.addEventListener('pagehide', () => {
  camera?.stop();
  stopOutput();
  muteHandsFree();
  if (capture || pendingClip) discard();
});
render();
for (const current of turns.values()) void watchTurn(current);
