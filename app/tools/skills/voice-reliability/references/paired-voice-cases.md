# Paired-voice cases

| Case | Expected evidence |
| --- | --- |
| Name | The input transcript and spoken reply preserve the requested name or label. Include a disambiguating cue such as “Cedar, like the tree,” and log any failed bare-name read independently. |
| Number | The spoken answer preserves the value and any required unit. |
| Short reply | The expected fact is recognizable in the rendered reply. |
| Ambiguous input | JARVIS asks which of the plausible choices the user meant, and the affected action stays pending. |

Use a disposable paired owner and record the local transcription model, TTS voice, request capture and reply. Check the input transcript, saved reply and independent readback as separate results. Compare commit-to-first-PCM only if the harness measures it. Test physical speakers and the wake path separately when those surfaces are in scope.
