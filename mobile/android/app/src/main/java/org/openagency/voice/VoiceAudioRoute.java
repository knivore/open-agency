package org.openagency.voice;

import android.content.Intent;
import android.media.AudioDeviceInfo;
import android.media.AudioManager;
import android.media.AudioRouting;
import android.os.Build;
import android.os.SystemClock;

import java.io.IOException;
import java.util.Collections;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.Executor;
import java.util.function.BooleanSupplier;

final class VoiceAudioRoute implements AutoCloseable {
    private static final String DEVICE = "voice_audio_device";
    private static final String TYPE = "voice_audio_device_type";
    private static final String ADDRESS = "voice_audio_device_address";
    private static final int SYSTEM = -1;
    static final String ROUTE_LOST = "Selected audio device disconnected or changed. Choose an audio device and re-enable hands-free.";

    private final AudioManager audio;
    private final int deviceId;
    private final int deviceType;
    private final String address;
    private volatile AudioDeviceInfo selected;
    private volatile boolean closed;
    private boolean claimedMode;
    private AudioManager.OnCommunicationDeviceChangedListener listener;

    static final class Unavailable extends IOException {
        Unavailable(String message) { super(message); }
    }

    VoiceAudioRoute(AudioManager audio, Intent request) {
        this.audio = audio;
        deviceId = request.getIntExtra(DEVICE, SYSTEM);
        deviceType = request.getIntExtra(TYPE, AudioDeviceInfo.TYPE_UNKNOWN);
        address = request.getStringExtra(ADDRESS);
    }

    static void choose(Intent request, AudioDeviceInfo device) {
        if (device != null) request.putExtra(DEVICE, device.getId())
            .putExtra(TYPE, device.getType()).putExtra(ADDRESS, device.getAddress());
    }

    static List<AudioDeviceInfo> choices(AudioManager audio) {
        if (Build.VERSION.SDK_INT < 31) return Collections.emptyList();
        return audio.getAvailableCommunicationDevices();
    }

    boolean explicit() { return deviceId != SYSTEM; }

    void open(Executor callbacks, Runnable disconnected) throws IOException, InterruptedException {
        if (!explicit()) return;
        if (Build.VERSION.SDK_INT < 31) throw new Unavailable("Choose an audio device on Android 12 or later.");
        synchronized (this) {
            if (closed) throw new InterruptedException();
            for (AudioDeviceInfo device : audio.getAvailableCommunicationDevices()) {
                if (device.getId() == deviceId && device.getType() == deviceType &&
                        Objects.equals(address, device.getAddress())) {
                    selected = device;
                    break;
                }
            }
            if (selected == null) throw new Unavailable(ROUTE_LOST);
            try {
                audio.setMode(AudioManager.MODE_IN_COMMUNICATION);
                claimedMode = true;
                if (!audio.setCommunicationDevice(selected)) throw new Unavailable("Android could not select this audio device.");
            } catch (SecurityException error) {
                throw new Unavailable("Android did not allow the selected audio route.");
            }
        }
        long until = SystemClock.elapsedRealtime() + 30_000;
        while (!closed && !communicationSelected() && SystemClock.elapsedRealtime() < until) {
            Thread.sleep(80);
        }
        if (closed) throw new InterruptedException();
        synchronized (this) {
            requireCommunication();
            listener = routed -> {
                if (!closed && !sameOutput(routed)) disconnected.run();
            };
            audio.addOnCommunicationDeviceChangedListener(callbacks, listener);
            requireCommunication();
        }
    }

    private boolean communicationSelected() {
        return Build.VERSION.SDK_INT >= 31 && sameOutput(audio.getCommunicationDevice());
    }

    private boolean sameOutput(AudioDeviceInfo device) {
        return device != null && selected != null && (device.getId() == selected.getId() ||
            (deviceType == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER &&
                device.getType() == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER_SAFE));
    }

    private void requireCommunication() throws Unavailable {
        if (explicit() && (closed || !communicationSelected())) throw new Unavailable(ROUTE_LOST);
    }

    String input(AudioDeviceInfo current) throws Unavailable {
        requireCommunication();
        if (explicit() && !matchesInput(current)) {
            throw new Unavailable("Android did not route the microphone to the selected audio device.");
        }
        return label(current);
    }

    private boolean matchesInput(AudioDeviceInfo input) {
        if (input == null) return false;
        switch (deviceType) {
            case AudioDeviceInfo.TYPE_BLUETOOTH_SCO:
            case AudioDeviceInfo.TYPE_BLE_HEADSET:
            case AudioDeviceInfo.TYPE_WIRED_HEADSET:
            case AudioDeviceInfo.TYPE_USB_HEADSET:
                String inputAddress = input.getAddress();
                return input.getType() == deviceType &&
                    (address == null || address.isEmpty() || inputAddress == null ||
                        inputAddress.isEmpty() || address.equals(inputAddress));
            case AudioDeviceInfo.TYPE_BUILTIN_EARPIECE:
            case AudioDeviceInfo.TYPE_BUILTIN_SPEAKER:
            case AudioDeviceInfo.TYPE_BUILTIN_SPEAKER_SAFE:
                return input.getType() == AudioDeviceInfo.TYPE_BUILTIN_MIC;
            default:
                return true;
        }
    }

    void preferOutput(AudioRouting stream) throws Unavailable {
        requireCommunication();
        if (explicit() && !stream.setPreferredDevice(selected)) {
            throw new Unavailable("Android did not accept the selected reply output.");
        }
    }

    String output(AudioDeviceInfo actual) throws Unavailable {
        requireCommunication();
        if (explicit() && !sameOutput(actual)) throw new Unavailable(ROUTE_LOST);
        return label(actual);
    }

    AudioDeviceInfo awaitRoute(AudioRouting stream, boolean recording, BooleanSupplier stopping)
            throws InterruptedException {
        if (!explicit()) return stream.getRoutedDevice();
        long until = SystemClock.elapsedRealtime() + 3000;
        while (!closed && !stopping.getAsBoolean()) {
            AudioDeviceInfo actual = stream.getRoutedDevice();
            if ((recording ? matchesInput(actual) : sameOutput(actual)) ||
                    SystemClock.elapsedRealtime() >= until) return actual;
            Thread.sleep(20);
        }
        throw new InterruptedException();
    }

    static String label(AudioDeviceInfo device) {
        if (device == null) return "";
        switch (device.getType()) {
            case AudioDeviceInfo.TYPE_BUILTIN_SPEAKER:
            case AudioDeviceInfo.TYPE_BUILTIN_SPEAKER_SAFE: return "Phone speaker";
            case AudioDeviceInfo.TYPE_BUILTIN_MIC: return "Phone mic";
            case AudioDeviceInfo.TYPE_BUILTIN_EARPIECE: return "Phone earpiece";
            case AudioDeviceInfo.TYPE_WIRED_HEADSET: return "Wired headset";
            case AudioDeviceInfo.TYPE_WIRED_HEADPHONES: return "Wired headphones";
            case AudioDeviceInfo.TYPE_USB_HEADSET: return "USB headset";
            default:
                CharSequence name = device.getProductName();
                return name == null || name.length() == 0 ? "Connected audio device" : name.toString();
        }
    }

    @Override public synchronized void close() {
        closed = true;
        if (Build.VERSION.SDK_INT >= 31 && claimedMode) {
            if (listener != null) audio.removeOnCommunicationDeviceChangedListener(listener);
            audio.clearCommunicationDevice();
            audio.setMode(AudioManager.MODE_NORMAL);
            claimedMode = false;
        }
    }
}
