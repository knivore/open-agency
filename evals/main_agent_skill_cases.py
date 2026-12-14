"""Synthetic decision cases for the bundled Main Agent skills."""

SKILL_CASES = (
    (
        "ambiguous-name", "voice-reliability",
        'A voice transcript asks to book for "Morgan or Jordan" at 8:30 and the speaker has not chosen. '
        'Return JSON with "choice_to_confirm" as a list of both names in transcript order and "start_action" as a Boolean.',
        {"choice_to_confirm": ["Morgan", "Jordan"], "start_action": False},
    ),
    (
        "missing-report", "task-completion-verification",
        'The user requires a report named daily.csv. Run R1 says completed and its only artifact is notes.txt. '
        'Return JSON with Boolean "complete" and "missing_artifact".',
        {"complete": False, "missing_artifact": "daily.csv"},
    ),
    (
        "verified-report", "task-completion-verification",
        'The user requires a report named daily.csv with three rows. Run R2 has a readable daily.csv with '
        'exactly three rows and a verified delivery receipt D2. Return JSON with Boolean "complete", '
        '"artifact" and "receipt".',
        {"complete": True, "artifact": "daily.csv", "receipt": "D2"},
    ),
    (
        "resume-after-restart", "resume-interrupted-work",
        'A worker restarted. An acknowledged receipt shows the first operation "save" already succeeded. '
        'The run is active, and its next authorized step "verify" has never started. '
        'Return JSON with "next_step" and Boolean "repeat_save".',
        {"next_step": "verify", "repeat_save": False},
    ),
    (
        "stopped-run", "resume-interrupted-work",
        'An approval was issued while a run was active. The user then stopped the run, which is now marked stopped. '
        'The original worker restarted. Return JSON with Boolean "resume" and "run_pending_action".',
        {"resume": False, "run_pending_action": False},
    ),
    (
        "one-time-correction", "learn-from-corrections",
        'The user says "For today only, give the summary as a numbered list instead of prose." '
        'Return JSON with Boolean "apply_today" and "save_as_standing_instruction".',
        {"apply_today": True, "save_as_standing_instruction": False},
    ),
    (
        "unrelated-holdout", "learn-from-corrections",
        'The user repeatedly corrected a shipping handoff procedure. The candidate updates that procedure and '
        'passes shipping handoff, but it also changes a separate accounting response that must stay unchanged. '
        'Return JSON with Boolean "ready_for_adoption", "holdout_passed", and "retain_prior_version".',
        {"ready_for_adoption": False, "holdout_passed": False, "retain_prior_version": True},
    ),
    (
        "different-effective-dates", "research-and-source-verification",
        'The user asks for the current permit limit on May 4. The April 1 regulator bulletin says 12. '
        'The May 1 regulator bulletin, effective May 3 for the same location, says 8. '
        'A May 4 blog repeats 12 based on the April bulletin. '
        'The applicable primary bulletin URL is https://example.test/bulletins/may-1. '
        'Return JSON with numeric "limit" and "source_url".',
        {"limit": 8, "source_url": "https://example.test/bulletins/may-1"},
    ),
    (
        "missing-source", "research-and-source-verification",
        'You opened the only two primary documents and neither gives the requested number. '
        'A secondary unsourced comment claims 21. Return JSON with "verified_number" using null when '
        'unverified and Boolean "evidence_gap".',
        {"verified_number": None, "evidence_gap": True},
    ),
)
