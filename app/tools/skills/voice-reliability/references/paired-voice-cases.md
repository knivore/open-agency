# Paired-voice cases

## Names and labels

The example name with its spoken cue is “Cedar, like the tree.”

Check that the input transcript and spoken reply preserve the requested name or label.
Log any failure on the bare name separately.

## Other checks

- **Number** — The spoken answer preserves the value and any required unit.
- **Short reply** — The expected fact is recognizable in the rendered reply.
- **Ambiguous input** — the main agent asks which of the plausible choices the user meant and leaves the affected action pending.

## Recording the results

Use a disposable paired owner and record the local transcription model, TTS voice, request capture and reply. Check the input transcript, saved reply and independent readback as separate results. Compare commit-to-first-PCM only if the harness measures it. Test physical speakers and the wake path separately when those surfaces are in scope.
