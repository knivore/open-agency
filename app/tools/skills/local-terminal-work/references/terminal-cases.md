# Local terminal test cases

## Test runs and Git checks

The receipt for a test command or Git check must show the actual command, its exit status and the observed result.

## Local file reads

Verify the reviewed command receipt names the intended file, shows a successful exit and contains the requested value in the output.
Reuse a recent verified receipt while it still applies. Read again when the request requires fresh evidence.

## CSV summaries

Use one reviewed local script to read the intended CSV, validate the relevant column headers and emit the requested result.

## Recovery

If a command fails or reads the wrong file, inspect the error and review a corrected command when needed. Report the gap if recovery is unavailable.

## Disposable trial

Use the disposable `evals/ollama_harness.py` trial. With `--case math --case read`, the first case requires reasoning without a tool and the second requires a verified file-read receipt. A successful synthesized answer without the receipt does not pass the read case.
