package org.openagency.voice;

import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioTrack;
import android.media.MediaPlayer;
import android.os.Build;
import android.os.SystemClock;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;

import okhttp3.Call;
import okhttp3.Response;

final class VoiceOutput {
    private static final byte[] PCM_COMPLETION_MARKER = "\0AGENCY_PCM_END\377".getBytes(StandardCharsets.ISO_8859_1);
    private static final AudioAttributes SPEECH = new AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build();
    private static final AudioAttributes COMMUNICATION = new AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build();
    private final File cache;
    private final VoiceAudioRoute route;
    private final Consumer<String> observedOutput;
    private volatile boolean cancelled;
    private volatile Call call;
    private volatile Future<?> task;
    private volatile Runnable muteOutput;

    VoiceOutput(File cache, VoiceAudioRoute route, Consumer<String> observedOutput) {
        this.cache = cache;
        this.route = route;
        this.observedOutput = observedOutput;
    }

    void attach(Call request) {
        call = request;
        if (cancelled) request.cancel();
    }

    void attach(Future<?> worker) {
        task = worker;
        if (cancelled) worker.cancel(true);
    }

    boolean cancelled() { return cancelled; }

    void cancel() {
        cancelled = true;
        Runnable mute = muteOutput;
        if (mute != null) {
            try { mute.run(); } catch (IllegalStateException ignored) { }
        }
        Call request = call;
        if (request != null) request.cancel();
        Future<?> worker = task;
        if (worker != null) worker.cancel(true);
    }

    private AudioAttributes speechAttributes() { return route.explicit() ? COMMUNICATION : SPEECH; }

    static AudioTrack wakeCue(VoiceAudioRoute route) throws IOException {
        int rate = 24_000;
        short[] samples = new short[rate * 75 / 1000];
        for (int index = 0; index < samples.length; index++) {
            double envelope = Math.min(1, Math.min(index, samples.length - 1 - index) / (rate * 0.008));
            samples[index] = (short) (7200 * envelope * Math.sin(2 * Math.PI * 740 * index / rate));
        }
        var track = new AudioTrack.Builder().setAudioAttributes(route.explicit() ? COMMUNICATION : SPEECH)
            .setAudioFormat(new AudioFormat.Builder().setSampleRate(rate)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setBufferSizeInBytes(samples.length * 2).setTransferMode(AudioTrack.MODE_STATIC).build();
        boolean ready = false;
        try {
            route.preferOutput(track);
            if (track.write(samples, 0, samples.length, AudioTrack.WRITE_BLOCKING) != samples.length) {
                throw new IOException("Android could not prepare the wake sound.");
            }
            ready = true;
            return track;
        } finally {
            if (!ready) track.release();
        }
    }

    void play(Response response) throws IOException, InterruptedException {
        if (cancelled) return;
        String mime = response.header("Content-Type", "");
        if (!mime.startsWith("audio/")) throw new IOException("Agency returned an invalid speech response.");
        if (!mime.startsWith("audio/pcm")) {
            playFile(response);
            return;
        }
        int rate;
        try {
            rate = Integer.parseInt(response.header("X-Agency-Audio-Sample-Rate", ""));
        } catch (NumberFormatException error) {
            throw new IOException("Agency returned an invalid speech sample rate.", error);
        }
        if (rate < 8000 || rate > 48000) throw new IOException("Agency returned an unsupported speech sample rate.");
        int buffer = AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT);
        var track = new AudioTrack.Builder().setAudioAttributes(speechAttributes())
            .setAudioFormat(new AudioFormat.Builder().setSampleRate(rate)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setBufferSizeInBytes(Math.max(buffer, rate / 5 * 2)).setTransferMode(AudioTrack.MODE_STREAM).build();
        byte[] bytes = new byte[4096];
        boolean verifyCompletion = "sentinel-v1".equals(response.header("X-Agency-Audio-Completion"));
        int markerBytes = verifyCompletion ? PCM_COMPLETION_MARKER.length : 0;
        int leftover = 0;
        long total = 0;
        boolean wroteAudio = false;
        try {
            muteOutput = () -> track.setVolume(0);
            route.preferOutput(track);
            if (cancelled) return;
            int frames = 0;
            if (Build.VERSION.SDK_INT >= 31 && route.explicit()) {
                frames = Math.min(track.getBufferSizeInFrames(), rate / 50);
                track.setStartThresholdInFrames(frames);
            }
            track.play();
            if (frames > 0) {
                // Start Android's route with silence. Wait for the actual sink before sending speech.
                byte[] silence = new byte[frames * 2];
                int written = track.write(silence, 0, silence.length, AudioTrack.WRITE_BLOCKING);
                if (written < 0) throw new IOException("The audio output disconnected.");
                total += written;
                observedOutput.accept(route.output(route.awaitRoute(track, false, this::cancelled)));
            }
            var audio = response.body().byteStream();
            while (!cancelled) {
                int count = audio.read(bytes, leftover, bytes.length - leftover);
                if (count < 0) break;
                count += leftover;
                int aligned = Math.max(0, count - markerBytes) & ~1;
                for (int offset = 0; offset < aligned && !cancelled;) {
                    observedOutput.accept(route.output(track.getRoutedDevice()));
                    int written = track.write(bytes, offset, aligned - offset, AudioTrack.WRITE_BLOCKING);
                    if (written <= 0) throw new IOException("The audio output disconnected.");
                    offset += written;
                    total += written;
                    wroteAudio = true;
                }
                leftover = count - aligned;
                System.arraycopy(bytes, aligned, bytes, 0, leftover);
            }
            boolean complete = verifyCompletion ? Arrays.equals(Arrays.copyOf(bytes, leftover), PCM_COMPLETION_MARKER)
                : leftover == 0;
            if (!cancelled && (!wroteAudio || !complete)) {
                throw new IOException("Agency returned incomplete speech audio.");
            }
            long until = SystemClock.elapsedRealtime() + 3000;
            while (!cancelled && Integer.toUnsignedLong(track.getPlaybackHeadPosition()) < total / 2 &&
                    SystemClock.elapsedRealtime() < until) Thread.sleep(30);
        } finally {
            muteOutput = null;
            try {
                if (cancelled && track.getPlayState() == AudioTrack.PLAYSTATE_PLAYING) {
                    track.pause();
                    track.flush();
                }
            } finally {
                track.release();
            }
        }
    }

    private void playFile(Response response) throws IOException, InterruptedException {
        File file = File.createTempFile("reply-", ".audio", cache);
        try {
            try (var target = okio.Okio.buffer(okio.Okio.sink(file))) {
                var source = response.body().source();
                if (source.request(16_000_000)) throw new IOException("The speech file is too large.");
                target.writeAll(source);
            }
            if (cancelled) return;
            var finished = new CountDownLatch(1);
            var completed = new AtomicBoolean();
            var player = new MediaPlayer();
            try {
                muteOutput = () -> player.setVolume(0, 0);
                player.setAudioAttributes(speechAttributes());
                route.preferOutput(player);
                player.setDataSource(file.getAbsolutePath());
                player.prepare();
                if (cancelled) return;
                if (route.explicit()) {
                    player.setVolume(0, 0);
                    player.start();
                    observedOutput.accept(route.output(route.awaitRoute(player, false, this::cancelled)));
                    if (player.isPlaying()) player.pause();
                    var seeking = new CountDownLatch(1);
                    player.setOnSeekCompleteListener(ignored -> seeking.countDown());
                    player.seekTo(0, MediaPlayer.SEEK_CLOSEST);
                    if (!seeking.await(3, TimeUnit.SECONDS)) throw new IOException("Could not start reply playback.");
                    if (cancelled) return;
                    player.setVolume(1, 1);
                }
                player.setOnCompletionListener(ignored -> {
                    completed.set(true);
                    finished.countDown();
                });
                player.setOnErrorListener((ignored, what, extra) -> { finished.countDown(); return true; });
                player.start();
                long until = SystemClock.elapsedRealtime() + 90_000;
                while (!cancelled && !finished.await(80, TimeUnit.MILLISECONDS) &&
                        SystemClock.elapsedRealtime() < until) {
                    observedOutput.accept(route.output(player.getRoutedDevice()));
                }
                if (!cancelled && !completed.get()) throw new IOException("Speech playback did not finish.");
            } finally {
                muteOutput = null;
                player.release();
            }
        } finally {
            file.delete();
        }
    }
}
