# Voice and Transcription

## Local Assistant and companions

For the self-hosted Main Agent, start with the [local voice setup](runbook.md#enable-local-voice-in-assistant).
Select an installed Ollama profile, grant microphone access and enable voice in Assistant.
Use the [pairing guide](runbook.md#enable-hands-free-voice-on-the-paired-companion) for a second device.
The local speech path works without an OpenAI key. Check the model profile and its fallback
targets separately if all inference must stay local.

| Step | What to check |
| --- | --- |
| Capture | Send a recording as the multipart `audio` field to `POST /conversations/{id}/messages/audio`. A live client connects to `/conversations/{id}/voice/input` over WebSocket, waits for `ready`, sends mono 16 kHz signed 16-bit PCM and commits the recording. |
| Transcription | Look for the accepted user message and check the transcript. Faster Whisper uses `AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR`. A native Windows backend can use Windows speech when the directory is unset. |
| Work | Follow the accepted turn. A pending command needs a decision. A Stop or correction can cancel the pending work. Use the same recording UUID on a network retry and a fresh UUID for new speech. |
| Playback | Request `GET /conversations/{id}/messages/{message_id}/speech` for the saved assistant reply. Use `format=pcm&verify_completion=true` for streaming or the default file response for replay. Piper uses `AGENCY_LOCAL_PIPER_MODEL` and `AGENCY_LOCAL_PIPER_EXECUTABLE`. |

If the microphone animation moves but the assistant stays silent, check these steps in order.
No accepted message points to capture, connection or recognition. A correct transcript with no
reply calls for checking the pending approval and model logs. If the text reply is present,
try replaying it and check whether the speech endpoint returned audio and the device allowed
playback. An acknowledgment can arrive while the model is busy. It confirms receipt only.
See the [paired voice trials](../evals/README.md) for repeatable backend checks.

## Optional OpenAI transcription

The following interfaces send audio to OpenAI when selected.

- `agency.audio.transcribe` is a built-in agent tool for recorded audio files, voice-note chunks, or base64 audio
  payloads. It calls OpenAI speech-to-text and returns normalized text plus optional verbose metadata.
- `POST /speech/realtime/transcription-session` creates an OpenAI Realtime transcription client secret for a
  transcription session. Clients using this provider submit completed transcript turns to the conversation API.

### OpenAI configuration

Set these environment variables on the backend:

```env
OPENAI_API_KEY=sk-...
OPENAI_API_BASE_URL=https://api.openai.com/v1
OPENAI_AUDIO_TRANSCRIPTION_MODEL=whisper-1
OPENAI_REALTIME_TRANSCRIPTION_MODEL=whisper-1
```

`whisper-1` is the default for the requested Whisper path. OpenAI also supports newer transcription models such as
`gpt-4o-mini-transcribe` and `gpt-4o-transcribe`; those can be selected through the model inputs or environment
defaults.

### Recorded Audio Tool

Example tool input:

```json
{
  "audio_base64": "BASE64_AUDIO_BYTES",
  "filename": "voice.webm",
  "language": "en",
  "response_format": "json"
}
```

Exactly one of `file_path` or `audio_base64` is required.

### Realtime Flow

1. The authenticated frontend calls `POST /speech/realtime/transcription-session`.
2. The backend returns OpenAI's realtime client-secret payload, including an ephemeral `value` and the configured
   transcription session.
3. The frontend streams microphone audio to OpenAI Realtime using that ephemeral secret.
4. Completed transcript turns are submitted to Agency conversations as user messages.

For this optional flow, keep raw microphone streaming in the browser-to-OpenAI Realtime channel.
The backend should mint short-lived sessions and keep the long-lived `OPENAI_API_KEY` server-side only.
