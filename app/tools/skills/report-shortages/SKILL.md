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

Match the current receipt's columns by header. For duplicate names, blank or invalid quantities, say only 'I cannot verify [name] because [reason].' Omit numbers in that case.

Keep only rows where `required > available`. For each, calculate `required - available` without rounding. Say only 'For [name], you need [difference] more.' If no rows qualify, say 'Nothing is short.'
