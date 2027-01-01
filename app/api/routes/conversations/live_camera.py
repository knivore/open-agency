"""Authenticated camera sessions use a separate, local duplex model worker."""
import asyncio
import json
from contextlib import asynccontextmanager

from fastapi import HTTPException, WebSocket
from starlette.websockets import WebSocketDisconnect

from app.coding_agent.workspaces import BACKEND_WORKSPACE


def _camera_profiles() -> dict[str, dict[str, str]]:
    # Only a deployment file shared with the private worker can register
    # camera models. A chat or an agent metadata change cannot load a path.
    path = BACKEND_WORKSPACE / "docker" / "live-omni" / "profiles.json"
    try:
        agents = json.loads(path.read_text(encoding="utf-8"))["agents"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    if not isinstance(agents, dict):
        return {}
    return {key: entry for key, entry in agents.items() if key and isinstance(entry, dict)
            and all(isinstance(entry.get(field), str) and entry[field].strip()
                    for field in ("model", "label", "directory"))}


CAMERA_PROFILES = _camera_profiles()
LIVE_MODELS = {key: entry["model"] for key, entry in CAMERA_PROFILES.items()}


@asynccontextmanager
async def reserve_camera_memory(context, agent):
    from app.llm.ollama import share_live_gpu
    from app.services.main_agent_setup.service import MainAgentSetupService
    from app.services.conversation_turn_control import conversation_turn_active

    layers = agent.metadata.get("shared_ollama_gpu_layers")
    if type(layers) is not int or layers < 0:
        yield
        return
    profile = await MainAgentSetupService(context).require_active_main_agent_profile()
    main = await context.agent_repo.get(profile.agent_id)
    model = await context.model_profile_repo.get(main.model_profile_id or profile.default_model_profile_id)
    if not model or model.model != agent.metadata.get("shared_ollama_model") or model.provider != "ollama":
        yield
        return
    client = context.llm_provider_registry.resolve(model)
    if not client.local_inference_configured:
        yield
        return
    with share_live_gpu(client.base_url, model.model, layers):
        if not conversation_turn_active():
            client.start_voice_preload(standby=True)
        yield


async def stream_camera(websocket: WebSocket, context, agent_id: str, authorize, *, accepted: bool):
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed, WebSocketException

    owner = None
    try:
        owner = await authorize()
        agent = await context.agent_repo.get(agent_id) if agent_id in LIVE_MODELS else None
        if (not agent or not agent.metadata.get("enabled")
                or agent.metadata.get("duplex_model") != LIVE_MODELS[agent_id]):
            await websocket.close(code=1008)
            return
        if not accepted:
            await websocket.accept()
        # Keep the pairing credential and conversation history inside Agency.
        async with (connect("ws://agency-live-omni:8059", open_timeout=5, close_timeout=2,
                            max_size=512_000, compression=None) as worker,
                    reserve_camera_memory(context, agent)):
            await worker.send(agent_id)
            ready = json.loads(await asyncio.wait_for(worker.recv(), 480))
            if (ready.get("agent") != agent_id or ready.get("type") != "ready"
                    or ready.get("model") != LIVE_MODELS[agent_id]):
                raise ValueError("Unexpected live worker response")
            await authorize()
            ready.pop("model")
            await websocket.send_json(ready)
            # Record the handshake only. Media frames never enter the monitor.
            context.agent_health.record(agent_id, owner, "camera", "connected")
            while True:
                message = await asyncio.wait_for(websocket.receive(), 25)
                if message["type"] == "websocket.disconnect":
                    return
                packet = message.get("bytes")
                if not packet or not 32000 < len(packet) <= 300_000 or packet[32000:32002] != b"\xff\xd8":
                    await websocket.close(code=1008)
                    return
                await authorize()
                await worker.send(packet)
                response = await asyncio.wait_for(worker.recv(), 45)
                await websocket.send_text(response)
    except WebSocketDisconnect:
        return
    except HTTPException:
        await websocket.close(code=1008)
    except ConnectionClosed as exc:
        context.agent_health.record(agent_id, owner, "camera", "failed")
        await websocket.close(code=1013 if exc.rcvd and exc.rcvd.code == 1013 else 1011)
    except (OSError, ValueError, WebSocketException):
        context.agent_health.record(agent_id, owner, "camera", "failed")
        await websocket.close(code=1011)
