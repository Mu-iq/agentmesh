"""
research_mesh.py — 3-agent research pipeline demo.

Pipeline:
  researcher  → searches and returns raw findings
  summariser  ← researcher delegates via A2A
  fact_checker← summariser delegates via A2A

Then simulates agent degradation → control plane evicts → replacement spawned.

Run:
    cd agentmesh
    python -m examples.research_mesh
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from core.llm_agent_pod import LLMAgentPod
from core.memory_manager import MemoryManager
from core.scheduler import AgentScheduler
from core.control_plane import LLMControlPlane
from comms.a2a import A2ACommunicator


RESEARCH_TOPIC = "What are the latest developments in the Model Context Protocol (MCP)?"


async def main() -> None:
    print("\n" + "=" * 65)
    print("  AgentMesh — Research Pipeline Demo")
    print("=" * 65 + "\n")

    # ------------------------------------------------------------------ Setup
    agent_registry: dict = {}
    task_queue: list = []
    event_bus: asyncio.Queue = asyncio.Queue()

    memory = MemoryManager()
    scheduler = AgentScheduler(agent_registry, memory, event_bus)
    a2a = A2ACommunicator(agent_registry, event_bus)

    # ------------------------------------------------------------------ Spawn agents
    print("▶ Spawning agents…")

    researcher = LLMAgentPod(
        capabilities=["research", "search"],
        instructions="You research topics thoroughly and return structured findings.",
    )
    summariser = LLMAgentPod(
        capabilities=["summarise"],
        instructions="You distil raw research into clear, concise summaries.",
    )
    fact_checker = LLMAgentPod(
        capabilities=["fact_check"],
        instructions="You verify factual claims and flag anything unsubstantiated.",
    )

    for agent in [researcher, summariser, fact_checker]:
        agent_registry[agent.agent_id] = agent
        await event_bus.put({"type": "agent_spawned", "data": agent.health_check()})

    print(f"  ✓ researcher   → {researcher.agent_id}")
    print(f"  ✓ summariser   → {summariser.agent_id}")
    print(f"  ✓ fact_checker → {fact_checker.agent_id}")

    # ------------------------------------------------------------------ Step 1: Research
    print(f"\n▶ Step 1 — Researcher: \"{RESEARCH_TOPIC[:60]}…\"")
    research_result = await researcher.execute_task({
        "capability": "research",
        "input": RESEARCH_TOPIC,
    })
    raw_findings = research_result.get("result", str(research_result))
    print(f"  Tokens used: {research_result.get('tokens_used', '?')}")
    print(f"  Confidence:  {research_result.get('confidence', '?')}")
    print(f"  Findings:    {str(raw_findings)[:300]}…")

    # ------------------------------------------------------------------ Step 2: Summarise via A2A
    print("\n▶ Step 2 — Researcher delegates summarisation via A2A…")
    summary_delegation = await a2a.delegate(
        from_agent_id=researcher.agent_id,
        required_capability="summarise",
        subtask={
            "capability": "summarise",
            "input": f"Summarise these research findings in 3-5 bullet points:\n\n{raw_findings}",
        },
    )
    summary = summary_delegation["result"].get("result", str(summary_delegation["result"]))
    print(f"  Handled by: {summary_delegation['handled_by']}")
    print(f"  Latency:    {summary_delegation['latency_ms']}ms")
    print(f"\n  Summary:\n  {summary[:500]}")

    # ------------------------------------------------------------------ Step 3: Fact-check via A2A
    print("\n▶ Step 3 — Summariser delegates fact-checking via A2A…")
    factcheck_delegation = await a2a.delegate(
        from_agent_id=summariser.agent_id,
        required_capability="fact_check",
        subtask={
            "capability": "fact_check",
            "input": f"Fact-check these bullet points:\n\n{summary}",
        },
    )
    factcheck = factcheck_delegation["result"].get("result", str(factcheck_delegation["result"]))
    print(f"  Handled by: {factcheck_delegation['handled_by']}")
    print(f"  Fact-check:\n  {factcheck[:500]}")

    # ------------------------------------------------------------------ Step 4: Degrade & evict
    print("\n▶ Step 4 — Simulating degraded researcher…")
    researcher.health_score = 0.15
    researcher.error_count = 5
    researcher.status = "degraded"
    print(f"  Researcher health manually set to {researcher.health_score}")

    health = {aid: pod.health_check() for aid, pod in agent_registry.items()}
    print(f"\n  Mesh state before control plane tick:")
    for aid, h in health.items():
        icon = "🟢" if h["status"] == "running" else "🟡" if h["status"] == "degraded" else "🔴"
        print(f"    {icon} {aid}: health={h['health_score']} status={h['status']}")

    print("\n▶ Step 5 — Control plane observes and decides…")
    control_plane = LLMControlPlane(agent_registry, task_queue, event_bus, scheduler)
    decisions = await control_plane.observe_and_decide()

    print(f"\n  Decisions:")
    print(f"    evict:   {decisions.get('evict', [])}")
    print(f"    spawn:   {decisions.get('spawn', [])}")
    print(f"    reroute: {decisions.get('reroute', [])}")
    print(f"    reason:  {decisions.get('reasoning', '')}")

    # Apply decisions
    await scheduler.apply_decisions(decisions, task_queue)

    print(f"\n  Mesh state after decisions:")
    for aid, pod in agent_registry.items():
        h = pod.health_check()
        icon = "🟢" if h["status"] == "running" else "🟡" if h["status"] == "degraded" else "🔴"
        print(f"    {icon} {aid}: health={h['health_score']} status={h['status']}")

    # ------------------------------------------------------------------ Drain events
    print("\n▶ Events emitted:")
    while not event_bus.empty():
        ev = event_bus.get_nowait()
        if ev["type"] != "health_update":
            print(f"  [{ev['type']}] {json.dumps(ev['data'])[:80]}")

    print("\n" + "=" * 65)
    print("  Pipeline complete.")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
