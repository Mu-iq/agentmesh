"""Tests for A2ACommunicator (no LLM calls)."""

import asyncio
import os
import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from core.agent_pod import AgentPod
from comms.a2a import A2ACommunicator, AgentNotFoundError, DelegationTimeoutError


class MockAgent(AgentPod):
    """Minimal AgentPod that returns a fixed result without calling LLM."""

    def __init__(self, capabilities, result=None, raise_after=None, delay=0.0, **kwargs):
        super().__init__(capabilities=capabilities, **kwargs)
        self._result = result or {"result": "mock result"}
        self._raise_after = raise_after
        self._delay = delay
        self._call_count = 0

    async def execute_task(self, task: dict) -> dict:
        self.current_task = task
        self.task_count += 1
        self._call_count += 1
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._raise_after and self._call_count >= self._raise_after:
            raise RuntimeError("Mock agent error")
        return self._result


@pytest.fixture
def registry():
    return {}


@pytest.fixture
def event_bus():
    return asyncio.Queue()


@pytest.fixture
def a2a(registry, event_bus):
    return A2ACommunicator(registry, event_bus)


class TestDiscover:
    def test_discover_finds_matching_running(self, a2a, registry):
        agent = MockAgent(capabilities=["search"])
        registry[agent.agent_id] = agent
        found = a2a.discover("search")
        assert agent.agent_id in found

    def test_discover_ignores_degraded(self, a2a, registry):
        agent = MockAgent(capabilities=["search"])
        agent.status = "degraded"
        registry[agent.agent_id] = agent
        found = a2a.discover("search")
        assert agent.agent_id not in found

    def test_discover_ignores_evicted(self, a2a, registry):
        agent = MockAgent(capabilities=["search"])
        agent.status = "evicted"
        registry[agent.agent_id] = agent
        found = a2a.discover("search")
        assert agent.agent_id not in found

    def test_discover_empty_when_no_match(self, a2a, registry):
        agent = MockAgent(capabilities=["summarise"])
        registry[agent.agent_id] = agent
        assert a2a.discover("classify") == []

    def test_discover_all(self, a2a, registry):
        a1 = MockAgent(capabilities=["search", "classify"])
        a2 = MockAgent(capabilities=["summarise"])
        registry[a1.agent_id] = a1
        registry[a2.agent_id] = a2
        cap_map = a2a.discover_all()
        assert a1.agent_id in cap_map["search"]
        assert a2.agent_id in cap_map["summarise"]


class TestBestAgent:
    def test_picks_healthiest(self, a2a, registry):
        a1 = MockAgent(capabilities=["search"])
        a2 = MockAgent(capabilities=["search"])
        a1.health_score = 0.9
        a2.health_score = 0.5
        registry[a1.agent_id] = a1
        registry[a2.agent_id] = a2
        best = a2a.best_agent_for("search")
        assert best.agent_id == a1.agent_id

    def test_returns_none_when_no_agents(self, a2a):
        assert a2a.best_agent_for("search") is None

    def test_returns_none_when_all_degraded(self, a2a, registry):
        agent = MockAgent(capabilities=["search"])
        agent.status = "degraded"
        registry[agent.agent_id] = agent
        assert a2a.best_agent_for("search") is None


class TestDelegate:
    @pytest.mark.asyncio
    async def test_delegate_calls_execute_task(self, a2a, registry):
        agent = MockAgent(capabilities=["search"], result={"result": "found"})
        registry[agent.agent_id] = agent
        rec = await a2a.delegate("caller", "search", {"capability": "search", "input": "q"})
        assert rec["handled_by"] == agent.agent_id
        assert rec["capability"] == "search"
        assert agent._call_count == 1

    @pytest.mark.asyncio
    async def test_delegate_raises_when_no_agent(self, a2a):
        with pytest.raises(AgentNotFoundError):
            await a2a.delegate("caller", "nonexistent", {"input": "x"})

    @pytest.mark.asyncio
    async def test_delegate_logs_delegation(self, a2a, registry):
        agent = MockAgent(capabilities=["classify"])
        registry[agent.agent_id] = agent
        await a2a.delegate("caller", "classify", {"capability": "classify", "input": "x"})
        log = a2a.delegation_log()
        assert len(log) == 1
        assert log[0]["capability"] == "classify"

    @pytest.mark.asyncio
    async def test_delegate_emits_event(self, a2a, registry, event_bus):
        agent = MockAgent(capabilities=["extract"])
        registry[agent.agent_id] = agent
        await a2a.delegate("caller", "extract", {"input": "text"})
        events = []
        while not event_bus.empty():
            events.append(event_bus.get_nowait())
        types = [e["type"] for e in events]
        assert "task_delegated" in types

    @pytest.mark.asyncio
    async def test_delegate_timeout(self, a2a, registry):
        slow = MockAgent(capabilities=["slow"], delay=2.0)
        registry[slow.agent_id] = slow
        with pytest.raises(DelegationTimeoutError):
            await a2a.delegate("caller", "slow", {"input": "x"}, timeout=0.1)

    @pytest.mark.asyncio
    async def test_delegate_records_latency(self, a2a, registry):
        agent = MockAgent(capabilities=["fast"])
        registry[agent.agent_id] = agent
        rec = await a2a.delegate("caller", "fast", {"input": "x"})
        assert isinstance(rec["latency_ms"], (int, float))
        assert rec["latency_ms"] >= 0


class TestBroadcast:
    @pytest.mark.asyncio
    async def test_broadcast_hits_all(self, a2a, registry):
        a1 = MockAgent(capabilities=["notify"])
        a2 = MockAgent(capabilities=["notify"])
        registry[a1.agent_id] = a1
        registry[a2.agent_id] = a2
        results = await a2a.broadcast("notify", {"input": "hello"})
        assert len(results) == 2
        agent_ids = {r["agent_id"] for r in results}
        assert a1.agent_id in agent_ids
        assert a2.agent_id in agent_ids

    @pytest.mark.asyncio
    async def test_broadcast_empty_when_no_agents(self, a2a):
        results = await a2a.broadcast("nonexistent", {"input": "x"})
        assert results == []
