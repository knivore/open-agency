---
name: local-coding-workflow
description: Inspect a local Git repository, plan or make a focused code change, and verify it with a diff and targeted tests.
---

Use the model in this conversation and the reviewed terminal. Inspect the requested repository with an explicit cwd. Start with Git status and read the code and tests relevant to the request. Once a reviewed command establishes the directory, use its project instructions. Establish the directory for a different part of the repository before relying on its local conventions.

For a plan or review, keep the working tree read-only. For an implementation request, preserve existing changes and prepare a narrow patch. On a dirty tree, read the affected files and their existing diffs before editing. Prefer a focused patch with a matching-context check, such as `git apply --check` followed by `git apply`. If the intended edit overlaps a user's changes and cannot be made safely, report the affected files and ask about that overlap.

Inspect the resulting diff and run the smallest test or build that exercises the change. Fix a failure in the same scope when the output points to your edit, then rerun the check. Report the changed files, actual test outcome, and any verification gaps. Wait for a separate user request before committing, pushing, or deploying.
