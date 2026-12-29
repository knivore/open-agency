---
name: benchmark-local-models
description: Compare installed models on the same hardware and repeatable main agent tasks before proposing a switch.
---

Use Find Agent Models to identify the current profile and exact candidate tags. Record the host, Ollama version, model digests and test settings. Run each model in a disposable Open Agency context with the same prompt, fixtures, context window, temperature, thinking mode and output limit. Run the models serially. Check for active inference before asking to reserve or restart a runner.

Score text correctness and reviewed tool receipts. Measure model load and warm reply latency separately. Use the same speech pipeline for a voice comparison and report first playable audio and spoken correctness. Use an injected transient failure to test fallback separately from speed. Report memory allocation and compute-layer offload separately.

Keep per-case results and disclose missing checks. Apply the user's pass criteria before proposing a switch. Include the current saved profile for rollback. An approved tool read in a fixture authorizes only that fixture.

For a reusable typed trial and follow-up checks, open the [test protocol](references/test-protocol.md).
