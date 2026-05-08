"""
AgentMesh FastAPI server.

Endpoints:
  GET  /mesh                — full mesh state snapshot
  GET  /agents/{id}         — single agent health
  POST /agents/spawn        — spawn a new agent
  DELETE /agents/{id}       — evict an agent
  POST /tasks               — submit a task
  GET  /tasks               — list all queued tasks
  POST /execute             — run a task synchronously, returns result immediately
  GET  /tasks/{id}          — get a specific task (includes result when completed)
  GET  /snapshots           — list all memory snapshots
  GET  /health              — server liveness probe
  WS   /ws                  — WebSocket stream of all events
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

load_dotenv()

from core.agent_pod import AgentPod
from core.llm_agent_pod import LLMAgentPod
from core.control_plane import LLMControlPlane
from core.scheduler import AgentScheduler
from core.memory_manager import MemoryManager
from comms.a2a import A2ACommunicator
from comms.mcp_layer import MCPRegistry, AgentMCPServer

# ---------------------------------------------------------------------------
# Shared state (module-level singletons, created before lifespan)
# ---------------------------------------------------------------------------

agent_registry: dict[str, AgentPod] = {}
task_queue: list[dict] = []
event_bus: asyncio.Queue = asyncio.Queue(maxsize=1000)

memory_manager = MemoryManager()
scheduler = AgentScheduler(agent_registry, memory_manager, event_bus)
control_plane = LLMControlPlane(agent_registry, task_queue, event_bus)
a2a = A2ACommunicator(agent_registry, event_bus)
mcp_registry = MCPRegistry()

# Wire scheduler into control plane so it can execute decisions directly
control_plane.scheduler = scheduler

connected_clients: list[WebSocket] = []

# ---------------------------------------------------------------------------
# Background tasks
# ---------------------------------------------------------------------------

async def broadcast_loop() -> None:
    """Pull events from event_bus and fan-out to all WebSocket clients."""
    while True:
        event = await event_bus.get()
        if not connected_clients:
            continue
        payload = json.dumps(event)
        dead: list[WebSocket] = []
        for ws in list(connected_clients):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            if ws in connected_clients:
                connected_clients.remove(ws)


async def _run_task(task: dict, agent) -> None:
    """Execute a single task on an agent and store the result."""
    t0 = time.time()
    try:
        result = await agent.execute_task({
            "capability": task["capability"],
            "input": task["input"],
        })
        task["status"] = "completed"
        task["result"] = result
        task["completed_at"] = time.time()
        task["latency_ms"] = round((time.time() - t0) * 1000)
        await event_bus.put({
            "type": "task_completed",
            "data": {
                "task_id": task["task_id"],
                "agent_id": agent.agent_id,
                "capability": task["capability"],
                "latency_ms": task["latency_ms"],
            },
        })
    except Exception as e:
        task["status"] = "failed"
        task["error"] = str(e)
        task["completed_at"] = time.time()
        await event_bus.put({
            "type": "task_failed",
            "data": {"task_id": task["task_id"], "error": str(e)},
        })


async def task_dispatcher() -> None:
    """Pick queued tasks, dispatch to the best agent, and run them."""
    while True:
        await asyncio.sleep(2.0)
        pending = [t for t in task_queue if t.get("status") == "queued"]
        for task in pending:
            required_cap = task.get("capability")
            if not required_cap:
                continue
            target = a2a.best_agent_for(required_cap)
            if target:
                task["status"] = "dispatched"
                task["assigned_to"] = target.agent_id
                target.current_task = task
                await event_bus.put({
                    "type": "task_dispatched",
                    "data": {
                        "task_id": task["task_id"],
                        "agent_id": target.agent_id,
                        "capability": required_cap,
                    },
                })
                # Actually execute — fire and forget, result stored in task dict
                asyncio.create_task(_run_task(task, target))


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Seed the mesh with two LLM-backed agents
    agent1 = LLMAgentPod(capabilities=["summarise", "search"],
                         instructions="Search and summarise information concisely.")
    agent2 = LLMAgentPod(capabilities=["classify", "extract"],
                         instructions="Classify inputs and extract structured data.")
    for a in [agent1, agent2]:
        agent_registry[a.agent_id] = a
        await event_bus.put({"type": "agent_spawned", "data": a.health_check()})

    # Register MCP servers for each agent (if MCP SDK available)
    try:
        from comms.mcp_layer import AgentMCPServer, MCP_AVAILABLE
        if MCP_AVAILABLE:
            for agent in [agent1, agent2]:
                mcp_srv = AgentMCPServer(agent)
                mcp_registry.register(mcp_srv)
    except Exception:
        pass

    # Start background tasks
    scheduler.start_health_loop()
    asyncio.create_task(control_plane.run_loop())
    asyncio.create_task(broadcast_loop())
    asyncio.create_task(task_dispatcher())

    yield

    control_plane.stop()
    scheduler.stop_health_loop()


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(title="AgentMesh", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# REST endpoints
# ---------------------------------------------------------------------------

@app.get("/health")
def health():
    return {"status": "ok", "time": time.time()}


@app.get("/mesh")
def get_mesh():
    return {
        "agents": {aid: pod.health_check() for aid, pod in agent_registry.items()},
        "task_queue_length": len(task_queue),
        "queued_tasks": len([t for t in task_queue if t.get("status") == "queued"]),
        "control_plane": {
            "running": control_plane.running,
            "tick_count": control_plane.tick_count,
            "last_decision": control_plane.last_decision,
        },
        "memory_backend": memory_manager.backend,
    }


@app.get("/agents/{agent_id}")
def get_agent(agent_id: str):
    agent = agent_registry.get(agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail=f"Agent {agent_id} not found")
    return agent.health_check()


class SpawnRequest(BaseModel):
    capabilities: list[str]
    restore_from: str | None = None
    instructions: str = ""
    context_budget: int | None = None


@app.post("/agents/spawn", status_code=201)
async def spawn_agent(body: SpawnRequest):
    new_agent = LLMAgentPod(
        capabilities=body.capabilities,
        instructions=body.instructions,
        context_budget=body.context_budget,
    )
    if body.restore_from:
        new_agent = memory_manager.restore(new_agent, body.restore_from)
    agent_registry[new_agent.agent_id] = new_agent
    await event_bus.put({"type": "agent_spawned", "data": new_agent.health_check()})
    return new_agent.health_check()


@app.delete("/agents/{agent_id}")
async def evict_agent(agent_id: str):
    if agent_id not in agent_registry:
        raise HTTPException(status_code=404, detail=f"Agent {agent_id} not found")
    await scheduler.evict(agent_id)
    return {"status": "evicted", "agent_id": agent_id}


class TaskRequest(BaseModel):
    capability: str
    input: str
    priority: int = 1
    metadata: dict[str, Any] = {}


@app.post("/tasks", status_code=202)
async def submit_task(task: TaskRequest):
    task_id = f"task-{len(task_queue) + 1}-{int(time.time())}"
    entry = {
        "task_id": task_id,
        "capability": task.capability,
        "input": task.input,
        "priority": task.priority,
        "metadata": task.metadata,
        "status": "queued",
        "created_at": time.time(),
    }
    task_queue.append(entry)
    await event_bus.put({"type": "task_submitted", "data": entry})
    return {"task_id": task_id, "status": "queued"}


@app.post("/execute")
async def execute_task_direct(task: TaskRequest):
    """
    Synchronously execute a task on the best available agent and return the result.
    Used by the Lab for interactive testing — no queuing, immediate response.
    """
    target = a2a.best_agent_for(task.capability)
    if not target:
        raise HTTPException(
            status_code=404,
            detail=f"No running agent with capability '{task.capability}'. Spawn one first.",
        )
    t0 = time.time()
    try:
        result = await target.execute_task({
            "capability": task.capability,
            "input": task.input,
        })
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    latency_ms = round((time.time() - t0) * 1000)
    await event_bus.put({
        "type": "task_completed",
        "data": {
            "task_id": f"direct-{int(t0)}",
            "agent_id": target.agent_id,
            "capability": task.capability,
            "latency_ms": latency_ms,
        },
    })
    return {
        **result,
        "agent_id": target.agent_id,
        "latency_ms": latency_ms,
    }


@app.get("/tasks/{task_id}")
def get_task(task_id: str):
    task = next((t for t in task_queue if t["task_id"] == task_id), None)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
    return task


@app.get("/tasks")
def list_tasks():
    return {"tasks": task_queue, "total": len(task_queue)}


@app.get("/snapshots")
def list_snapshots():
    return {"snapshots": memory_manager.list_snapshots()}


@app.get("/snapshots/{agent_id}")
def get_snapshot(agent_id: str):
    snap = memory_manager.get_snapshot(agent_id)
    if not snap:
        raise HTTPException(status_code=404, detail=f"No snapshot for {agent_id}")
    return snap


@app.get("/capabilities")
def list_capabilities():
    return a2a.discover_all()


# ---------------------------------------------------------------------------
# WebSocket
# ---------------------------------------------------------------------------

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    connected_clients.append(websocket)

    # Send current mesh state on connect
    await websocket.send_text(json.dumps({
        "type": "mesh_snapshot",
        "data": {aid: pod.health_check() for aid, pod in agent_registry.items()},
    }))

    try:
        while True:
            # Keep the connection alive; client can send pings
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in connected_clients:
            connected_clients.remove(websocket)
