---
name: browser-vision-review
description: Inspect a captured browser screenshot and use the reviewed vision analysis flow.
---

For visual understanding, capture a locally reviewed screenshot, choose a vision_model_candidates API candidate, and call inspect_browser_vision with snapshot_id and model_profile_id. Show the private preview and destination for review, then use analyze_browser_snapshot through normal approval with the returned review_fingerprint, destination_origin and the user's question. Capture/inspection metadata sends no image to a model. A candidate profile or successful text response is not proof of image understanding; only report what the actual analysis supports. Expired or changed snapshots/model settings need fresh inspection/review. Unknown image request outcomes must not be automatically replayed. Do not claim a continuous live view or task completion from a snapshot.
