"""Planner Agent — Decomposes complex objectives into structured parallel subtasks."""

import json
import logging

from model_router import model_router
from schemas.task_schemas import SubTask, TaskPlan

logger = logging.getLogger("orchestrator.workflow.planner")


PLANNER_SYSTEM_PROMPT = """You are the Lead Planning Agent in an Enterprise Multi-Agent Swarm.
Your job is to analyze the user's high-level objective (or document analysis request) and decompose it
into 2 to 6 independent, highly-parallelizable sub-tasks.

Guidelines:
1. Ensure subtasks are mutually exclusive and completely cover the objective.
2. For document extraction tasks:
   - Split by section or page ranges (e.g. 'Financial Statements', 'Notes & Disclosures', 'Legal Covenants').
   - Set worker_type to 'document_extractor'.
3. For research, code, or quantitative tasks:
   - Split by technical domain or hypothesis.
   - Set worker_type to 'code_analyst' or 'general'.
4. Provide clear, self-contained descriptions for each worker so it can execute autonomously in its sandbox.
5. Always copy the relevant raw document text, excerpt, data, or context into the `task_input` field of each subtask so the worker sandbox has full access to the required facts and numbers.
"""


class PlannerAgent:
    async def plan(self, objective: str) -> TaskPlan:
        """Decompose objective into parallel sub-tasks."""
        if not model_router.has_configured_provider():
            # Fallback mock plan for local run
            logger.info("[Planner] OpenAI endpoint not set, generating mock plan.")
            return TaskPlan(
                plan_rationale="Mock plan for local development.",
                tasks=[
                    SubTask(
                        id="task-1",
                        title="Analyze primary scope and metadata",
                        description=f"Inspect main requirements for: {objective[:100]}",
                        worker_type="general",
                        task_input=f"Analyze requirements for: {objective[:100]}",
                    ),
                    SubTask(
                        id="task-2",
                        title="Extract quantitative entities and tables",
                        description="Extract tabular data, numerical metrics, and dates.",
                        worker_type="document_extractor",
                        task_input="Extract tabular data, numerical metrics, and dates.",
                    ),
                    SubTask(
                        id="task-3",
                        title="Validate constraints and audit rules",
                        description="Check reconciliation rules and compliance boundaries.",
                        worker_type="code_analyst",
                        task_input="Check reconciliation rules and compliance boundaries.",
                    ),
                ],
            )

        response = await model_router.call(
            "planner",
            lambda client, deployment: client.beta.chat.completions.parse(
                model=deployment,
                messages=[
                    {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
                    {"role": "user", "content": f"Decompose this objective into parallel sub-tasks:\n\n{objective}"},
                ],
                response_format=TaskPlan,
            ),
        )
        return response.choices[0].message.parsed
