import asyncio
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from core.agent_pod import AgentPod


class AgentNotFoundError(Exception):
    pass


class DelegationTimeoutError(Exception):
    pass


class A2ACommunicator:
    """Agent-to-Agent communication: discovery and task delegation."""

    def __init__(self, agent_registry: dict, event_bus: asyncio.Queue = None):
        self.registry = agent_registry
        self.event_bus = event_bus
        self._delegation_log: list[dict] = []

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------

    def discover(self, required_capability: str) -> list[str]:
        """Return IDs of all running agents that have the given capability."""
        return [
            agent_id
            for agent_id, agent in self.registry.items()
            if required_capability in agent.capabilities
            and agent.status == "running"
        ]

    def discover_all(self) -> dict[str, list[str]]:
        """Return a capability → [agent_id] map for all running agents."""
        cap_map: dict[str, list[str]] = {}
        for agent_id, agent in self.registry.items():
            if agent.status != "running":
                continue
            for cap in agent.capabilities:
                cap_map.setdefault(cap, []).append(agent_id)
        return cap_map

    def best_agent_for(self, capability: str) -> "AgentPod | None":
        """Return the healthiest running agent that has the capability."""
        candidates = self.discover(capability)
        if not candidates:
            return None
        return max(
            (self.registry[aid] for aid in candidates),
            key=lambda a: a.health_score,
        )

    # ------------------------------------------------------------------
    # Delegation
    # ------------------------------------------------------------------

    async def delegate(
        self,
        from_agent_id: str,
        required_capability: str,
        subtask: dict,
        timeout: float = 30.0,
    ) -> dict:
        """
        Delegate subtask to the healthiest agent with required_capability.
        Raises AgentNotFoundError if no suitable agent exists.
        Raises DelegationTimeoutError if execution exceeds timeout.
        """
        target = self.best_agent_for(required_capability)
        if target is None:
            raise AgentNotFoundError(
                f"No running agent with capability '{required_capability}'"
            )

        start = time.time()
        try:
            result = await asyncio.wait_for(
                target.execute_task(subtask), timeout=timeout
            )
        except asyncio.TimeoutError:
            target.record_error()
            raise DelegationTimeoutError(
                f"Agent {target.agent_id} timed out after {timeout}s"
            )
        except Exception:
            target.record_error()
            raise

        record = {
            "delegated_by": from_agent_id,
            "handled_by": target.agent_id,
            "capability": required_capability,
            "latency_ms": round((time.time() - start) * 1000),
            "result": result,
        }
        self._delegation_log.append(record)

        if self.event_bus:
            await self.event_bus.put({
                "type": "task_delegated",
                "data": {
                    "from": from_agent_id,
                    "to": target.agent_id,
                    "capability": required_capability,
                    "latency_ms": record["latency_ms"],
                },
            })

        return record

    # ------------------------------------------------------------------
    # Broadcast
    # ------------------------------------------------------------------

    async def broadcast(self, capability: str, message: dict) -> list[dict]:
        """Send the same message to ALL running agents with the given capability."""
        candidates = self.discover(capability)
        results = await asyncio.gather(
            *(self.registry[aid].execute_task(message) for aid in candidates),
            return_exceptions=True,
        )
        return [
            {"agent_id": aid, "result": r}
            for aid, r in zip(candidates, results)
        ]

    def delegation_log(self) -> list[dict]:
        return list(self._delegation_log)
