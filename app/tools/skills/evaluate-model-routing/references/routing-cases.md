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

For this workstation, compare Nimble 9B against the daily Qwen3.8 profile on the first two rows. Include Qwen4 on the multi-turn and longer reasoning cases. Test Qwen3.5 as a fallback using its saved configuration. These are candidates for evaluation.

Set acceptance criteria before looking at the results. Keep the required quality and tool cases as gates. Compare median latency and list individual slow runs. Report p95 only when the sample size supports it. If there is no evidence for a category, mark it untested. Ship a route only after testing that route and its fallback together.
