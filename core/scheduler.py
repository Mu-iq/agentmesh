"""
AgentScheduler — executes decisions from the LLM Control Plane.

Responsibilities:
  - Evict degraded agents (snapshot first)
  - Spawn replacement agents (optionally restore from snapshot)
  - Reroute tasks to healthier agents
  - Apply instruction rewrites
  - Run the 1-second health loop
"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from core.agent_pod import AgentPod
from core.memory_manager import MemoryManager
# Import here (not at top-level to avoid potential circular) — LLMAgentPod is
# the concrete implementation that can actually execute tasks.
from core.llm_agent_pod import LLMAgentPod

if TYPE_CHECKING:
    pass


class AgentScheduler:
    def __init__(
        self,
        agent_registry: dict,
        memory_manager: MemoryManager,
        event_bus: asyncio.Queue,
    ):
        self.registry = agent_registry
        self.memory = memory_manager
        self.event_bus = event_bus
        self._health_task: asyncio.Task | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def evict(self, agent_id: str) -> None:
        agent = self.registry.get(agent_id)
        if not agent:
            return
        self.memory.snapshot(agent)
        agent.status = "evicted"
        del self.registry[agent_id]
        await self.event_bus.put({
            "type": "agent_evicted",
            "data": {
                "agent_id": agent_id,
                "capabilities": agent.capabilities,
                "health_score": agent.health_score,
                "timestamp": time.time(),
            },
        })
        print(f"[Scheduler] Evicted {agent_id} (health={agent.health_score:.2f}). State preserved.")

    async def spawn(
        self,
        capabilities: list[str],
        restore_from: str | None = None,
        instructions: str = "",
        context_budget: int = None,
    ) -> LLMAgentPod:
        new_agent = LLMAgentPod(
            capabilities=capabilities,
            instructions=instructions,
            context_budget=context_budget,
        )
        if restore_from:
            new_agent = self.memory.restore(new_agent, restore_from)
            print(f"[Scheduler] Spawned {new_agent.agent_id} ← restored from {restore_from}")
        else:
            print(f"[Scheduler] Spawned {new_agent.agent_id} (caps={capabilities})")

        self.registry[new_agent.agent_id] = new_agent
        await self.event_bus.put({
            "type": "agent_spawned",
            "data": new_agent.health_check(),
        })
        return new_agent

    async def reroute(
        self, task_id: str, to_agent_id: str, task_queue: list
    ) -> None:
        task = next((t for t in task_queue if t.get("task_id") == task_id), None)
        if not task:
            print(f"[Scheduler] Reroute failed: task {task_id} not found")
            return
        target = self.registry.get(to_agent_id)
        if not target or target.status != "running":
            print(f"[Scheduler] Reroute failed: agent {to_agent_id} not available")
            return
        target.current_task = task
        await self.event_bus.put({
            "type": "task_rerouted",
            "data": {
                "task_id": task_id,
                "to": to_agent_id,
                "timestamp": time.time(),
            },
        })
        print(f"[Scheduler] Rerouted task {task_id} → {to_agent_id}")

    def rewrite_instructions(self, agent_id: str, new_instructions: str) -> None:
        agent = self.registry.get(agent_id)
        if agent:
            agent.instructions = new_instructions
            print(f"[Scheduler] Rewrote instructions for {agent_id}")

    # ------------------------------------------------------------------
    # Batch decisions from control plane
    # ------------------------------------------------------------------

    async def apply_decisions(self, decisions: dict, task_queue: list) -> None:
        for agent_id in decisions.get("evict", []):
            await self.evict(agent_id)

        for spawn_spec in decisions.get("spawn", []):
            restore_from = spawn_spec.get("restore_from")
            if restore_from == "null" or restore_from == "":
                restore_from = None
            await self.spawn(
                capabilities=spawn_spec["capabilities"],
                restore_from=restore_from,
                instructions=spawn_spec.get("instructions", ""),
            )

        for reroute in decisions.get("reroute", []):
            await self.reroute(reroute["task_id"], reroute["to_agent"], task_queue)

        for rewrite in decisions.get("rewrite_instructions", []):
            self.rewrite_instructions(rewrite["agent_id"], rewrite["new_instructions"])

    # ------------------------------------------------------------------
    # Health loop (1-second background task)
    # ------------------------------------------------------------------

    async def _health_loop(self) -> None:
        """Run health checks on all agents every second and push updates."""
        print("[Scheduler] Health loop started")
        while True:
            for agent_id, agent in list(self.registry.items()):
                health = agent.health_check()
                await self.event_bus.put({
                    "type": "health_update",
                    "data": health,
                })
            await asyncio.sleep(1.0)

    def start_health_loop(self) -> None:
        self._health_task = asyncio.create_task(self._health_loop())

    def stop_health_loop(self) -> None:
        if self._health_task:
            self._health_task.cancel()
