---
name: inspect-project-sources
description: Discover and read a local repository or folder, or inspect a hosted Git source through a granted reader.
---

Tool assignment and access to a folder or provider account are separate. Use only authorized sources.

## Local repositories and folders

When `agency.repo.inspect` is granted, use `action: list` if the local repository or path is uncertain. Use an observed alias or path, then narrow the inspection with `query`, `focus_paths`, and excerpt offsets. Set a subfolder only under a listed read root that includes subfolders. In a Coding session, use the reviewed terminal for the session worktree and its uncommitted changes.

## Hosted repositories and revisions

For hosted sources, use an equipped browser reader for a public HTTPS page or an equipped provider connector for private access. For an agent with a reviewed public GitHub grant, use `agency.github.read` for that repository. Read the exact branch, tag, commit, or pull request the user selected. Cite the URL and observed revision. Report what you could open if access is limited.

## Grant another agent repository access

When the user asks another agent to inspect a source, check its assigned tools. Use the normal reviewed agent update to propose `add_tool_ids: ["agency.repo.inspect"]` for local work. For a named public GitHub repository, use `agency.agent.propose-update` with the recipient's `agent_id` and only `patch: {"grant_public_github_repository":"owner/repository"}`. Approval binds the shared reader to that exact repository for the owner and recipient.
