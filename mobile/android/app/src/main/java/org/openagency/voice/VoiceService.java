package org.openagency.voice;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.AudioTrack;
import android.media.MediaRecorder;
import android.media.audiofx.AcousticEchoCanceler;
import android.net.Uri;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicReference;

import org.openagency.voice.VoiceTurnStore.Turn;

public final class VoiceService extends Service {
    private static final String CHANNEL = "listening";
    private static final String MUTE = "org.openagency.voice.MUTE";
    private static final String STOP = "org.openagency.voice.STOP";
    static final String LISTEN_NOW = "org.openagency.voice.LISTEN_NOW";
    static final String REPLAY = "org.openagency.voice.REPLAY";
    static final String SPELL = "org.openagency.voice.SPELL";
    private static final String RETRY = "org.openagency.voice.RETRY";
    private static final String RETRY_LABEL = "Retry recording";
    private static final int NOTIFICATION = 1;
    private static final int SAMPLE_RATE = 16_000;
    private static final int HOP_MS = 80;
    private static final int MAX_HOPS = 55_000 / HOP_MS;
    private static final int FOLLOWUP_ONSET_HOPS = 2000 / HOP_MS;
    private static final int END_OF_SPEECH_MS = 880;
    private static final int ACKNOWLEDGMENT_DELAY_MS = 650;
    private static final int WAITING_DELAY_MS = 12_000;
    private static final String ARMED = "Listening for “Hey JARVIS”";

    static volatile boolean running;
    static volatile String status = "Microphone muted";
    static volatile String transcript = "";
    static volatile String reply = "";
    static volatile String replayLabel = "";
    static volatile String spellableReplyId;
    static volatile String spellTarget = "";
    static volatile String microphoneRoute = "";
    static volatile String replyRoute = "";
    static volatile boolean listenNowAvailable;
    private static final AtomicReference<byte[]> ATTACHED_PHOTO = new AtomicReference<>();

    static void attachPhoto(byte[] photo) { ATTACHED_PHOTO.set(photo); }

    static boolean photoAttached() { return ATTACHED_PHOTO.get() != null; }

    private final ExecutorService captureExecutor = Executors.newSingleThreadExecutor();
    private final ExecutorService submissions = Executors.newSingleThreadExecutor();
    private final ExecutorService watchers = Executors.newCachedThreadPool();
    private final ExecutorService speaker = Executors.newSingleThreadExecutor();
    private final ExecutorService controls = Executors.newSingleThreadExecutor();
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable keepAwake = new Runnable() {
        @Override public void run() {
            wakeLock.acquire(300_000);
            handler.postDelayed(this, 120_000);
        }
    };
    private volatile boolean closing;
    private volatile boolean failed;
    private volatile AgencyClient client;
    private volatile AudioRecord mic;
    private VoiceTurnStore turnStore;
    private VoiceAudioRoute audioRoute;
    private PowerManager.WakeLock wakeLock;

    // Capture, streaming receipts, conversation events and speech run independently.
    // Changes to the displayed turn and output are serialized under this service's lock.
    private final Map<String, Turn> turns = new LinkedHashMap<>();
    private volatile boolean listenRequested;
    private boolean microphoneReady;
    private Turn selected;
    private long outputRevision;
    private Playing playing;
    private boolean awaitingReceipt;
    private AgencyClient.Clip unconfirmed;
    private boolean followupAvailable;
    private String captureStage;
    private String listeningOverlap;
    private String notice;
    private String playbackNotice;

    private static final class Playing {
        final Turn turn;
        final String cue;
        final String message;
        final VoiceOutput output;

        Playing(Turn turn, String message, String cue, VoiceOutput output) {
            this.turn = turn;
            this.message = message;
            this.cue = cue;
            this.output = output;
        }
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null || MUTE.equals(intent.getAction())) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (STOP.equals(intent.getAction())) {
            String origin = intent.getStringExtra("origin");
            if (origin != null && client != null) controls.execute(() -> stopTurn(origin));
            return START_NOT_STICKY;
        }
        if (REPLAY.equals(intent.getAction())) {
            replay();
            return START_NOT_STICKY;
        }
        if (SPELL.equals(intent.getAction())) {
            spellReply(intent.getStringExtra("message"));
            return START_NOT_STICKY;
        }
        if (RETRY.equals(intent.getAction())) {
            retry(intent.getData());
            return START_NOT_STICKY;
        }
        if (LISTEN_NOW.equals(intent.getAction())) {
            if (running) requestListening();
            else stopSelfResult(startId);
            return START_NOT_STICKY;
        }
        if (running) return START_NOT_STICKY;
        var settings = MainActivity.credentials(this);
        String token = settings.getString("token", null);
        if (token == null) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            failed = true;
            status = "Microphone permission is needed for hands-free listening.";
            stopSelf();
            return START_NOT_STICKY;
        }
        client = new AgencyClient(settings.getString("server", ""), settings.getString("conversation", ""), token);
        turnStore = new VoiceTurnStore(settings, token);
        audioRoute = new VoiceAudioRoute(getSystemService(AudioManager.class), intent);
        var manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL, "Hands-free microphone",
            NotificationManager.IMPORTANCE_LOW));
        transcript = "";
        reply = "";
        replayLabel = "";
        spellableReplyId = null;
        spellTarget = "";
        microphoneRoute = "";
        replyRoute = "";
        status = "Loading the local wake detector";
        try {
            startForeground(NOTIFICATION, notification());
        } catch (SecurityException error) {
            failed = true;
            status = "Open Open Agency Voice to enable the microphone service.";
            stopSelf();
            return START_NOT_STICKY;
        }
        running = true;
        wakeLock = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,
            "OpenAgency:VoiceCompanion");
        wakeLock.setReferenceCounted(false);
        handler.post(keepAwake);
        captureExecutor.execute(this::listen);
        return START_NOT_STICKY;
    }

    private synchronized Notification notification() {
        int flags = PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT;
        var activity = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), flags);
        var mute = PendingIntent.getService(this, 1, new Intent(this, VoiceService.class).setAction(MUTE), flags);
        var notice = new Notification.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_btn_speak_now).setContentTitle("Open Agency Voice")
            .setContentText(status).setContentIntent(activity).setOngoing(true)
            .setVisibility(Notification.VISIBILITY_PRIVATE).setOnlyAlertOnce(true)
            .addAction(new Notification.Action.Builder(null, "Mute microphone", mute).build());
        if (selected != null && selected.pending) {
            var action = new Intent(this, VoiceService.class).setAction(STOP)
                .setData(Uri.fromParts("agency-turn", selected.origin, null)).putExtra("origin", selected.origin);
            var stop = PendingIntent.getService(this, 2, action, flags);
            notice.addAction(new Notification.Action.Builder(null, "Stop request", stop).build());
        }
        if (canRetry()) {
            var action = new Intent(this, VoiceService.class).setAction(RETRY)
                .setData(Uri.fromParts("agency-recording", unconfirmed.id.toString(), null));
            var retry = PendingIntent.getService(this, 3, action, flags);
            notice.addAction(new Notification.Action.Builder(null, RETRY_LABEL, retry).build());
        }
        if (canListenNow()) {
            var action = new Intent(this, VoiceService.class).setAction(LISTEN_NOW);
            var listen = PendingIntent.getService(this, 4, action, flags);
            notice.addAction(new Notification.Action.Builder(null, "Listen now", listen).build());
        }
        return notice.build();
    }

    private synchronized void publish() {
        if (closing || failed) return;
        status = captureStage != null ? captureStage : awaitingReceipt ? "Submitting request" :
            notice != null ? notice : playbackNotice != null ? playbackNotice :
            selected != null && selected.stage != null ? selected.stage : ARMED;
        replayLabel = replayLabel();
        spellTarget = selected == null ? "" : selected.spellTarget;
        spellableReplyId = spellableReply();
        listenNowAvailable = canListenNow();
        getSystemService(NotificationManager.class).notify(NOTIFICATION, notification());
    }

    private boolean canListenNow() {
        return microphoneReady && !failed && !listenRequested && captureStage == null && unconfirmed == null && canRecord();
    }

    private synchronized void requestListening() {
        if (!canListenNow()) return;
        listenRequested = true;
        publish();
    }

    private boolean canRetry() {
        return unconfirmed != null && !awaitingReceipt && captureStage == null && !closing && !failed;
    }

    private synchronized void retry(Uri recording) {
        if (canRetry() && recording != null && unconfirmed.id.toString().equals(recording.getSchemeSpecificPart())) {
            submit(unconfirmed);
        }
    }

    private String replayLabel() {
        if (canRetry()) return RETRY_LABEL;
        if (selected == null || playing != null || awaitingReceipt || captureStage != null) return "";
        if (selected.pending) return selected.reviewId() == null ? "" : "Play approval request";
        return selected.replyId == null ? "" : "Play reply";
    }

    private String spellableReply() {
        if (selected == null || selected.pending || !selected.spellable || canRetry() || replayLabel().isEmpty()) return null;
        return selected.replyId;
    }

    private synchronized void spellReply(String message) {
        // A new request can replace the displayed turn while the tap is in flight.
        if (message == null || closing || failed || !message.equals(spellableReply())) return;
        notice = null;
        play(selected, message, "spell", null, true);
        publish();
    }

    private synchronized void replay() {
        if (replayLabel().isEmpty() || closing || failed) return;
        if (canRetry()) {
            submit(unconfirmed);
            return;
        }
        notice = null;
        if (selected.pending) playReview(selected, true);
        else play(selected, selected.replyId, null, null, true);
        publish();
    }

    private void stopTurn(String origin) {
        try {
            synchronized (this) {
                if (selected != null && selected.origin.equals(origin)) {
                    selected.audible = false;
                    stopOutput();
                }
            }
            client.stop(origin);
        } catch (AgencyClient.Rejected error) {
            if (error.pairingEnded()) endPairing();
            else setNotice(error.getMessage());
        } catch (IOException error) {
            setNotice("Could not send Stop. Check the connection.");
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
        }
    }

    private void listen() {
        try {
            client.checkPairing();
            try (var detector = new WakeDetector(client.wakeModels())) {
                audioRoute.open(getMainExecutor(), () -> fail(VoiceAudioRoute.ROUTE_LOST));
                restoreTurns();
                capture(detector);
            }
        } catch (AgencyClient.Rejected error) {
            if (!closing && error.pairingEnded()) endPairing();
            else if (!closing) fail(error.getMessage());
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
        } catch (Exception error) {
            if (!closing) fail(error.getMessage() == null ? "Hands-free listening could not start." : error.getMessage());
        } finally {
            stopSelf();
        }
    }

    private synchronized void restoreTurns() {
        if (closing) return;
        var restored = turnStore.load();
        turns.putAll(restored.turns);
        selected = turns.get(restored.selectedOrigin);
        if (selected != null) {
            transcript = selected.transcript;
            reply = selected.reply;
        }
        for (Turn turn : turns.values()) {
            if (turn.pending) watchers.execute(() -> watch(turn));
        }
        publish();
    }

    private void checkpoint() {
        turns.values().removeIf(turn -> !turn.pending && turn != selected);
        if (!turnStore.save(turns.values(), selected)) notice = "Could not save the request on this phone.";
    }

    private void capture(WakeDetector detector) throws Exception {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            throw new IOException("Microphone permission was removed.");
        }
        int minimum = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT);
        if (minimum <= 0) throw new IOException("This microphone cannot provide 16 kHz audio.");
        int source = audioRoute.explicit() ? MediaRecorder.AudioSource.VOICE_COMMUNICATION :
            MediaRecorder.AudioSource.VOICE_RECOGNITION;
        var recorder = new AudioRecord(source, SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, Math.max(minimum, WakeDetector.HOP * 8));
        mic = recorder;
        AcousticEchoCanceler echo = null;
        AudioTrack wakeCue = null;
        try {
            if (closing) return;
            try {
                if (AcousticEchoCanceler.isAvailable()) {
                    echo = AcousticEchoCanceler.create(recorder.getAudioSessionId());
                    if (echo != null) echo.setEnabled(true);
                }
            } catch (RuntimeException ignored) {
                // Some devices advertise echo cancellation without supporting this input route.
            }
            try {
                wakeCue = VoiceOutput.wakeCue(audioRoute);
            } catch (IOException | RuntimeException ignored) {
                // A device without a tone output can still accept spoken requests.
            }
            recorder.startRecording();
            short[] pcm = new short[WakeDetector.HOP];
            int window = 0;
            int quiet = 0;
            int hops = 0;
            byte[] lead = null;
            var followupOnset = new ArrayList<byte[]>(FOLLOWUP_ONSET_HOPS);
            String target = null;
            boolean woke = false;
            AgencyClient.Clip clip = null;
            boolean firstFrame = true;
            publish();
            while (!closing && readFrame(recorder, pcm)) {
                var input = firstFrame ? audioRoute.awaitRoute(recorder, true, () -> closing) : recorder.getRoutedDevice();
                microphoneRoute = audioRoute.input(input);
                if (firstFrame && !closing) {
                    synchronized (this) {
                        microphoneReady = true;
                        publish();
                    }
                    watchers.execute(() -> {
                        try {
                            client.prepareVoice();
                        } catch (IOException ignored) {
                            // The normal turn can load its model if standby preparation is unavailable.
                        }
                    });
                }
                firstFrame = false;
                boolean requested = listenRequested;
                if (clip == null && !woke && (requested || detector.detect(pcm))) {
                    synchronized (this) {
                        // Only the capture thread opens an utterance. A button press never restarts the microphone.
                        listenRequested = false;
                        if (canRecord()) {
                            // A button press is intentional. A detector hit only
                            // opens capture until accept() confirms a new request.
                            if (requested) stopOutput();
                            target = listenForSpeech(true);
                            woke = true;
                        }
                    }
                    if (woke) {
                        if (wakeCue != null) {
                            try {
                                wakeCue.stop();
                                if (wakeCue.reloadStaticData() == AudioTrack.SUCCESS) wakeCue.play();
                            } catch (IllegalStateException ignored) {
                                // Keep the request window open if the wake sound cannot play.
                            }
                        }
                        detector.reset();
                        followupOnset.clear();
                        quiet = 0;
                        hops = 0;
                        lead = null;
                        window = 6000 / HOP_MS;
                        for (int i = 0; i < 2 && !closing; i++) readFrame(recorder, pcm);
                        continue;
                    }
                }
                if (clip == null && !woke && followupOnset.isEmpty()) {
                    if (window > 0 && photoAttached()) {
                        window = 0;
                        lead = null;
                        setCaptureStage(null);
                    }
                    if (window == 0) {
                        synchronized (this) {
                            if (takeFollowup()) {
                                window = 10_000 / HOP_MS;
                                target = listenForSpeech(false);
                            }
                        }
                    }
                }
                if (clip == null && window == 0) continue;
                boolean speech = isSpeech(pcm);
                if (clip == null && followupOnset.isEmpty()) {
                    if (--window == 0) {
                        woke = false;
                        setCaptureStage(null);
                    }
                    if (!speech || window == 0) {
                        lead = null;
                        continue;
                    }
                    if (lead == null) {
                        lead = encode(pcm);
                        continue;
                    }
                    if (woke) {
                        clip = beginClip(target, true);
                        client.send(clip, lead);
                    } else {
                        // Keep the start on the phone until wake detection can distinguish it from an ordinary question.
                        followupOnset.add(lead);
                    }
                    lead = null;
                }
                quiet = speech ? 0 : quiet + HOP_MS;
                hops++;
                byte[] frame = encode(pcm);
                if (clip == null) {
                    followupOnset.add(frame);
                    if (followupOnset.size() < FOLLOWUP_ONSET_HOPS && quiet < END_OF_SPEECH_MS) continue;
                    clip = beginClip(target, false);
                    for (byte[] buffered : followupOnset) client.send(clip, buffered);
                    followupOnset.clear();
                } else {
                    client.send(clip, frame);
                }
                if (hops >= MAX_HOPS || quiet >= END_OF_SPEECH_MS) {
                    submit(clip);
                    clip = null;
                    window = 0;
                    quiet = 0;
                    hops = 0;
                    woke = false;
                    detector.reset();
                }
            }
            if (!closing) throw new IOException("Microphone input ended.");
        } finally {
            synchronized (this) {
                microphoneReady = false;
                listenNowAvailable = false;
            }
            mic = null;
            microphoneRoute = "";
            try { recorder.stop(); } catch (IllegalStateException ignored) { }
            if (echo != null) echo.release();
            if (wakeCue != null) wakeCue.release();
            recorder.release();
        }
    }

    private synchronized boolean canRecord() { return !awaitingReceipt && !closing; }

    private synchronized boolean takeFollowup() {
        if (!followupAvailable || !canRecord()) return false;
        followupAvailable = false;
        return !photoAttached();
    }

    private synchronized String listenForSpeech(boolean explicitWake) {
        String target = playing != null ? playing.turn.origin : selected == null ? null : selected.origin;
        // A wake can land on the last syllable, before the two speech frames
        // needed to start a clip. Keep its context through that gap.
        listeningOverlap = playing != null ? playing.message : selected != null && selected.pending ? selected.origin : null;
        notice = null;
        setCaptureStage(explicitWake ? "Listening for your request" : "Listening for a follow-up");
        return target;
    }

    private synchronized AgencyClient.Clip beginClip(String target, boolean woke) throws IOException {
        unconfirmed = null;
        var clip = new AgencyClient.Clip(target, woke ? ATTACHED_PHOTO.getAndSet(null) : null);
        if (playing != null) listeningOverlap = playing.message;
        clip.overlapMessage = listeningOverlap;
        clip.woke = woke;
        if (clip.overlapMessage == null) {
            transcript = "";
            reply = "";
        }
        client.begin(clip, this::preview);
        setCaptureStage("Recording your request");
        return clip;
    }

    private synchronized void preview(String text) {
        if (!closing && (captureStage != null || awaitingReceipt)) transcript = text;
    }

    private synchronized void setCaptureStage(String stage) {
        captureStage = stage;
        if (stage == null) listeningOverlap = null;
        publish();
    }

    private synchronized void setNotice(String message) {
        notice = message;
        publish();
    }

    private static boolean readFrame(AudioRecord recorder, short[] pcm) {
        for (int offset = 0; offset < pcm.length;) {
            int count = recorder.read(pcm, offset, pcm.length - offset, AudioRecord.READ_BLOCKING);
            if (count <= 0) return false;
            offset += count;
        }
        return true;
    }

    private static byte[] encode(short[] pcm) {
        var bytes = ByteBuffer.allocate(pcm.length * 2).order(ByteOrder.LITTLE_ENDIAN);
        bytes.asShortBuffer().put(pcm);
        return bytes.array();
    }

    private static boolean isSpeech(short[] pcm) {
        long power = 0;
        for (short value : pcm) power += (long) value * value;
        return power >= (long) 380 * 380 * pcm.length;
    }

    private synchronized void submit(AgencyClient.Clip clip) {
        if (closing) return;
        boolean reconnect = unconfirmed == clip;
        unconfirmed = clip;
        awaitingReceipt = true;
        notice = null;
        setCaptureStage(null);
        submissions.execute(() -> accept(clip, reconnect));
    }

    private void accept(AgencyClient.Clip clip, boolean reconnect) {
        try {
            if (reconnect) client.begin(clip, this::preview);
            var receipt = client.commit(clip, this::preview);
            if (receipt.has("overlap_decision")) {
                synchronized (this) {
                    if (closing) return;
                    if ("quiet".equals(receipt.optString("overlap_decision")) && selected != null
                            && selected.origin.equals(clip.stopTarget)) stopOutput();
                    unconfirmed = null;
                    awaitingReceipt = false;
                    publish();
                }
                return;
            }
            var message = receipt.getJSONObject("message");
            var turn = new Turn(message.getString("id"), message.optString("plain_text"));
            synchronized (this) {
                if (closing) return;
                if (selected != null) selected.audible = false;
                stopOutput();
                selected = turn;
                turns.put(turn.origin, turn);
                transcript = turn.transcript;
                reply = "";
                unconfirmed = null;
                awaitingReceipt = false;
                var immediate = receipt.optJSONObject("assistant_message");
                if (immediate != null) finishTurn(turn, immediate);
                else {
                    checkpoint();
                    publish();
                    watchers.execute(() -> watch(turn));
                    scheduleProgress(turn, "received", ACKNOWLEDGMENT_DELAY_MS);
                }
            }
        } catch (AgencyClient.Rejected error) {
            if (error.pairingEnded()) {
                endPairing();
                return;
            }
            submissionFailed(error.getMessage(), error.status >= 500);
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
        } catch (IOException | JSONException error) {
            submissionFailed("Recording not confirmed. Retry when connected.", true);
        }
    }

    private synchronized void submissionFailed(String message, boolean retryable) {
        if (closing) return;
        awaitingReceipt = false;
        if (!retryable) unconfirmed = null;
        setNotice(message);
    }

    private void watch(Turn turn) {
        try {
            while (!closing && turn.pending) {
                try {
                    client.events(turn.origin, turn.cursor, event -> acceptEvent(turn, event));
                    if (turn.pending) reconnecting(turn);
                } catch (AgencyClient.Rejected error) {
                    if (error.pairingEnded()) {
                        endPairing();
                        return;
                    }
                    reconnecting(turn);
                } catch (IOException | JSONException error) {
                    reconnecting(turn);
                }
                if (!closing && turn.pending) Thread.sleep(1200);
            }
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
        }
    }

    private synchronized void reconnecting(Turn turn) {
        if (closing || !turn.pending) return;
        turn.stage = "Reconnecting to the request";
        publish();
    }

    private synchronized boolean acceptEvent(Turn turn, JSONObject event) throws JSONException {
        if (closing || !turn.pending) return false;
        String eventType = event.optString("event_type");
        String previous = turn.reviewId();
        boolean changed = false;
        if ("voice.workflow_reviews".equals(eventType) && turn.origin.equals(event.optString("origin_message_id"))) {
            var ids = event.optJSONArray("approval_ids");
            String review = ids == null || ids.length() == 0 ? null : ids.getString(0);
            changed = !Objects.equals(turn.workflowReview, review);
            turn.workflowReview = review;
        } else if ("message.created".equals(eventType)) {
            var message = event.getJSONObject("message");
            String id = message.getString("id");
            String type = message.optString("message_type");
            var metadata = message.optJSONObject("metadata");
            String approvalEvent = metadata == null ? "" : metadata.optString("approval_event");
            String approval = message.isNull("approval_request_id") ? null : message.optString("approval_request_id");
            turn.cursor = id;
            boolean decision = "approval_result".equals(type) ||
                ("system_note".equals(type) && ("revision_requested".equals(approvalEvent) || "split".equals(approvalEvent)));
            if (decision && approval != null && turn.reviews.remove(approval) != null) {
                changed = true;
                var result = message.optJSONObject("content");
                boolean rejected = result != null && "rejected".equals(result.optString("status"));
                if (turn.reviews.isEmpty() && !turn.workflowRunning &&
                        (rejected || "revision_requested".equals(approvalEvent))) {
                    finishTurn(turn, message);
                    return false;
                }
            }
            if (metadata != null && ("turn:" + turn.origin).equals(metadata.optString("turn_id"))) {
                if ("stop_requested".equals(metadata.optString("assistant_turn_control"))) {
                    finishTurn(turn, null);
                    return false;
                }
                if ("execution_completed".equals(type) ||
                        ("assistant_text".equals(type) && !metadata.optBoolean("turn_handoff"))) {
                    finishTurn(turn, message);
                    return false;
                }
                if ("execution_started".equals(type) && !turn.workflowRunning) {
                    changed = true;
                    turn.workflowRunning = true;
                }
                if (approval != null && ("approval_request".equals(type) || "workflow_proposal".equals(type) ||
                        "workflow_update_proposal".equals(type)) && turn.reviews.putIfAbsent(approval, id) == null) {
                    changed = true;
                }
            }
        } else {
            return true;
        }
        if (changed) checkpoint();
        updateReview(turn, previous);
        return true;
    }

    private void updateReview(Turn turn, String previous) {
        String previousStage = turn.stage;
        turn.stage = turn.waitingStage();
        if (selected != turn) return;
        String review = turn.reviewId();
        if (!Objects.equals(previous, review)) {
            playbackNotice = null;
            if (playing != null && playing.turn == turn && playing.cue != null) stopOutput();
            if (review != null) playReview(turn, false);
        }
        if (!Objects.equals(previous, review) || !Objects.equals(previousStage, turn.stage)) publish();
    }

    private void finishTurn(Turn turn, JSONObject message) {
        turn.pending = false;
        turn.stage = null;
        turn.reply = message == null ? "Stop requested." : message.optString("plain_text");
        turn.replyId = message == null ? null : message.optString("id");
        String phrase = turn.reply.trim();
        String target = message == null ? "" : message.optString("spell_target", "");
        turn.spellTarget = phrase.contains(target) ? target : "";
        turn.spellable = message != null && "assistant_text".equals(message.optString("message_type"))
            && (!turn.spellTarget.isEmpty() || (phrase.length() <= 24 && phrase.matches("[A-Za-z]+( [A-Za-z]+)*[.!?]?")
            && phrase.replaceAll("[.!?]$", "").length() >= 2));
        checkpoint();
        if (selected != turn) return;
        stopOutput();
        reply = turn.reply;
        if (turn.replyId != null) play(turn, turn.replyId, null, null, false);
        publish();
    }

    private void scheduleProgress(Turn turn, String mode, int delay) {
        long revision = outputRevision;
        handler.postDelayed(() -> {
            synchronized (this) {
                if (revision != outputRevision || !turn.pending || playing != null ||
                        !"Agency is working".equals(turn.stage)) return;
                if ("waiting".equals(mode) && (captureStage != null || unconfirmed != null)) return;
                play(turn, turn.origin, mode, null, false);
            }
        }, delay);
    }

    private void playReview(Turn turn, boolean manual) {
        String review = turn.reviewId();
        String message = turn.reviews.get(review);
        if (message != null) play(turn, message, "review", review, manual);
        else if (review != null) play(turn, turn.origin, "workflow", review, manual);
    }

    private void play(Turn turn, String message, String mode, String cue, boolean manual) {
        if (closing || failed || (!turn.audible && !manual) || selected != turn) return;
        // An answer or approval can arrive while the same turn's microphone
        // window is open or its speech is being screened. Speak it exactly once.
        if (captureStage != null && listeningOverlap == null) return;
        if (awaitingReceipt && (unconfirmed == null || unconfirmed.overlapMessage == null
                || !turn.origin.equals(unconfirmed.stopTarget))) return;
        stopOutput();
        if (mode == null) turn.stage = "Speaking reply";
        if ("spell".equals(mode)) turn.stage = "Spelling reply";
        var sound = new Playing(turn, message, cue, new VoiceOutput(getCacheDir(), audioRoute, this::reportReplyRoute));
        playing = sound;
        sound.output.attach(speaker.submit(() -> speak(sound, message, mode)));
    }

    private void speak(Playing sound, String message, String mode) {
        boolean played = false;
        try {
            client.play(message, mode, "workflow".equals(mode) ? sound.cue : null, sound.output);
            played = !sound.output.cancelled();
        } catch (AgencyClient.Rejected error) {
            // A missing speech resource can return 404 while the device is still paired.
            if ((error.status == 401 || error.status == 403) && !sound.output.cancelled()) endPairing();
        } catch (VoiceAudioRoute.Unavailable error) {
            if (!sound.output.cancelled()) fail(error.getMessage());
        } catch (IOException ignored) {
            // Keep the saved message available for replay.
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
        } finally {
            playbackEnded(sound, mode, played);
        }
    }

    private void reportReplyRoute(String device) {
        if (!closing && !device.isEmpty()) replyRoute = device;
    }

    private synchronized void playbackEnded(Playing sound, String mode, boolean played) {
        if (playing != sound) return;
        playing = null;
        if (!sound.turn.pending) {
            sound.turn.stage = null;
            followupAvailable = played;
        } else if (played && "received".equals(mode)) {
            scheduleProgress(sound.turn, "waiting", WAITING_DELAY_MS);
        }
        if (!played && !sound.output.cancelled()) {
            if (mode == null) playbackNotice = "Could not play the reply. Use Play reply to try again.";
            else if ("spell".equals(mode)) playbackNotice = "Could not spell the reply. Try Play reply.";
            else if ("review".equals(mode) || "workflow".equals(mode)) {
                playbackNotice = "Could not play the approval request. Use Play approval request to try again.";
            }
        }
        publish();
    }

    private void stopOutput() {
        outputRevision++;
        followupAvailable = false;
        playbackNotice = null;
        if (playing == null) return;
        Playing sound = playing;
        playing = null;
        if (!sound.turn.pending) sound.turn.stage = null;
        sound.output.cancel();
    }

    private synchronized void endPairing() {
        if (closing) return;
        turnStore.forgetIfCurrent();
        attachPhoto(null);
        fail("Pairing has ended. Create a new code in Assistant.");
    }

    private synchronized void fail(String message) {
        if (closing) return;
        failed = true;
        stopOutput();
        status = message;
        stopSelf();
    }

    @Override public void onDestroy() {
        synchronized (this) {
            closing = true;
            unconfirmed = null;
            listenNowAvailable = false;
            stopOutput();
        }
        handler.removeCallbacksAndMessages(null);
        if (client != null) client.close();
        AudioRecord recorder = mic;
        if (recorder != null) {
            try { recorder.stop(); } catch (IllegalStateException ignored) { }
        }
        if (audioRoute != null) audioRoute.close();
        captureExecutor.shutdownNow();
        submissions.shutdownNow();
        watchers.shutdownNow();
        speaker.shutdownNow();
        controls.shutdownNow();
        if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        if (!failed) status = "Microphone muted";
        replayLabel = "";
        spellableReplyId = null;
        spellTarget = "";
        attachPhoto(null);
        microphoneRoute = "";
        replyRoute = "";
        running = false;
        stopForeground(STOP_FOREGROUND_REMOVE);
        super.onDestroy();
    }
}
