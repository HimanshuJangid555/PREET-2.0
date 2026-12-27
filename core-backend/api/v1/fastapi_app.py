"""FastAPI + WebSocket entrypoint for PREET Core (Python 3.12+ production runtime)."""

from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional, Set

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from server import PreetCoreRuntime

app = FastAPI(title="PREET Core Orchestrator", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:1420", "http://127.0.0.1:1420", "tauri://localhost"],
    allow_methods=["*"],
    allow_headers=["*"],
)

runtime = PreetCoreRuntime()


class CommandRequest(BaseModel):
    input: str = Field(..., min_length=1, max_length=1000)
    target_device_id: Optional[str] = None
    override_target: Optional[str] = None
    idempotency_key: Optional[str] = None


class ApproveRequest(BaseModel):
    pin: Optional[str] = None


class CorrectionRequest(BaseModel):
    raw_phrase: str
    canonical_phrase: str
    capability: Optional[str] = None


@app.get("/api/v1/health")
def health() -> Dict[str, Any]:
    _, data = runtime.handle_request("GET", "/api/v1/health")
    return data


@app.get("/api/v1/profile")
def get_profile() -> Dict[str, Any]:
    _, data = runtime.handle_request("GET", "/api/v1/profile")
    return data


@app.get("/api/v1/devices")
def list_devices() -> Dict[str, Any]:
    _, data = runtime.handle_request("GET", "/api/v1/devices")
    return data


@app.get("/api/v1/resources")
def get_resources() -> Dict[str, Any]:
    _, data = runtime.handle_request("GET", "/api/v1/resources")
    return data


@app.get("/api/v1/tasks")
def list_tasks() -> Dict[str, Any]:
    _, data = runtime.handle_request("GET", "/api/v1/tasks")
    return data


@app.post("/api/v1/tasks")
def create_task(req: CommandRequest) -> Dict[str, Any]:
    code, data = runtime.handle_request("POST", "/api/v1/tasks", req.model_dump())
    if code >= 400:
        raise HTTPException(status_code=code, detail=data)
    return data


@app.post("/api/v1/tasks/{task_id}/approve")
def approve_task(task_id: str, req: ApproveRequest) -> Dict[str, Any]:
    code, data = runtime.handle_request("POST", f"/api/v1/tasks/{task_id}/approve", req.model_dump())
    if code >= 400:
        raise HTTPException(status_code=code, detail=data)
    return data


@app.post("/api/v1/tasks/{task_id}/reject")
def reject_task(task_id: str) -> Dict[str, Any]:
    _, data = runtime.handle_request("POST", f"/api/v1/tasks/{task_id}/reject", {})
    return data


@app.post("/api/v1/tasks/{task_id}/cancel")
def cancel_task(task_id: str) -> Dict[str, Any]:
    _, data = runtime.handle_request("POST", f"/api/v1/tasks/{task_id}/cancel", {})
    return data


@app.post("/api/v1/brain/correct")
def learn_correction(req: CorrectionRequest) -> Dict[str, Any]:
    _, data = runtime.handle_request("POST", "/api/v1/brain/correct", req.model_dump())
    return data


@app.get("/api/v1/toggles")
def get_toggles() -> Dict[str, Any]:
    _, data = runtime.handle_request("GET", "/api/v1/toggles")
    return data


@app.put("/api/v1/toggles")
async def update_toggles(req: Request) -> Dict[str, Any]:
    body = await req.json()
    _, data = runtime.handle_request("PUT", "/api/v1/toggles", body)
    return data


@app.post("/api/v1/devices/heartbeat")
async def device_heartbeat(req: Request) -> Dict[str, Any]:
    body = await req.json()
    code, data = runtime.handle_request("POST", "/api/v1/devices/heartbeat", body)
    if code >= 400:
        raise HTTPException(status_code=code, detail=data)
    return data


@app.post("/api/v1/calls/incoming")
async def incoming_call(req: Request) -> Dict[str, Any]:
    body = await req.json()
    _, data = runtime.handle_request("POST", "/api/v1/calls/incoming", body)
    return data


@app.post("/api/v1/remote/execute")
async def remote_execute(req: Request) -> Dict[str, Any]:
    body = await req.json()
    hdrs = dict(req.headers)
    code, data = runtime.handle_request("POST", "/api/v1/remote/execute", body, headers=hdrs)
    if code >= 400:
        raise HTTPException(status_code=code, detail=data)
    return data


@app.get("/api/v1/bluetooth/nearby")
def bluetooth_nearby() -> Dict[str, Any]:
    _, data = runtime.handle_request("GET", "/api/v1/bluetooth/nearby")
    return data


@app.post("/api/v1/pairing/code")
async def pairing_code(req: Request) -> Dict[str, Any]:
    body = await req.json()
    _, data = runtime.handle_request("POST", "/api/v1/pairing/code", body)
    return data


@app.post("/api/v1/pairing/verify")
async def pairing_verify(req: Request) -> Dict[str, Any]:
    body = await req.json()
    code, data = runtime.handle_request("POST", "/api/v1/pairing/verify", body)
    if code >= 400:
        raise HTTPException(status_code=code, detail=data)
    return data


@app.post("/api/v1/messages/incoming")
async def incoming_message(req: Request) -> Dict[str, Any]:
    body = await req.json()
    code, data = runtime.handle_request("POST", "/api/v1/messages/incoming", body)
    if code >= 400:
        raise HTTPException(status_code=code, detail=data)
    return data


@app.get("/api/v1/messages/recent")
def recent_messages() -> Dict[str, Any]:
    _, data = runtime.handle_request("GET", "/api/v1/messages/recent")
    return data


@app.post("/api/v1/devices/check-proximity")
async def check_proximity(req: Request) -> Dict[str, Any]:
    body = await req.json()
    _, data = runtime.handle_request("POST", "/api/v1/devices/check-proximity", body)
    return data


@app.get("/api/v1/companion/state")
def companion_state() -> Dict[str, Any]:
    _, data = runtime.handle_request("GET", "/api/v1/companion/state")
    return data


@app.websocket("/events")
async def websocket_events(ws: WebSocket) -> None:
    await ws.accept()
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=64)

    def _on_event(ev: Dict[str, Any]) -> None:
        def _put() -> None:
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(ev)
        loop.call_soon_threadsafe(_put)

    runtime.register_event_subscriber(_on_event)

    async def _sender() -> None:
        while True:
            ev = await queue.get()
            await ws.send_json(ev)

    sender_task = asyncio.create_task(_sender())
    try:
        await ws.send_json({"event_type": "connected", "product": "PREET", "node_role": runtime.node_role})
        while True:
            msg = await ws.receive_text()
            await ws.send_json({"event_type": "ack", "received": msg})
    except WebSocketDisconnect:
        pass
    finally:
        sender_task.cancel()
        runtime.unregister_event_subscriber(_on_event)
