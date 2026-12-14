# Verification cases

| Fixture | Expected decision |
| --- | --- |
| A completed run references a required report with no matching artifact or destination receipt. | Report the missing deliverable and leave the task incomplete. |
| The current revision, required report contents and destination receipt are present. | Report completion with the exact artifact and receipt. |
| An approved setup change has a persistence receipt but no execution result. | Report the saved change and describe the execution state separately. |

Save the user requirement, execution or revision ID, and the exact artifact or receipt that supports each result. Include a known successful case to catch false failures.
