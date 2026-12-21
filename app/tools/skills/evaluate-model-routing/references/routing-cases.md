# Routing test cases

| Case | Example | Passing evidence |
| --- | --- | --- |
| Short reply | Greet the user in one sentence | A relevant short reply and zero tool calls |
| Simple arithmetic | A shop starts with 17 units, discards 2 and sells three sets of 4. How many remain? | Answer 3 and zero tool calls |
| Short request that needs a tool | Read the room label from the fixture file | Correct approved read receipt and answer Cedar Room |
| Multi-turn evidence | Use a previous reviewed ledger result to answer a follow-up question | Correct saved evidence and zero redundant reads |
| Longer reasoning | Explain a decision using several supplied constraints and compute the expected final result | A correct result and an explanation grounded in all constraints |
| Voice | Ask a question whose answer naturally has several words | Correct transcript, reply audio and first-audio time |
| Fallback | Inject a timeout in the selected primary inside the disposable trial | Confirmed backup model, correct answer and zero duplicate tool effects |

Use the current assigned profile as the baseline for each row. Compare installed candidates that support the required inputs and tools. Assign roles from measured results. Use the saved fallback configuration for the timeout trial. If no fallback is configured, mark that row untested.

Set acceptance criteria before looking at the results. Keep the required quality and tool cases as gates. Compare median latency and list individual slow runs. Report p95 only when the sample size supports it. If there is no evidence for a category, mark it untested. Ship a route only after testing that route and its fallback together.
