# Test tiers

Run the following from the repository root with the project Python environment active. The selector uses only the standard library. The tests use the normal project dependencies.

| When | Command | Coverage |
| --- | --- | --- |
| Editing | `python scripts/test_tiers.py dev` | Closest test modules for each changed Python file |
| Before committing | `python scripts/test_tiers.py commit` | All reachable tests plus approval, authentication and tool-contract regressions |
| Before merging | `make test` or `python scripts/test_tiers.py full` | Full unittest discovery for pull requests, the merge queue and pushes to main |
| Overnight | `python scripts/test_tiers.py nightly` | Deterministic eval fixtures with no result-file writes |
| Maintenance | `python scripts/test_tiers.py audit` | Candidate test bodies with the same structure, reported for review |

The equivalent Make targets are `test-dev`, `test-commit`, `test-nightly` and `test-audit`. Pass options with `TEST_ARGS`.

Full discovery and the audit cover `tests/`, and the shipped note evidence example. Add any new independent test package to `TEST_ROOTS` in `scripts/test_tiers.py`. The runner does not automatically execute tests belonging to new locally generated tools.

## Inspect a selection

```sh
python scripts/test_tiers.py dev --list
python scripts/test_tiers.py commit --base origin/main --list
```

The default diff includes staged, unstaged and untracked non-ignored files. A base adds committed changes since the merge base. Each changed file must have an impact path. Shared configuration, missing refs, removals, unmapped files or a broken import scan trigger full discovery. An empty development diff prints a no-op. Commit checks still include the critical set. Local runs use working-tree contents, including unstaged edits. CI tests the checked-out revision.

The reverse index follows static imports, relative imports and re-exports. For each edited file, development stops at the nearest layer with tests. Commit mode walks the whole graph. Dynamic dispatch, fixtures and plugin wiring can escape static analysis. Keep full discovery as the merge check. Inspect its status in GitHub before merging.

To enable the local commit check, use `git config --local core.hooksPath .githooks` only in a clone with no existing hook manager. Otherwise call `python scripts/test_tiers.py commit` from the existing hook. No setup script changes Git settings.

## Scheduled work

GitHub runs the offline suite nightly at 18:27 UTC. The Monday UTC job lists duplicate candidates in the job summary. A manual Evals run also includes the audit. Review setup, assertions and isolation before combining any cases. Similar inputs can exercise separate risks.

For a real model benchmark use a disposable environment with installed project dependencies, a dedicated local Ollama instance and an installed local model. Run `python scripts/test_tiers.py nightly --model MODEL_TAG`. It compares ordinary, voluntary and requested Code Mode against the same synthetic workflow. Inspect per-mode JSON measurements and correctness before accepting a model change. The scheduled job is opt-in through the `TEST_OLLAMA_MODEL` repository variable and a dedicated self-hosted runner labelled `agency-test`. No models are downloaded or switched by the selector. Keep the runner isolated from live credentials and data.
