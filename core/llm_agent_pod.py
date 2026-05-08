"""
LLMAgentPod — a concrete AgentPod backed by Claude via the Anthropic SDK.

Each instance holds its own asyncio.Lock so concurrent callers queue up rather
than interleaving writes to context_history / working_memory.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from typing import Any

from anthropic import AsyncAnthropic

from core.agent_pod import AgentPod

_client: AsyncAnthropic | None = None


def _get_client() -> AsyncAnthropic:
    global _client
    if _client is None:
        _client = AsyncAnthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    return _client


_SYSTEM_TEMPLATE = """\
You are an AI agent pod in the AgentMesh orchestration system.
Your assigned capabilities are: {capabilities}
{extra_instructions}

Respond concisely and stay within your capability scope.
When you complete a task, output a JSON object:
{{"result": "<your answer>", "confidence": <0.0-1.0>, "tokens_used": <estimate>}}
"""


class LLMAgentPod(AgentPod):
    """
    An AgentPod that delegates task execution to Claude.

    Usage:
        agent = LLMAgentPod(capabilities=["summarise", "search"])
        result = await agent.execute_task({"capability": "summarise", "input": "..."})
    """

    def __init__(
        self,
        capabilities: list[str],
        context_budget: int = None,
        agent_id: str = None,
        instructions: str = "",
        model: str = "claude-sonnet-4-6",
    ):
        super().__init__(
            capabilities=capabilities,
            context_budget=context_budget,
            agent_id=agent_id,
            instructions=instructions,
        )
        self.model = model
        self._lock = asyncio.Lock()
        self._system = _SYSTEM_TEMPLATE.format(
            capabilities=", ".join(capabilities),
            extra_instructions=f"\nAdditional instructions: {instructions}" if instructions else "",
        )

    async def execute_task(self, task: dict) -> dict[str, Any]:
        # Serialize concurrent calls — each task completes before the next
        # starts, keeping context_history and working_memory consistent.
        async with self._lock:
            return await self._execute(task)

    async def _execute(self, task: dict) -> dict[str, Any]:
        self.current_task = task
        self.last_active = time.time()
        self.task_count += 1

        capability = task.get("capability", "general")
        user_input = task.get("input", "")

        if capability not in self.capabilities:
            self.record_error()
            return {
                "error": f"I do not have capability '{capability}'",
                "confidence": 0.0,
            }

        messages = list(self.context_history[-8:])
        messages.append({"role": "user", "content": f"[{capability}] {user_input}"})

        try:
            response = await _get_client().messages.create(
                model=self.model,
                max_tokens=1024,
                system=self._system,
                messages=messages,
            )
        except Exception as e:
            self.record_error()
            return {"error": str(e), "confidence": 0.0}

        raw = response.content[0].text.strip()
        total_tokens = response.usage.input_tokens + response.usage.output_tokens

        self.record_context_usage(total_tokens)

        self.context_history.append({"role": "user",      "content": f"[{capability}] {user_input}"})
        self.context_history.append({"role": "assistant", "content": raw})
        if len(self.context_history) > 20:
            self.context_history = self.context_history[-20:]

        # Parse structured JSON output; fall back to plain text
        result: dict = {}
        try:
            clean = raw
            if "```" in clean:
                m = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", clean)
                if m:
                    clean = m.group(1)
            result = json.loads(clean)
        except Exception:
            result = {"result": raw, "confidence": 0.8}

        self.last_confidence = float(result.get("confidence", 0.8))
        self.add_to_memory({
            "capability": capability,
            "input": user_input[:200],
            "result": str(result.get("result", ""))[:500],
            "tokens": total_tokens,
        })

        result["agent_id"]    = self.agent_id
        result["tokens_used"] = total_tokens
        result["capability"]  = capability
        return result
