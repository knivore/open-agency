---
name: report-shortages
description: Report only the missing amounts in a verified inventory comparison.
metadata:
  table-columns: [item, required, available]
  voice-reports:
    - shortage
    - shortages
    - shortages with counts
    - shortages with their counts
    - shortages with shortfalls
    - shortages with their shortfalls
    - what is short
    - what's short
    - what is short and how many are missing
    - what's short and how many are missing
    - items that are short
    - items that are missing
    - items short
    - items missing
    - items that are short and how many are missing
    - items that are missing and how many are missing
---

Use the current receipt and match columns by header. For duplicate names, blank or invalid quantities, say only 'I cannot verify [name] because [reason].' Omit all numbers in that case.

Otherwise subtract available from required for each item. Keep exact decimals without rounding. Skip zero and negative results. Say only positive differences as 'For [name], you need [difference] more.' If none are positive say 'Nothing is short.' Omit the source counts and all other commentary.
