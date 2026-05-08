"""Tests for AgentScheduler (no LLM calls, no Redis)."""

import asyncio
import os
import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("REDIS_URL", "")  # force in-memory

from core.agent_pod import AgentPod
from core.memory_manager import MemoryManager
from core.scheduler import AgentScheduler


@pytest.fixture
def registry():
    return {}


@pytest.fixture
def event_bus():
    return asyncio.Queue()


@pytest.fixture
def memory():
    return MemoryManager()


@pytest.fixture
def scheduler(registry, memory, event_bus):
    return AgentScheduler(registry, memory, event_bus)


def drain_events(event_bus: asyncio.Queue) -> list[dict]:
    events = []
    while not event_bus.empty():
        events.append(event_bus.get_nowait())
    return events


class TestSpawn:
    @pytest.mark.asyncio
    async def test_spawn_creates_agent(self, scheduler, registry):
        agent = await scheduler.spawn(["search", "summarise"])
        assert agent.agent_id in registry

    @pytest.mark.asyncio
    async def test_spawn_emits_event(self, scheduler, event_bus):
        await scheduler.spawn(["search"])
        events = drain_events(event_bus)
        types = [e["type"] for e in events]
        assert "agent_spawned" in types

    @pytest.mark.asyncio
    async def test_spawn_fresh_has_empty_memory(self, scheduler):
        agent = await scheduler.spawn(["classify"])
        assert agent.working_memory == []

    @pytest.mark.asyncio
    async def test_spawn_with_restore(self, scheduler, registry, memory):
        # Spawn original and give it some memory
        original = await scheduler.spawn(["search"])
        original.working_memory = [{"data": "preserved"}]
        original.error_count = 2
        memory.snapshot(original)

        # Evict + spawn replacement with restore
        original_id = original.agent_id
        await scheduler.evict(original_id)
        replacement = await scheduler.spawn(["search"], restore_from=original_id)

        assert replacement.working_memory == [{"data": "preserved"}]
        assert replacement.error_count == 2

    @pytest.mark.asyncio
    async def test_spawn_with_instructions(self, scheduler):
        agent = await scheduler.spawn(["classify"], instructions="Be concise.")
        assert agent.instructions == "Be concise."


class TestEvict:
    @pytest.mark.asyncio
    async def test_evict_removes_from_registry(self, scheduler, registry):
        agent = await scheduler.spawn(["search"])
        agent_id = agent.agent_id
        assert agent_id in registry
        await scheduler.evict(agent_id)
        assert agent_id not in registry

    @pytest.mark.asyncio
    async def test_evict_snapshots_state(self, scheduler, memory):
        agent = await scheduler.spawn(["search"])
        agent.working_memory = [{"key": "important"}]
        agent_id = agent.agent_id
        await scheduler.evict(agent_id)
        snap = memory.get_snapshot(agent_id)
        assert snap is not None
        assert snap["state"]["working_memory"] == [{"key": "important"}]

    @pytest.mark.asyncio
    async def test_evict_emits_event(self, scheduler, event_bus):
        agent = await scheduler.spawn(["search"])
        # clear spawn event
        drain_events(event_bus)
        await scheduler.evict(agent.agent_id)
        events = drain_events(event_bus)
        types = [e["type"] for e in events]
        assert "agent_evicted" in types

    @pytest.mark.asyncio
    async def test_evict_nonexistent_is_noop(self, scheduler):
        await scheduler.evict("ghost-agent-xyz")  # should not raise


class TestReroute:
    @pytest.mark.asyncio
    async def test_reroute_assigns_task(self, scheduler, registry):
        agent = await scheduler.spawn(["search"])
        task_queue = [{"task_id": "t1", "capability": "search", "input": "hello"}]
        await scheduler.reroute("t1", agent.agent_id, task_queue)
        assert registry[agent.agent_id].current_task["task_id"] == "t1"

    @pytest.mark.asyncio
    async def test_reroute_missing_task_is_noop(self, scheduler, registry):
        agent = await scheduler.spawn(["search"])
        await scheduler.reroute("missing-task", agent.agent_id, [])

    @pytest.mark.asyncio
    async def test_reroute_emits_event(self, scheduler, event_bus):
        agent = await scheduler.spawn(["search"])
        drain_events(event_bus)
        task_queue = [{"task_id": "t2", "capability": "search", "input": "hi"}]
        await scheduler.reroute("t2", agent.agent_id, task_queue)
        events = drain_events(event_bus)
        types = [e["type"] for e in events]
        assert "task_rerouted" in types


class TestApplyDecisions:
    @pytest.mark.asyncio
    async def test_apply_empty_decisions(self, scheduler):
        await scheduler.apply_decisions({}, [])  # no errors

    @pytest.mark.asyncio
    async def test_apply_spawn_decision(self, scheduler, registry):
        decisions = {
            "evict": [],
            "spawn": [{"capabilities": ["classify"], "restore_from": None}],
            "reroute": [],
            "rewrite_instructions": [],
        }
        await scheduler.apply_decisions(decisions, [])
        caps = [a.capabilities for a in registry.values()]
        assert ["classify"] in caps

    @pytest.mark.asyncio
    async def test_apply_evict_decision(self, scheduler, registry):
        agent = await scheduler.spawn(["extract"])
        decisions = {
            "evict": [agent.agent_id],
            "spawn": [],
            "reroute": [],
            "rewrite_instructions": [],
        }
        await scheduler.apply_decisions(decisions, [])
        assert agent.agent_id not in registry

    @pytest.mark.asyncio
    async def test_rewrite_instructions(self, scheduler, registry):
        agent = await scheduler.spawn(["search"])
        decisions = {
            "evict": [],
            "spawn": [],
            "reroute": [],
            "rewrite_instructions": [
                {"agent_id": agent.agent_id, "new_instructions": "Be very brief."}
            ],
        }
        await scheduler.apply_decisions(decisions, [])
        assert registry[agent.agent_id].instructions == "Be very brief."
