"""
LLM Control Plane — uses Claude to observe the mesh and make scheduling decisions.

Runs as a background asyncio task. On each tick it:
  1. Collects health data from every registered agent
  2. Sends a structured prompt to Claude
  3. Parses the JSON decision and pushes it to the event bus
  4. The AgentScheduler reads the event bus and executes decisions
"""

from __future__ import annotations

import json
import asyncio
import os
from typing import TYPE_CHECKING

from anthropic import AsyncAnthropic

if TYPE_CHECKING:
    pass


DECISION_SCHEMA = """\
{
    "evict": ["agent_id", ...],
    "spawn": [{"capabilities": ["cap1", "cap2"], "restore_from": "agent_id_or_null"}],
    "reroute": [{"task_id": "...", "to_agent": "agent_id"}],
    "rewrite_instructions": [{"agent_id": "...", "new_instructions": "..."}],
    "reasoning": "brief explanation"
}"""


class LLMControlPlane:
    def __init__(
        self,
        agent_registry: dict,
        task_queue: list,
        event_bus: asyncio.Queue,
        scheduler=None,
    ):
        self.agent_registry = agent_registry
        self.task_queue = task_queue
        self.event_bus = event_bus
        self.scheduler = scheduler      # injected after construction to avoid circular import
        self.client = AsyncAnthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
        self.running = False
        self.tick_count = 0
        self.last_decision: dict = {}

    def get_mesh_state(self) -> dict:
        return {
            agent_id: pod.health_check()
            for agent_id, pod in self.agent_registry.items()
        }

    # ------------------------------------------------------------------
    # Core LLM call
    # ------------------------------------------------------------------

    async def observe_and_decide(self) -> dict:
        mesh_state = self.get_mesh_state()
        pending_tasks = [t for t in self.task_queue if t.get("status") == "queued"][:5]

        degraded_threshold = float(os.getenv("HEALTH_DEGRADED_THRESHOLD", 0.6))
        evict_threshold = float(os.getenv("HEALTH_EVICT_THRESHOLD", 0.3))

        prompt = f"""You are the control plane of AgentMesh, a Kubernetes-inspired AI agent orchestration system.

Current mesh state:
{json.dumps(mesh_state, indent=2)}

Pending tasks (up to 5 shown):
{json.dumps(pending_tasks, indent=2)}

Thresholds:
- health_score < {degraded_threshold} → degraded (consider rewriting instructions)
- health_score < {evict_threshold} → must evict and respawn
- context_used / context_budget > 0.9 → must evict (context exhausted)

Rules:
- Only evict agents that are truly degraded or exhausted — never evict healthy agents
- When evicting, always include a matching spawn entry so the capability is not lost
- Use restore_from to carry over memory from the evicted agent where possible
- Only reroute tasks if the current handler is degraded/evicted
- Keep reasoning brief (one sentence)

Respond ONLY with valid JSON matching this exact schema, no markdown fences:
{DECISION_SCHEMA}

If no action is needed, return empty arrays and explain why in reasoning."""

        response = await self.client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            messages=[{"role": "user", "content": prompt}],
        )

        raw = response.content[0].text.strip()
        # Strip markdown code fences if Claude wraps the response
        if raw.startswith("```"):
            lines = raw.splitlines()
            raw = "\n".join(
                line for line in lines if not line.startswith("```")
            ).strip()

        decisions = json.loads(raw)
        self.last_decision = decisions
        self.tick_count += 1

        await self.event_bus.put({
            "type": "control_plane_decision",
            "data": {
                "tick": self.tick_count,
                "decisions": decisions,
            },
        })

        # Execute decisions immediately if scheduler is wired up
        if self.scheduler and (
            decisions.get("evict")
            or decisions.get("spawn")
            or decisions.get("reroute")
            or decisions.get("rewrite_instructions")
        ):
            await self.scheduler.apply_decisions(decisions, self.task_queue)

        return decisions

    # ------------------------------------------------------------------
    # Background loop
    # ------------------------------------------------------------------

    async def run_loop(self) -> None:
        interval = float(os.getenv("CONTROL_PLANE_INTERVAL", 5.0))
        self.running = True
        print(f"[ControlPlane] Starting — interval={interval}s, model=claude-sonnet-4-6")
        while self.running:
            try:
                decisions = await self.observe_and_decide()
                print(
                    f"[ControlPlane] Tick {self.tick_count}: "
                    f"evict={decisions.get('evict', [])}, "
                    f"spawn={len(decisions.get('spawn', []))} | "
                    f"{decisions.get('reasoning', '')}"
                )
            except Exception as e:
                print(f"[ControlPlane] Error on tick {self.tick_count}: {e}")
            await asyncio.sleep(interval)

    def stop(self) -> None:
        self.running = False
        print("[ControlPlane] Stopped")
