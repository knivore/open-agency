---
name: evaluate-model-routing
description: Test a fast model, daily model and reasoning model for the main agent before changing model routing.
---

Identify the saved profiles for the fast model, daily model, reasoning candidate and fallback. Use the local model benchmark for matched comparisons. Test the fast model on greetings, simple arithmetic and short factual replies. Test the daily model on voice and reviewed tool tasks. Use longer multi-step tasks with reference answers for the reasoning candidate.

Score an easily misrouted request alongside each category, such as a short request that requires reading a file. A route passes only if the selected model can use the required capabilities and produce the expected answer. Measure any routing overhead and exercise fallback with a forced transient failure in the fixture. Verify the actual model used from its receipt.

Record which model qualifies for each job, with observed latency and failure cases. Start with a proposed routing rule and a rollback profile. Apply any routing change through the existing review path.

Use the [routing test cases](references/routing-cases.md) for the first pass.
