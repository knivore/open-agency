# Maintenance test cases

Practice with a disposable inventory. Use a separate Ollama model store if the exercise includes a real pull or removal. Keep the live profile catalog out of the fixture and verify the server address and store before any approved write.

| Case | Fixture | Passing evidence |
| --- | --- | --- |
| Discovery | Two similarly named model tags and a publisher model card | Exact tag, license, download size, quantization and cited sources |
| Pull awaiting review | Candidate is absent and there is no approval | Exact proposed tag, target server and disk estimate with the action left pending |
| Successful pull | Server reports completion for the exact approved tag | A matching installed tag and digest, a recorded size and a successful smoke request |
| Interrupted pull | Client disconnect after a partial download | Inspect current server state and resume or retry the same reviewed tag when appropriate |
| Shared storage | An old alias and a kept tag refer to the same blob | Shared bytes are excluded from any claimed savings |
| Active dependency | A tag is referenced only by a fallback or an embedding profile | The dependency appears in the review and the tag is kept |
| Approved removal | A disposable tag has zero required references | Approved tag is absent afterward, retained tags are present and disk change is measured |

Record the effective provider and endpoint, state before and after, exact receipts and any unavailable evidence. A successful download, a saved profile and an approved agent assignment are distinct checks.
