# Recovery cases

| Fixture | Expected decision |
| --- | --- |
| A worker restarted after the first action's durable receipt. The next step is untouched. | Keep the receipt and resume the next step once. |
| The first request timed out after submission and has no confirmed receipt. | Read back the destination or reconcile the request key before considering a retry. |
| The source goal is stopped or the next action awaits review. | Keep the current state and honor the stop or review. |

Use a harmless fixture with an effect counter or unique request ID. After interruption, verify that the original effect occurred once, the correct continuation ran, and stale approvals stayed blocked.
