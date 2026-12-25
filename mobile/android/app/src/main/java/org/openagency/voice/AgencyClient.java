package org.openagency.voice;

import java.io.IOException;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.function.Consumer;

import org.json.JSONException;
import org.json.JSONObject;

import okhttp3.Call;
import okhttp3.HttpUrl;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;
import okio.ByteString;

final class AgencyClient implements AutoCloseable {
    private static final MediaType JSON = MediaType.get("application/json");
    private static final OkHttpClient HTTP = new OkHttpClient.Builder()
        .followRedirects(false).followSslRedirects(false)
        .readTimeout(75, TimeUnit.SECONDS).build();
    private final HttpUrl root;
    private final String conversation;
    private final String token;
    private final Set<Call> calls = ConcurrentHashMap.newKeySet();
    private volatile VoiceSocket activeSocket;
    private volatile boolean closed;

    static class Rejected extends IOException {
        final int status;
        Rejected(int status, String detail) {
            super(detail);
            this.status = status;
        }

        boolean pairingEnded() {
            return status == 401 || status == 403 || status == 404;
        }
    }

    static final class Clip {
        final UUID id = UUID.randomUUID();
        final String stopTarget;
        String overlapMessage;
        boolean woke;
        final byte[] photo;
        final List<byte[]> chunks = new ArrayList<>();

        Clip(String stopTarget, byte[] photo) {
            this.stopTarget = stopTarget;
            this.photo = photo;
        }
    }

    AgencyClient(String server, String conversation, String token) {
        this.root = origin(server);
        this.conversation = conversation;
        this.token = token;
    }

    static HttpUrl origin(String server) {
        HttpUrl url = HttpUrl.parse(server.trim());
        if (url == null || !url.isHttps() || !url.encodedPath().equals("/") ||
                !url.username().isEmpty() || !url.password().isEmpty() ||
                url.query() != null || url.fragment() != null) {
            throw new IllegalArgumentException("Enter the private HTTPS server address.");
        }
        return url;
    }

    static JSONObject pair(String server, String code) throws IOException, JSONException {
        Request request = new Request.Builder()
            .url(origin(server).newBuilder().addPathSegments("conversations/voice/pair").build())
            .post(RequestBody.create(new JSONObject().put("code", code).toString(), JSON)).build();
        try (Response response = HTTP.newCall(request).execute()) {
            if (!response.isSuccessful()) {
                throw new Rejected(response.code(), "Pairing failed. Check the server and create a fresh code.");
            }
            return new JSONObject(response.body().string());
        }
    }

    private HttpUrl.Builder conversationUrl() {
        return root.newBuilder().addPathSegment("conversations").addPathSegment(conversation);
    }

    private Request.Builder authorized(HttpUrl.Builder url) {
        return new Request.Builder().url(url.build()).header("Authorization", "Bearer " + token);
    }

    byte[][] wakeModels() throws IOException {
        byte[][] models = new byte[WakeDetector.MODELS.length][];
        for (int i = 0; i < models.length; i++) {
            HttpUrl url = root.newBuilder().addPathSegments("voice-companion/wake")
                .addPathSegment(WakeDetector.MODELS[i]).build();
            int position = i;
            models[i] = withResponse(new Request.Builder().url(url).build(), response -> {
                if (!response.isSuccessful()) throw new IOException("Install local wake assets on the Agency server.");
                var source = response.body().source();
                if (source.request(2_000_000)) throw new IOException("The wake model is too large.");
                byte[] bytes = source.readByteArray();
                if (!sha256(bytes).equals(WakeDetector.CHECKSUMS[position])) {
                    throw new IOException("The wake model failed its integrity check.");
                }
                return bytes;
            });
        }
        return models;
    }

    private static String sha256(byte[] bytes) throws IOException {
        try {
            return ByteString.of(MessageDigest.getInstance("SHA-256").digest(bytes)).hex();
        } catch (NoSuchAlgorithmException error) {
            throw new IOException(error);
        }
    }

    void begin(Clip clip, Consumer<String> preview) throws IOException {
        if (closed) throw new IOException("Microphone service stopped.");
        var socket = new VoiceSocket(clip, preview);
        activeSocket = socket;
        socket.connect();
        if (closed) socket.cancel();
    }

    void send(Clip clip, byte[] frame) {
        VoiceSocket current = activeSocket;
        synchronized (clip) {
            clip.chunks.add(frame);
            if (current != null && current.clip == clip) current.flush();
        }
    }

    JSONObject commit(Clip clip, Consumer<String> preview) throws IOException, InterruptedException, JSONException {
        for (int attempt = 0; attempt < 2; attempt++) {
            VoiceSocket current = activeSocket;
            try {
                synchronized (clip) {
                    current.committed = true;
                    current.flush();
                }
                return current.receipt.get(clip.photo == null ? 65 : 180, TimeUnit.SECONDS);
            } catch (ExecutionException | TimeoutException error) {
                if (error.getCause() instanceof Rejected) throw (Rejected) error.getCause();
                if (attempt == 1 || closed) throw new IOException("Could not confirm the recording. Check the connection.", error);
            } finally {
                current.cancel();
            }
            begin(clip, preview);
        }
        throw new IllegalStateException("Recording retry did not run.");
    }

    void stop(String origin) throws IOException, InterruptedException {
        var url = conversationUrl().addPathSegment("turns").addPathSegment(origin).addPathSegment("stop");
        withResponse(authorized(url).post(RequestBody.create(new byte[0])).build(), response -> {
            requireSuccess(response);
            return null;
        });
    }

    void play(String message, String mode, String workflowReview, VoiceOutput output)
            throws IOException, InterruptedException {
        var url = conversationUrl().addPathSegment("messages").addPathSegment(message).addPathSegment("speech");
        if ("received".equals(mode) || "waiting".equals(mode)) url.addQueryParameter("progress", mode);
        if ("spell".equals(mode)) url.addQueryParameter("spell", "true");
        if ("review".equals(mode)) url.addQueryParameter("pending_approval", "true");
        if ("workflow".equals(mode)) url.addQueryParameter("workflow_approval_id", workflowReview);
        var stream = url.addQueryParameter("format", "pcm").addQueryParameter("verify_completion", "true").build();
        if (!playSpeech(stream, mode, output, true) && !output.cancelled()) {
            playSpeech(url.setQueryParameter("format", "file").removeAllQueryParameters("verify_completion").build(),
                mode, output, false);
        }
    }

    private boolean playSpeech(HttpUrl url, String mode, VoiceOutput output, boolean retryFile)
            throws IOException, InterruptedException {
        try {
            return withResponse(authorized(url.newBuilder()).build(), output::attach, response -> {
                if (response.code() == 409 && mode != null) return true;
                requireSuccess(response);
                try {
                    output.play(response);
                } catch (InterruptedException error) {
                    Thread.currentThread().interrupt();
                    throw new IOException(error);
                } catch (IOException error) {
                    if (retryFile && response.header("Content-Type", "").startsWith("audio/pcm")
                            && !(error instanceof VoiceAudioRoute.Unavailable)) return false;
                    throw error;
                }
                return true;
            });
        } catch (IOException error) {
            if (Thread.currentThread().isInterrupted()) throw new InterruptedException();
            throw error;
        }
    }

    void events(String origin, String after, EventHandler handler) throws IOException, JSONException, InterruptedException {
        var url = conversationUrl().addPathSegment("stream").addQueryParameter("voice_origin", origin)
            .addQueryParameter("after", after);
        Call call = open(authorized(url).build());
        try (Response response = call.execute()) {
            requireSuccess(response);
            var source = response.body().source();
            for (String line; !closed && (line = source.readUtf8Line()) != null; ) {
                if (line.startsWith("data: ") && !handler.accept(new JSONObject(line.substring(6)))) return;
            }
        } finally {
            calls.remove(call);
        }
    }

    interface EventHandler {
        boolean accept(JSONObject event) throws IOException, JSONException, InterruptedException;
    }

    void checkPairing() throws IOException {
        var url = conversationUrl().addPathSegment("stream").addQueryParameter("idle_timeout_seconds", "0.25");
        withResponse(authorized(url).build(), response -> {
            requireSuccess(response);
            return null;
        });
    }

    void prepareVoice() throws IOException {
        var url = root.newBuilder().addPathSegments("conversations/voice/prepare")
            .addQueryParameter("conversation_id", conversation);
        withResponse(authorized(url).post(RequestBody.create(new byte[0])).build(),
            call -> call.timeout().timeout(3, TimeUnit.SECONDS), response -> {
                requireSuccess(response);
                return null;
            });
    }

    private interface ReadResponse<T> {
        T read(Response response) throws IOException;
    }

    private <T> T withResponse(Request request, ReadResponse<T> reader) throws IOException {
        return withResponse(request, ignored -> {}, reader);
    }

    private <T> T withResponse(Request request, Consumer<Call> onCall, ReadResponse<T> reader) throws IOException {
        Call call = open(request);
        try {
            onCall.accept(call);
            try (Response response = call.execute()) {
                return reader.read(response);
            }
        } finally {
            calls.remove(call);
        }
    }

    private Call open(Request request) throws IOException {
        Call call = HTTP.newCall(request);
        calls.add(call);
        if (closed) {
            calls.remove(call);
            throw new IOException("Microphone service stopped.");
        }
        return call;
    }

    private static void requireSuccess(Response response) throws Rejected {
        if (!response.isSuccessful()) {
            throw new Rejected(response.code(), "Agency returned HTTP " + response.code() + ".");
        }
    }

    @Override public void close() {
        closed = true;
        VoiceSocket audio = activeSocket;
        if (audio != null) audio.cancel();
        for (Call call : calls) call.cancel();
    }

    private final class VoiceSocket extends WebSocketListener {
        final Clip clip;
        final Consumer<String> preview;
        final CompletableFuture<JSONObject> receipt = new CompletableFuture<>();
        volatile WebSocket socket;
        int sent;
        boolean ready;
        boolean supportsWakeHint;
        boolean previews;
        int maxPhotoBytes;
        boolean committed;
        boolean commitSent;

        VoiceSocket(Clip clip, Consumer<String> preview) {
            this.clip = clip;
            this.preview = preview;
        }

        void connect() {
            var url = conversationUrl().addPathSegments("voice/input");
            socket = HTTP.newWebSocket(authorized(url).build(), this);
        }

        void flush() {
            if (!ready || receipt.isDone() || commitSent) return;
            try {
                while (sent < clip.chunks.size()) {
                    if (!socket.send(ByteString.of(clip.chunks.get(sent++)))) throw new IOException("Audio connection ended.");
                    if (previews && !committed && sent % 38 == 0) socket.send("{\"type\":\"preview\"}");
                }
                if (committed) {
                    if (clip.photo != null) {
                        if (clip.photo.length > maxPhotoBytes) {
                            throw new Rejected(422, "The connected Agency server could not accept this photo.");
                        }
                        String photoControl = new JSONObject().put("type", "photo").put("size", clip.photo.length).toString();
                        if (!socket.send(photoControl) || !socket.send(ByteString.of(clip.photo))) {
                            throw new IOException("Photo connection ended.");
                        }
                    }
                    JSONObject frame = new JSONObject().put("type", "commit").put("recording_id", clip.id.toString());
                    if (clip.stopTarget != null) frame.put("stop_target", clip.stopTarget).put("allow_followup", true);
                    if (clip.overlapMessage != null) frame.put("overlap_message_id", clip.overlapMessage);
                    if (clip.overlapMessage != null && clip.woke && supportsWakeHint) frame.put("wake_detected", true);
                    if (!socket.send(frame.toString())) throw new IOException("Audio connection ended.");
                    commitSent = true;
                }
            } catch (JSONException | IOException error) {
                receipt.completeExceptionally(error);
            }
        }

        @Override public void onMessage(WebSocket connection, String text) {
            try {
                JSONObject frame = new JSONObject(text);
                switch (frame.getString("type")) {
                    case "ready":
                        if (frame.optInt("sample_rate_hz") != 16_000 || !"pcm_s16le".equals(frame.optString("encoding"))
                                || frame.optInt("channels") != 1) {
                            throw new IOException("Unsupported Agency audio format.");
                        }
                        synchronized (clip) {
                            socket = connection;
                            ready = true;
                            supportsWakeHint = frame.optBoolean("supports_wake_hint");
                            previews = clip.overlapMessage == null && frame.optBoolean("transcript_preview");
                            maxPhotoBytes = frame.optInt("max_photo_bytes");
                            flush();
                        }
                        break;
                    case "transcript_preview":
                        if (activeSocket == this && !closed && !receipt.isDone()) preview.accept(frame.getString("text"));
                        break;
                    case "accepted":
                        if (!clip.id.toString().equals(frame.getString("recording_id"))) {
                            throw new IOException("Unexpected recording receipt.");
                        }
                        receipt.complete(frame.getJSONObject("result"));
                        break;
                    case "error":
                        receipt.completeExceptionally(new Rejected(frame.optInt("status", 422),
                            frame.optString("detail", "Agency could not accept the recording.")));
                        break;
                    default:
                        break;
                }
            } catch (IOException | JSONException error) {
                receipt.completeExceptionally(error);
            }
        }

        @Override public void onFailure(WebSocket connection, Throwable error, Response response) {
            if (response != null && (response.code() == 401 || response.code() == 403 || response.code() == 404)) {
                receipt.completeExceptionally(new Rejected(response.code(), "Could not open the paired microphone stream."));
            } else {
                receipt.completeExceptionally(error);
            }
        }

        @Override public void onClosing(WebSocket connection, int code, String reason) {
            if (code == 1008) receipt.completeExceptionally(new Rejected(403, "Pairing has ended."));
            else receipt.completeExceptionally(new IOException("Audio connection closed."));
            connection.close(1000, null);
        }

        void cancel() {
            receipt.completeExceptionally(new IOException("Audio connection closed."));
            WebSocket connection = socket;
            if (connection != null) connection.cancel();
        }
    }
}
