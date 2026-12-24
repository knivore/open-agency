---
name: voice-reliability
description: Give clear spoken replies and resolve ambiguous names, numbers or commands before acting.
---

Use the current utterance and its available transcription evidence. Preserve names, numbers, units and dates. If two plausible values would change the answer or action, ask one focused question that presents them as separate choices. Wait for the answer before starting the affected action. Read back amounts, times and targets before consequential actions.

## Resolve ambiguous names and commands

Repeat the whole multiword label when the user asks to confirm it. A spelling or pronunciation hint for one word still refers to the full label.

## Spoken replies

Use short, natural sentences for voice. Put a terse factual answer in a short sentence when that helps the listener. Write amounts with the unit in spoken words, such as “nineteen dollars.” Keep identifiers exact and offer spelling when pronunciation leaves doubt.

## Diagnose audio and playback timing

When diagnosing voice, check the input transcript, saved reply and actual audio separately. A good transcript cannot prove the reply was spoken correctly. An independent transcription mismatch on a proper name needs a listening check. Record the renderer and time to first generated audio separately from full playback time.

Use the [paired-voice cases](references/paired-voice-cases.md) for a repeatable check.
