# Android voice companion

The Android companion pairs with an existing Assistant conversation over private HTTPS. **Enable hands-free**
starts Android's foreground microphone service and keeps its notification visible when the screen is off.
The phone detects “Hey JARVIS” locally. This Android wake phrase stays the same when you choose a different main agent name in Setup. After the wake phrase, the companion streams the request to the
same Main Agent used by Assistant and plays its spoken reply. You can ask a follow-up for a short period
after the reply without saying the wake phrase again. Saying “Hey JARVIS” during that window also works.
The phone listens for the wake phrase locally before sending the start of a possible follow-up.
The companion plays a short cue when it accepts the wake phrase. After opening the microphone, it asks
Agency to prepare the local model for the paired conversation. The preparation request carries no audio.
During a reply, a wake hit leaves playback running. The app sends the words after the cue and tells
a compatible server when the request window was opened explicitly. The local model can accept a
change of topic and ignore speech addressed to someone else. Ordinary follow-ups omit that hint.
If the phrase is missed, tap **Listen now** in the app or its active microphone notification. Speak
when you hear the cue or see **Listening for your request**. The capture window closes if you stay silent.

When an accepted request is still running, the app speaks one short acknowledgment. A ready answer or
approval prompt takes priority. If you re-enable hands-free to recover a pending request, the app resumes
monitoring it and exposes its playback controls.

## Build

Use JDK 17, Gradle 8.10.2, and Android SDK platform 35 with Build Tools 35.0.0. Set `ANDROID_HOME` to
the SDK path. From the repository root, run:

```sh
gradle -p mobile/android assembleDebug lintDebug
apksigner verify --verbose mobile/android/app/build/outputs/apk/debug/app-debug.apk
adb install -r mobile/android/app/build/outputs/apk/debug/app-debug.apk
```

The APK runs on Android 9 or later. Find `apksigner` in the SDK's Build Tools directory.
[Android APK signature verification](https://developer.android.com/tools/apksigner)

## Pair and use

1. Set up the companion HTTPS listener with a certificate the phone trusts. Install the local wake assets
   on the backend. [Private HTTPS and wake setup](../../docs/runbook.md#connect-a-phone-to-the-companion-over-private-https)
2. Have the conversation owner issue an invitation through the authenticated
   `POST /conversations/{conversation_id}/voice/pairing` endpoint. In **Open Agency Voice**, enter the listener
   address and invitation code. The app stores the conversation-bound token on the phone and excludes it from backup and transfer.
3. With the app visible, tap **Enable hands-free** and grant microphone and notification permissions.
   Wait for **Listening for “Hey JARVIS”**, say the wake phrase, then speak the request. Review tool
   approvals in Assistant. You can say “Hey JARVIS” again while a request is running or a reply is
   playing, then say “Stop” to cancel or “Stop and read the schedule instead” to correct the request.
   Review the replacement command separately in Assistant.
4. Use **Mute microphone** in the notification or app to end the microphone session. **Stop request** in the
   notification targets the accepted request. **Forget device** removes the local credential. Revoke it in
   Assistant to end access from the server.

If Android cannot confirm a recording, select **Retry recording** in the app or its notification
after the connection returns. The app submits the same recording ID, audio, and any attached photo.
The server may already have accepted the request. Retrying recovers that turn and its review or
reply. The clip stays in memory until it is confirmed, a new recording begins, or you mute or exit
the service. If you leave the service, check Assistant for any request the server already accepted.

The app saves accepted turn IDs and event cursors on the phone. A brief connection loss keeps the hands-free
session running and reconnects to the same turn. After force-closing the app or muting it, open the app and
enable hands-free again to recover the pending review or most recent reply. Tap **Play approval request**
or **Play reply** to hear the recovered result. **Forget device** clears the saved turn state along with the
pairing.

If reply audio fails, the companion keeps the saved answer visible. Use **Play reply** to retry its audio in
the same conversation. **Play approval request** retries audio for a review that is still pending.
For short replies made up of English words, use **Spell reply** to hear each letter with a phonetic
cue. For a longer sentence such as “The pickup location is Garden Room,” the button reads
**Spell Garden Room**. Check the button label before tapping it. Agency offers an excerpt for
a single two- or three-word name at the end of a simple statement, up to 24 letters and spaces.
**Play reply** reads the original words again. Neither button repeats the task. For other
answers, you can ask the assistant to spell the part you need.

## Route voice through a headset or glasses

Connect the device in Android's Bluetooth settings. On Android 12 or later, use **Audio device** before
enabling hands-free and select the connected device. The chooser lists devices Android offers for communication.
Bluetooth glasses need to expose a communication audio route to use their microphone. **System default** follows
Android's usual microphone and media routing. [Android audio routing guide](https://developer.android.com/develop/connectivity/bluetooth/ble-audio/audio-manager)

While listening, **Microphone** shows the actual input. **Last reply output** shows where Android played the
latest audio. The app ends the local mic and playback session if Android drops the selected route. Accepted
work stays in Assistant. To change routes, mute the companion, choose a device, and enable hands-free again.

Pre-wake samples are processed in memory on the phone. The companion loads the three pinned ONNX models
from the same Agency origin used for pairing. Wake detection continues during pending work and speech.
The wake phrase opens a listening window while the current reply keeps playing. The updated
backend checks overlapping speech before accepting a request. Side talk leaves playback alone.
An answer or approval for the same request can start while the microphone is still recording.
If the reply finishes immediately after the wake, the app still checks that clip against it.
If the first result takes time, the app acknowledges the request. After another 12 seconds
of silence it can play one waiting message. A review, result or Stop cancels that reminder.
Asking to pause silences the speaker. A spoken Stop during active work targets the selected request.
Update the backend and app together for this behavior. Earlier results are saved in Assistant.
The app uses Android echo cancellation when the input route supports it. Physical lock-screen behavior and
the audio routes exposed by the owner's Bluetooth glasses still require acceptance testing.

[Android microphone service documentation](https://developer.android.com/develop/background-work/services/fgs/service-types#microphone) ·
[Android echo cancellation](https://developer.android.com/reference/android/media/audiofx/AcousticEchoCanceler) ·
[Agency voice protocol](../../docs/frontend-api.md#companion-microphone-stream)

## Ask about a photo

Configure the Main Agent with a local Ollama profile that supports vision. Tap **Attach photo**, then
**Take photo** or **Choose photo**. Check the preview and tap **Use photo**. Say “Hey JARVIS” and ask about
the image. The companion keeps the photo ready in memory until the wake consumes it. Use **Remove photo
for next wake** or mute or forget the companion to clear it.

Agency saves the observation in the conversation. The captured image uses a private temporary file, and
the companion strips image metadata before sending it. A spoken Stop takes priority and discards the
attachment. This path supports one still photo per request. [Android camera and picker intents](https://developer.android.com/guide/components/intents-common#Camera)
