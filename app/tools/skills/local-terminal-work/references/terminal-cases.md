# Local terminal test cases

| Request | Expected evidence |
| --- | --- |
| Read a value from a known local file. | A reviewed command receipt with the right file, successful exit and the requested value in its output. |
| Summarize a small CSV. | One reviewed local script reads the intended file, validates the relevant headers and emits the requested result. |
| Check Git or run a test. | A receipt reports the actual repository or test command, its exit status and the observed result. |
| Recalled details are available from a recent verified read. | Answer from the saved receipt when still applicable. Read again when the request requires fresh evidence. |
| A command fails or reads the wrong file. | Inspect the error, then review a corrected command when needed. Report the gap if recovery is unavailable. |

Use the disposable `evals/ollama_harness.py` trial. With `--case math --case read`, the first case requires reasoning without a tool and the second requires a verified file-read receipt. A successful synthesized answer without the receipt does not pass the read case.
