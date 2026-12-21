# Benchmark test protocol

Use the repository's `evals/ollama_harness.py` from a disposable backend. The harness covers a short answer, arithmetic, code, verbatim output, a reviewed file read, catalog lookup, memory lookup and a multi-turn file result. Approved reads refer to synthetic files in the harness directory.

Use the same `candidate` arm for every model when comparing models on the same Agency code. Match `--context`, `--max-tokens`, and thinking mode. Capture separate JSONL files with the model tag and time in their filenames. Use `--repeat` to repeat the same case set in fresh chats. Keep the exact settings and any missing case IDs with the files.

Use the current assigned profile as the baseline. Pass each exact installed tag with `--model`, including the baseline. Choose settings that every candidate supports and record any differences. For a quick local smoke check, use `--case math` and `--case read`. Repeat a full comparison with `--repeat 3` and use `--require-pass` when a failed case should return a failure exit code. Review the case pass rate and timing spread before comparing medians. Measure load time separately from warm turn time. A resident load probe does not establish cold-start time.

For voice, run a separate paired-voice check using the same transcription model, TTS voice, input recording, model options and output settings. Warm the speech recognizer in both arms or alternate the order. Save the transcript and audio, score the content of the spoken answer, and measure latency from capture commit to first playable audio. Time approval wait separately. Independently review any mismatch on a short phrase or proper noun.

Inject a transient timeout in the isolated test context for each fallback check. Verify which model actually produced the fallback response and whether any pending or completed tool action was repeated. Record this separately from the primary model’s score. Save the incumbent profile ID, candidate profile ID and the change approval receipt before any production assignment.
