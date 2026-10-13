"""Read-only local harness discovery, shared by chat and equipped workflows.

Connection freshness and model declarations are prerequisites, not evidence of
site access, image understanding, or completed setup. Never resolve SDK clients
here: discovery must not refresh credentials or make provider requests.
"""
from app.services.desktop_apps import broker as windows
from app.services.desktop_browser import broker as chrome


async def local_access_readiness(context, owner_user_id):
    if not owner_user_id:
        return {"status": "blocked", "error": "An authenticated owner is required."}
    chrome_status = chrome.status(owner_user_id)
    windows_status = windows.status(owner_user_id)
    candidates = []
    model_catalog_status = "available"
    try:
        profiles = await context.model_profile_repo.list()
        for profile in profiles:
            if not profile.supports_vision:
                continue
            # Provider routing can depend on the configured local gateway.
            # A key is only a candidate: inspect still validates the actual
            # resolved adapter, endpoint, snapshot and settings before approval.
            try:
                route = context.llm_provider_registry.resolve_provider_key(profile)
            except (KeyError, ValueError):
                route = None
            api_candidate = route in {"openai_compatible", "azure_openai"}
            if route == "azure_openai" and (profile.parameters or {}).get("access_token"):
                api_candidate = False
            candidates.append({
                "model_profile_id": profile.id,
                "name": profile.name,
                "provider": profile.provider,
                "model": profile.model,
                "declares_vision": True,
                "snapshot_api_route_candidate": api_candidate,
                "provider_health_verified": False,
                "image_understanding_verified": False,
            })
    except Exception:
        # Repository/routing failures may contain secret-bearing configuration.
        # Keep desktop status useful without claiming that no profiles exist.
        model_catalog_status = "unavailable"
        candidates = []
    connected = chrome_status["status"] == "connected"
    if connected:
        next_action = "Use desktop_browser tabs, then read an observed allowed tab. Pass its tab_id for navigation to reuse it. Request a locally reviewed screenshot only when needed."
    elif chrome_status["status"] == "stopped":
        next_action = "Chrome control is stopped. Only the human can re-pair to resume; do not silently reconnect or use another browser as a workaround."
    else:
        next_action = "Use the existing Chrome profile. Open Agency Local Access, click Connect Chrome and complete site approval in the extension. Install or update the extension once if it is not detected. This bridge cannot launch Chrome or reuse a session before pairing is verified."
    return {
        "status": "inspection_only",
        "chrome": chrome_status,
        "windows": windows_status,
        "setup_path": "/integrations/local-access",
        "existing_session_required": True,
        "allowed_tabs_verified": False,
        "viewer_verified": False,
        "model_catalog_status": model_catalog_status,
        "vision_model_candidates": candidates[:50],
        "vision_model_candidates_truncated": len(candidates) > 50,
        "vision_inspect_tool_id": "agency.connector.desktop_vision.inspect",
        "vision_analyze_tool_id": "agency.connector.desktop_vision.analyze",
        "image_transfer_requires_approval": True,
        "image_supplied_to_model": False,
        "next_action": next_action,
        "windows_next_action": (
            "Use desktop_apps windows and read only the locally selected app windows; mutations still need companion approval."
            if windows_status["status"] == "connected" else
            "Open Agency Local Access and click Connect apps. Open/install the companion once if needed, then let the human choose windows and approve the connection. Manual codes are a recovery fallback."
        ),
        "vision_next_action": "Choose a declared vision API candidate and a current owned snapshot, inspect the image/destination, then request normal approval for analysis. Candidate configuration is not a provider health test. Never request model keys in chat.",
    }
