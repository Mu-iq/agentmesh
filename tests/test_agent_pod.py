"""Tests for AgentPod core logic (no LLM calls)."""

import os
import time
import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("HEALTH_DEGRADED_THRESHOLD", "0.6")
os.environ.setdefault("HEALTH_EVICT_THRESHOLD", "0.3")
os.environ.setdefault("CONTEXT_BUDGET_DEFAULT", "8000")

from core.agent_pod import AgentPod


def make_agent(**kwargs) -> AgentPod:
    return AgentPod(capabilities=["search", "summarise"], **kwargs)


class TestAgentPodInit:
    def test_default_id_format(self):
        agent = make_agent()
        assert agent.agent_id.startswith("agent-")
        assert len(agent.agent_id) > 6

    def test_custom_id(self):
        agent = make_agent(agent_id="my-agent-1")
        assert agent.agent_id == "my-agent-1"

    def test_default_context_budget(self):
        agent = make_agent()
        assert agent.context_budget == 8000

    def test_custom_context_budget(self):
        agent = make_agent(context_budget=4000)
        assert agent.context_budget == 4000

    def test_initial_status(self):
        agent = make_agent()
        assert agent.status == "running"
        assert agent.health_score == 1.0


class TestHealthCheck:
    def test_healthy_agent(self):
        agent = make_agent()
        health = agent.health_check()
        assert health["status"] == "running"
        assert health["health_score"] == 1.0

    def test_context_pressure_degrades(self):
        agent = make_agent(context_budget=1000)
        agent.context_used = 700  # 70% — health = 1 - 0.7*0.5 = 0.65 → running
        health = agent.health_check()
        assert health["status"] == "running"
        assert health["health_score"] < 1.0

    def test_heavy_context_use_causes_degraded(self):
        agent = make_agent(context_budget=1000)
        agent.context_used = 850  # 85% — health = 1 - 0.85*0.5 = 0.575 → degraded
        health = agent.health_check()
        assert health["status"] == "degraded"

    def test_errors_degrade_health(self):
        agent = make_agent()
        agent.error_count = 5
        health = agent.health_check()
        assert health["health_score"] < 1.0

    def test_evict_threshold(self):
        agent = make_agent(context_budget=100)
        agent.context_used = 95  # health = 1 - 0.95*0.5 = 0.525 + errors
        agent.error_count = 5    # extra -0.5 → 0.025 → evicted
        health = agent.health_check()
        assert health["status"] == "evicted"

    def test_health_score_never_negative(self):
        agent = make_agent(context_budget=100)
        agent.context_used = 100
        agent.error_count = 100
        health = agent.health_check()
        assert health["health_score"] >= 0.0

    def test_capabilities_in_health_check(self):
        agent = make_agent()
        health = agent.health_check()
        assert "search" in health["capabilities"]
        assert "summarise" in health["capabilities"]


class TestStateManagement:
    def test_snapshot_contains_required_keys(self):
        agent = make_agent()
        agent.working_memory = [{"key": "val"}]
        snap = agent.snapshot_state()
        assert "task_state" in snap
        assert "working_memory" in snap
        assert "context_history" in snap
        assert "capabilities" in snap

    def test_snapshot_limits_context_history(self):
        agent = make_agent()
        agent.context_history = [{"role": "user", "content": str(i)} for i in range(20)]
        snap = agent.snapshot_state()
        assert len(snap["context_history"]) <= 10

    def test_restore_state(self):
        agent = make_agent()
        agent.working_memory = [{"data": "hello"}]
        agent.error_count = 3
        snap = agent.snapshot_state()

        new_agent = make_agent()
        new_agent.restore_state(snap)
        assert new_agent.working_memory == [{"data": "hello"}]
        assert new_agent.error_count == 3

    def test_add_to_memory(self):
        agent = make_agent()
        agent.add_to_memory({"key": "value"})
        assert len(agent.working_memory) == 1
        assert agent.working_memory[0]["key"] == "value"
        assert "timestamp" in agent.working_memory[0]

    def test_memory_capped_at_50(self):
        agent = make_agent()
        for i in range(60):
            agent.add_to_memory({"n": i})
        assert len(agent.working_memory) <= 50

    def test_record_error_increments(self):
        agent = make_agent()
        agent.record_error()
        agent.record_error()
        assert agent.error_count == 2

    def test_record_context_usage(self):
        agent = make_agent()
        agent.record_context_usage(500)
        agent.record_context_usage(300)
        assert agent.context_used == 800

    def test_last_active_updated_on_context_record(self):
        agent = make_agent()
        before = agent.last_active
        time.sleep(0.01)
        agent.record_context_usage(1)
        assert agent.last_active >= before


class TestExecuteTask:
    @pytest.mark.asyncio
    async def test_base_raises_not_implemented(self):
        agent = make_agent()
        with pytest.raises(NotImplementedError):
            await agent.execute_task({"capability": "search", "input": "test"})

    @pytest.mark.asyncio
    async def test_base_sets_current_task(self):
        agent = make_agent()
        task = {"capability": "search", "input": "test"}
        with pytest.raises(NotImplementedError):
            await agent.execute_task(task)
        assert agent.current_task == task
