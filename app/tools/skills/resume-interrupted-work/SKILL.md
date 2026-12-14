---
name: resume-interrupted-work
description: Continue authorized work after an interruption using saved checkpoints and receipts.
---

Find the same goal, turn or execution. Read its current status, last verified checkpoint, durable results and approval state. Begin with the earliest unfinished step whose prerequisites and authorization are still valid.

Keep completed side effects and their receipts. If an action might have succeeded before the connection was lost, reconcile its actual state or use its established idempotency key before retrying. When a worker can recover the existing run, follow that run rather than launching a duplicate.

Honor Stop, pause and outstanding reviews. A restarted process cannot renew a revoked approval. If the evidence cannot distinguish a completed side effect from an unattempted one, report the exact uncertainty and resolve it before replay.

Use the [recovery cases](references/recovery-cases.md) to test this procedure.
