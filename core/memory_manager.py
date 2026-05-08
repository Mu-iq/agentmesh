import time
import json
import os
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from .agent_pod import AgentPod

try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False


class MemoryManager:
    def __init__(self):
        self._local: dict[str, str] = {}
        self._redis = None
        redis_url = os.getenv("REDIS_URL")
        if redis_url and REDIS_AVAILABLE:
            try:
                self._redis = redis.from_url(redis_url, decode_responses=True)
                self._redis.ping()
                print("[MemoryManager] Connected to Redis")
            except Exception as e:
                print(f"[MemoryManager] Redis unavailable ({e}), using in-memory store")
                self._redis = None

    @property
    def backend(self) -> str:
        return "redis" if self._redis else "memory"

    # ------------------------------------------------------------------
    # Core operations
    # ------------------------------------------------------------------

    def snapshot(self, agent: "AgentPod") -> None:
        data = {
            "timestamp": time.time(),
            "state": agent.snapshot_state(),
            "capabilities": agent.capabilities,
        }
        key = f"snapshot:{agent.agent_id}"
        serialised = json.dumps(data)
        if self._redis:
            self._redis.set(key, serialised, ex=3600)
        else:
            self._local[key] = serialised
        print(f"[MemoryManager] Snapshotted {agent.agent_id} → {self.backend}")

    def restore(self, new_agent: "AgentPod", evicted_agent_id: str) -> "AgentPod":
        snapshot = self.get_snapshot(evicted_agent_id)
        if not snapshot:
            print(f"[MemoryManager] No snapshot found for {evicted_agent_id}")
            return new_agent
        new_agent.restore_state(snapshot["state"])
        print(f"[MemoryManager] Restored {evicted_agent_id} → {new_agent.agent_id}")
        return new_agent

    def get_snapshot(self, agent_id: str) -> Optional[dict]:
        key = f"snapshot:{agent_id}"
        if self._redis:
            raw = self._redis.get(key)
        else:
            raw = self._local.get(key)
        return json.loads(raw) if raw else None

    def delete_snapshot(self, agent_id: str) -> None:
        key = f"snapshot:{agent_id}"
        if self._redis:
            self._redis.delete(key)
        else:
            self._local.pop(key, None)

    def list_snapshots(self) -> list[dict]:
        """Return metadata for all stored snapshots."""
        results = []
        if self._redis:
            for key in self._redis.scan_iter("snapshot:*"):
                raw = self._redis.get(key)
                if raw:
                    data = json.loads(raw)
                    results.append({
                        "agent_id": key.split(":", 1)[1],
                        "timestamp": data["timestamp"],
                        "capabilities": data["capabilities"],
                    })
        else:
            for key, raw in self._local.items():
                if key.startswith("snapshot:"):
                    data = json.loads(raw)
                    results.append({
                        "agent_id": key.split(":", 1)[1],
                        "timestamp": data["timestamp"],
                        "capabilities": data["capabilities"],
                    })
        return results
