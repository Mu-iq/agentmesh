"""
summary_mesh.py — hierarchical summarisation demo.

Structure:
  ingestion_agent  → splits a long document into chunks
  summariser_1     ← summarises chunk 1 (A2A delegation)
  summariser_2     ← summarises chunk 2 (A2A delegation)
  merger_agent     ← merges partial summaries into final output

This shows broadcast delegation and parallel agent use.

Run:
    cd agentmesh
    python -m examples.summary_mesh
"""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from core.llm_agent_pod import LLMAgentPod
from core.memory_manager import MemoryManager
from core.scheduler import AgentScheduler
from comms.a2a import A2ACommunicator

DOCUMENT = """\
Artificial intelligence has undergone remarkable transformations in recent years.
Large language models have become central to many applications, from code generation
to creative writing. The rise of agentic frameworks — systems where AI models can
plan, use tools, and execute multi-step tasks — represents a new paradigm in AI
deployment. Orchestration systems like AgentMesh allow multiple AI agents to
collaborate, delegate tasks, and maintain state across failures, bringing
Kubernetes-like reliability to AI workloads. Meanwhile, the Model Context Protocol
(MCP) is standardising how AI systems expose and consume tools, enabling seamless
interoperability between agents built on different frameworks. These trends are
converging into what practitioners call "agentic AI infrastructure" — the backbone
that will power the next generation of intelligent applications. Challenges remain:
context limits, hallucination, and evaluation of autonomous agent behaviour are
active research areas. Companies are investing heavily in evaluation harnesses,
human-in-the-loop systems, and specialised agent benchmarks. The future likely
involves heterogeneous meshes of specialised agents working in concert, each with
narrow, well-defined capabilities, orchestrated by a reasoning control plane.
"""


async def main() -> None:
    print("\n" + "=" * 65)
    print("  AgentMesh — Hierarchical Summarisation Demo")
    print("=" * 65 + "\n")

    agent_registry: dict = {}
    event_bus: asyncio.Queue = asyncio.Queue()

    memory = MemoryManager()
    scheduler = AgentScheduler(agent_registry, memory, event_bus)
    a2a = A2ACommunicator(agent_registry, event_bus)

    # ------------------------------------------------------------------ Agents
    ingestion = LLMAgentPod(
        capabilities=["ingest", "chunk"],
        instructions="You split documents into logical chunks for parallel processing.",
    )
    summariser_1 = LLMAgentPod(
        capabilities=["summarise"],
        instructions="You write concise paragraph summaries.",
    )
    summariser_2 = LLMAgentPod(
        capabilities=["summarise"],
        instructions="You write concise paragraph summaries.",
    )
    merger = LLMAgentPod(
        capabilities=["merge", "synthesise"],
        instructions="You merge multiple partial summaries into one coherent final summary.",
    )

    for agent in [ingestion, summariser_1, summariser_2, merger]:
        agent_registry[agent.agent_id] = agent

    print("▶ Agents:")
    for aid, pod in agent_registry.items():
        print(f"  • {aid}  caps={pod.capabilities}")

    # ------------------------------------------------------------------ Step 1: Chunk
    print(f"\n▶ Step 1 — Ingestion: splitting document ({len(DOCUMENT)} chars)…")
    sentences = [s.strip() for s in DOCUMENT.split(".") if s.strip()]
    mid = len(sentences) // 2
    chunk1 = ". ".join(sentences[:mid]) + "."
    chunk2 = ". ".join(sentences[mid:]) + "."
    print(f"  Chunk 1: {len(chunk1)} chars | Chunk 2: {len(chunk2)} chars")

    # ------------------------------------------------------------------ Step 2: Parallel summarise
    print("\n▶ Step 2 — Parallel summarisation via A2A broadcast-style delegation…")
    sum1_task = a2a.delegate(
        from_agent_id=ingestion.agent_id,
        required_capability="summarise",
        subtask={"capability": "summarise", "input": f"Summarise:\n{chunk1}"},
    )
    sum2_task = a2a.delegate(
        from_agent_id=ingestion.agent_id,
        required_capability="summarise",
        subtask={"capability": "summarise", "input": f"Summarise:\n{chunk2}"},
    )

    # We have two summarisers — delegate sequentially so each is picked by best-health
    # (In a production mesh the scheduler would balance these across agents)
    result1 = await sum1_task
    print(f"  ✓ Part 1 handled by {result1['handled_by']} ({result1['latency_ms']}ms)")

    # Mark summariser_1 as busy so best_agent picks summariser_2
    summariser_1.health_score = 0.5
    result2 = await sum2_task
    print(f"  ✓ Part 2 handled by {result2['handled_by']} ({result2['latency_ms']}ms)")
    summariser_1.health_score = 1.0  # restore

    partial1 = result1["result"].get("result", str(result1["result"]))
    partial2 = result2["result"].get("result", str(result2["result"]))

    # ------------------------------------------------------------------ Step 3: Merge
    print("\n▶ Step 3 — Merging partial summaries…")
    merge_result = await a2a.delegate(
        from_agent_id=summariser_1.agent_id,
        required_capability="merge",
        subtask={
            "capability": "merge",
            "input": (
                "Merge these two partial summaries into one coherent final summary "
                "(3-5 sentences):\n\nPart 1:\n" + partial1 +
                "\n\nPart 2:\n" + partial2
            ),
        },
    )
    final = merge_result["result"].get("result", str(merge_result["result"]))

    print("\n" + "─" * 65)
    print("  FINAL SUMMARY")
    print("─" * 65)
    print(final)
    print("─" * 65)

    # ------------------------------------------------------------------ Health
    print("\n▶ Final mesh health:")
    for aid, pod in agent_registry.items():
        h = pod.health_check()
        icon = "🟢" if h["status"] == "running" else "🟡"
        print(f"  {icon} {aid}: health={h['health_score']} tasks={h['task_count']}")

    print("\n  Done.\n")


if __name__ == "__main__":
    asyncio.run(main())
