import os
import uuid
import time
import asyncio
from typing import Optional
from pydantic import BaseModel, Field


class AgentSpec(BaseModel):
    capabilities: list[str]
    context_budget: int = 8000
    max_retries: int = 3


class AgentPod:
    def __init__(
        self,
        capabilities: list[str],
        context_budget: int = None,
        agent_id: str = None,
        instructions: str = "",
    ):
        self.agent_id = agent_id or f"agent-{uuid.uuid4().hex[:8]}"
        self.capabilities = capabilities
        self.context_budget = context_budget or int(
            os.getenv("CONTEXT_BUDGET_DEFAULT", 8000)
        )
        self.context_used = 0
        self.health_score = 1.0          # 0.0 – 1.0
        self.status = "running"          # running | degraded | evicted
        self.current_task: Optional[dict] = None
        self.working_memory: list[dict] = []
        self.context_history: list[dict] = []
        self.last_confidence = 1.0
        self.error_count = 0
        self.task_count = 0
        self.instructions = instructions
        self.created_at = time.time()
        self.last_active = time.time()

    # ------------------------------------------------------------------
    # Health
    # ------------------------------------------------------------------

    def health_check(self) -> dict:
        context_ratio = self.context_used / max(self.context_budget, 1)
        error_penalty = min(self.error_count * 0.1, 0.5)
        self.health_score = max(0.0, 1.0 - context_ratio * 0.5 - error_penalty)

        degraded_threshold = float(os.getenv("HEALTH_DEGRADED_THRESHOLD", 0.6))
        evict_threshold = float(os.getenv("HEALTH_EVICT_THRESHOLD", 0.3))

        # Only set running/degraded here — "evicted" is set exclusively by
        # AgentScheduler.evict() which also does snapshot + registry cleanup.
        # Auto-marking as evicted here would leave stale agents in the registry.
        if self.status != "evicted":
            if self.health_score < degraded_threshold:
                self.status = "degraded"
            else:
                self.status = "running"

        return {
            "agent_id": self.agent_id,
            "status": self.status,
            "health_score": round(self.health_score, 3),
            "context_used": self.context_used,
            "context_budget": self.context_budget,
            "error_count": self.error_count,
            "task_count": self.task_count,
            "last_confidence": round(self.last_confidence, 3),
            "capabilities": self.capabilities,
            "instructions": self.instructions,
            "created_at": self.created_at,
            "last_active": self.last_active,
        }

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------

    def snapshot_state(self) -> dict:
        return {
            "task_state": self.current_task,
            "working_memory": self.working_memory,
            "context_history": self.context_history[-10:],
            "capabilities": self.capabilities,
            "context_budget": self.context_budget,
            "instructions": self.instructions,
            "error_count": self.error_count,
            "task_count": self.task_count,
        }

    def restore_state(self, state: dict) -> None:
        self.working_memory = state.get("working_memory", [])
        self.current_task = state.get("task_state")
        self.context_history = state.get("context_history", [])
        self.instructions = state.get("instructions", self.instructions)
        self.error_count = state.get("error_count", 0)
        self.task_count = state.get("task_count", 0)

    def record_context_usage(self, tokens: int) -> None:
        self.context_used += tokens
        self.last_active = time.time()

    def record_error(self) -> None:
        self.error_count += 1
        self.last_active = time.time()

    def add_to_memory(self, entry: dict) -> None:
        self.working_memory.append({"timestamp": time.time(), **entry})
        if len(self.working_memory) > 50:
            self.working_memory = self.working_memory[-50:]

    # ------------------------------------------------------------------
    # Execution — override in subclasses or use LangGraphAgentPod
    # ------------------------------------------------------------------

    async def execute_task(self, task: dict) -> dict:
        self.current_task = task
        self.last_active = time.time()
        self.task_count += 1
        raise NotImplementedError("Subclass AgentPod and implement execute_task")

    def __repr__(self) -> str:
        return (
            f"AgentPod(id={self.agent_id}, "
            f"caps={self.capabilities}, "
            f"health={self.health_score:.2f}, "
            f"status={self.status})"
        )
