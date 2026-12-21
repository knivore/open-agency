package org.openagency.voice;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.NotificationManager;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.media.AudioDeviceInfo;
import android.media.AudioManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.text.InputType;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.core.content.FileProvider;

import java.io.File;
import java.util.Objects;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final int CAMERA_PHOTO = 3;
    private static final int CHOOSE_PHOTO = 4;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final ExecutorService pairing = Executors.newSingleThreadExecutor();
    private EditText server;
    private EditText code;
    private TextView activityStatus;
    private TextView request;
    private TextView response;
    private TextView routedMic;
    private TextView routedSpeaker;
    private Button pair;
    private Button arm;
    private Button listenNow;
    private Button mute;
    private Button replay;
    private Button spell;
    private Button audioDevice;
    private Button photoButton;
    private Button forget;
    private String pairingStatus = "";
    private boolean pairingInProgress;
    private AudioDeviceInfo chosenAudio;
    private boolean cameraPending;
    private boolean preparingPhoto;
    private final Runnable update = new Runnable() {
        @Override public void run() {
            refresh();
            handler.postDelayed(this, 300);
        }
    };

    static SharedPreferences credentials(android.content.Context context) {
        return context.getSharedPreferences("paired_voice", MODE_PRIVATE);
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        cameraPending = state != null && state.getBoolean("camera_pending");
        if (!cameraPending) cameraFile().delete();
        var scroll = new ScrollView(this);
        scroll.setFitsSystemWindows(true);
        var form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        int padding = Math.round(24 * getResources().getDisplayMetrics().density);
        form.setPadding(padding, padding, padding, padding);
        scroll.addView(form);
        setContentView(scroll);

        addText(form, "Open Agency Voice", 26);
        server = new EditText(this);
        server.setHint("Private HTTPS address");
        server.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        server.setSingleLine();
        server.setText(credentials(this).getString("server", ""));
        form.addView(server);
        code = new EditText(this);
        code.setHint("One-time pairing code");
        code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        code.setSingleLine();
        code.setSaveEnabled(false);
        form.addView(code);
        pair = addButton(form, "Pair device", this::pair);
        audioDevice = addButton(form, "", this::chooseAudio);
        photoButton = addButton(form, "Attach photo", this::choosePhoto);
        arm = addButton(form, "Enable hands-free", this::arm);
        listenNow = addButton(form, "Listen now", () ->
            startService(new Intent(this, VoiceService.class).setAction(VoiceService.LISTEN_NOW)));
        mute = addButton(form, "Mute microphone", () -> stopService(new Intent(this, VoiceService.class)));
        replay = addButton(form, "", () ->
            startService(new Intent(this, VoiceService.class).setAction(VoiceService.REPLAY)));
        spell = addButton(form, "Spell reply", () ->
            startService(new Intent(this, VoiceService.class).setAction(VoiceService.SPELL)
                .putExtra("message", (String) spell.getTag())));
        forget = addButton(form, "Forget device", () -> {
            stopService(new Intent(this, VoiceService.class));
            var settings = credentials(this);
            synchronized (settings) {
                settings.edit().clear().apply();
            }
            VoiceService.transcript = "";
            VoiceService.reply = "";
            VoiceService.attachPhoto(null);
            pairingStatus = "Pair with a new code from Assistant.";
            refresh();
        });
        activityStatus = addText(form, "", 17);
        activityStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        routedMic = addText(form, "", 15);
        routedSpeaker = addText(form, "", 15);
        request = addText(form, "", 17);
        response = addText(form, "", 19);
        refresh();
    }

    private TextView addText(LinearLayout form, String text, int size) {
        var view = new TextView(this);
        view.setTextSize(size);
        view.setText(text);
        form.addView(view);
        return view;
    }

    private Button addButton(LinearLayout form, String label, Runnable action) {
        var button = new Button(this);
        button.setText(label);
        button.setOnClickListener(view -> action.run());
        form.addView(button);
        return button;
    }

    private void refresh() {
        boolean paired = credentials(this).contains("token");
        pair.setVisibility(paired ? View.GONE : View.VISIBLE);
        pair.setEnabled(!pairingInProgress);
        code.setVisibility(paired ? View.GONE : View.VISIBLE);
        server.setEnabled(!paired && !pairingInProgress);
        forget.setVisibility(paired ? View.VISIBLE : View.GONE);
        arm.setVisibility(paired && !VoiceService.running ? View.VISIBLE : View.GONE);
        listenNow.setVisibility(paired && VoiceService.running && VoiceService.listenNowAvailable ? View.VISIBLE : View.GONE);
        mute.setVisibility(VoiceService.running ? View.VISIBLE : View.GONE);
        audioDevice.setVisibility(paired && !VoiceService.running && Build.VERSION.SDK_INT >= 31 ? View.VISIBLE : View.GONE);
        String selectedAudio = "Audio device · " +
            (chosenAudio == null ? "System default" : VoiceAudioRoute.label(chosenAudio));
        if (!selectedAudio.contentEquals(audioDevice.getText())) audioDevice.setText(selectedAudio);
        photoButton.setVisibility(paired ? View.VISIBLE : View.GONE);
        photoButton.setEnabled(!preparingPhoto);
        String photoAction = VoiceService.photoAttached() ? "Remove photo for next wake" : "Attach photo";
        if (!photoAction.contentEquals(photoButton.getText())) photoButton.setText(photoAction);
        showRoute(routedMic, "Microphone", VoiceService.microphoneRoute);
        showRoute(routedSpeaker, "Last reply output", VoiceService.replyRoute);
        String playback = VoiceService.replayLabel;
        replay.setVisibility(paired && VoiceService.running && !playback.isEmpty() ? View.VISIBLE : View.GONE);
        if (!playback.contentEquals(replay.getText())) replay.setText(playback);
        String messageId = VoiceService.spellableReplyId;
        String target = VoiceService.spellTarget;
        String spellLabel = messageId == null || target.isEmpty() ? "Spell reply" : "Spell " + target;
        if (!spellLabel.contentEquals(spell.getText())) spell.setText(spellLabel);
        spell.setTag(messageId);
        spell.setVisibility(paired && VoiceService.running && messageId != null ? View.VISIBLE : View.GONE);
        String status = !pairingStatus.isEmpty() ? pairingStatus : VoiceService.status;
        if (!status.contentEquals(activityStatus.getText())) activityStatus.setText(status);
        String transcript = paired ? VoiceService.transcript : "";
        String reply = paired ? VoiceService.reply : "";
        if (!transcript.contentEquals(request.getText())) request.setText(transcript);
        if (!reply.contentEquals(response.getText())) response.setText(reply);
    }

    private void showRoute(TextView view, String label, String device) {
        boolean visible = VoiceService.running && !device.isEmpty();
        view.setVisibility(visible ? View.VISIBLE : View.GONE);
        String text = visible ? label + " · " + device : "";
        if (!text.contentEquals(view.getText())) view.setText(text);
    }

    private void chooseAudio() {
        var devices = VoiceAudioRoute.choices(getSystemService(AudioManager.class));
        var labels = new String[devices.size() + 1];
        labels[0] = "System default";
        int selected = 0;
        for (int index = 0; index < devices.size(); index++) {
            AudioDeviceInfo device = devices.get(index);
            labels[index + 1] = VoiceAudioRoute.label(device);
            if (chosenAudio != null && device.getId() == chosenAudio.getId()) selected = index + 1;
        }
        new AlertDialog.Builder(this).setTitle("Audio device").setSingleChoiceItems(labels, selected, (dialog, index) -> {
            chosenAudio = index == 0 ? null : devices.get(index - 1);
            dialog.dismiss();
            refresh();
        }).setNegativeButton("Cancel", null).show();
    }

    private void choosePhoto() {
        if (VoiceService.photoAttached()) {
            VoiceService.attachPhoto(null);
            refresh();
            return;
        }
        new AlertDialog.Builder(this).setTitle("Attach a photo")
            .setItems(new String[]{"Take photo", "Choose photo"}, (dialog, index) -> {
                try {
                    if (index == 0) capturePhoto();
                    else startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT)
                        .addCategory(Intent.CATEGORY_OPENABLE).setType("image/*"), CHOOSE_PHOTO);
                } catch (ActivityNotFoundException | SecurityException error) {
                    cameraPending = false;
                    cameraFile().delete();
                    showPhotoError("Android could not open a camera or photo picker.");
                }
            }).setNegativeButton("Cancel", null).show();
    }

    private File cameraFile() { return new File(getCacheDir(), "voice-photo/camera.jpg"); }

    private Uri cameraUri() {
        return FileProvider.getUriForFile(this, getPackageName() + ".voicePhoto", cameraFile());
    }

    private void capturePhoto() {
        File target = cameraFile();
        File directory = target.getParentFile();
        if (directory == null || (!directory.isDirectory() && !directory.mkdirs())) {
            showPhotoError("Could not open a private file for the camera.");
            return;
        }
        target.delete();
        Uri uri = cameraUri();
        var camera = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, uri);
        camera.setClipData(ClipData.newRawUri("Photo", uri));
        camera.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        cameraPending = true;
        startActivityForResult(camera, CAMERA_PHOTO);
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putBoolean("camera_pending", cameraPending);
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != CAMERA_PHOTO && requestCode != CHOOSE_PHOTO) return;
        boolean camera = requestCode == CAMERA_PHOTO;
        Uri uri = camera ? cameraUri() : data == null ? null : data.getData();
        if (camera) revokeUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        String token = credentials(this).getString("token", null);
        if (resultCode != RESULT_OK || token == null) {
            if (camera) cameraFile().delete();
            cameraPending = false;
            return;
        }
        preparingPhoto = true;
        refresh();
        pairing.execute(() -> {
            try {
                VoicePhoto prepared = VoicePhoto.read(getContentResolver(), uri);
                runOnUiThread(() -> {
                    if (!isDestroyed()) previewPhoto(prepared, token);
                });
            } catch (Exception error) {
                runOnUiThread(() -> {
                    if (!isDestroyed()) showPhotoError("Could not prepare this photo. Choose a readable image.");
                });
            } finally {
                if (camera) cameraFile().delete();
                runOnUiThread(() -> {
                    cameraPending = false;
                    preparingPhoto = false;
                    if (!isDestroyed()) refresh();
                });
            }
        });
    }

    private void previewPhoto(VoicePhoto photo, String token) {
        var preview = new ImageView(this);
        preview.setContentDescription("Photo preview");
        preview.setAdjustViewBounds(true);
        preview.setMaxHeight(Math.round(320 * getResources().getDisplayMetrics().density));
        preview.setImageBitmap(photo.preview);
        new AlertDialog.Builder(this).setTitle("Use photo for the next wake?").setView(preview)
            .setPositiveButton("Use photo", (dialog, which) -> {
                if (Objects.equals(token, credentials(this).getString("token", null))) {
                    VoiceService.attachPhoto(photo.jpeg);
                    refresh();
                }
            }).setNegativeButton("Cancel", null).show();
    }

    private void showPhotoError(String message) {
        new AlertDialog.Builder(this).setMessage(message).setPositiveButton("OK", null).show();
    }

    private void pair() {
        String address = server.getText().toString();
        String invite = code.getText().toString().trim();
        if (invite.isEmpty()) return;
        pairingInProgress = true;
        pairingStatus = "Pairing device";
        refresh();
        pairing.execute(() -> {
            String result;
            try {
                var receipt = AgencyClient.pair(address, invite);
                var settings = credentials(this);
                synchronized (settings) {
                    settings.edit().remove(VoiceTurnStore.KEY)
                        .putString("server", AgencyClient.origin(address).toString())
                        .putString("conversation", receipt.getString("conversation_id"))
                        .putString("token", receipt.getString("token")).apply();
                }
                VoiceService.transcript = "";
                VoiceService.reply = "";
                VoiceService.attachPhoto(null);
                result = "Paired. Enable hands-free to listen for “Hey JARVIS”.";
            } catch (AgencyClient.Rejected | IllegalArgumentException error) {
                result = error.getMessage();
            } catch (Exception error) {
                result = "Could not reach the Agency server over HTTPS.";
            }
            String message = result;
            runOnUiThread(() -> {
                if (isDestroyed()) return;
                pairingInProgress = false;
                pairingStatus = message;
                code.setText("");
                refresh();
            });
        });
    }

    private void arm() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 1);
            return;
        }
        if (Build.VERSION.SDK_INT >= 33 &&
                checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 2);
            return;
        }
        if (!getSystemService(NotificationManager.class).areNotificationsEnabled()) {
            pairingStatus = "Enable Open Agency Voice notifications to keep the microphone controls visible.";
            refresh();
            return;
        }
        pairingStatus = "";
        var intent = new Intent(this, VoiceService.class);
        VoiceAudioRoute.choose(intent, chosenAudio);
        startForegroundService(intent);
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] grants) {
        super.onRequestPermissionsResult(code, permissions, grants);
        if (grants.length > 0 && grants[0] == PackageManager.PERMISSION_GRANTED) arm();
        else {
            pairingStatus = "Microphone and notification permissions are needed for hands-free listening.";
            refresh();
        }
    }

    @Override protected void onStart() {
        super.onStart();
        handler.post(update);
    }

    @Override protected void onStop() {
        handler.removeCallbacks(update);
        super.onStop();
    }

    @Override protected void onDestroy() {
        pairing.shutdownNow();
        super.onDestroy();
    }
}
