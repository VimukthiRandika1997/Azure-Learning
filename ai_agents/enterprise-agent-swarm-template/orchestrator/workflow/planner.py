"""Planner Agent — Decomposes complex objectives into structured parallel subtasks."""

import json
import logging
from typing import Optional
from openai import AsyncAzureOpenAI
from azure.identity import DefaultAzureCredential, get_bearer_token_provider

from config import settings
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
    def __init__(self):
        self.endpoint = settings.azure_openai_endpoint
        self.deployment = settings.azure_openai_deployment
        self._client = None

    def _get_client(self) -> Optional[AsyncAzureOpenAI]:
        if not self.endpoint:
            return None
        if self._client is None:
            token_provider = get_bearer_token_provider(
                DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
            )
            self._client = AsyncAzureOpenAI(
                azure_endpoint=self.endpoint,
                azure_ad_token_provider=token_provider,
                api_version="2024-10-21",
            )
        return self._client

    async def plan(self, objective: str) -> TaskPlan:
        """Decompose objective into parallel sub-tasks."""
        client = self._get_client()
        if not client:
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

        response = await client.beta.chat.completions.parse(
            model=self.deployment,
            messages=[
                {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
                {"role": "user", "content": f"Decompose this objective into parallel sub-tasks:\n\n{objective}"},
            ],
            response_format=TaskPlan,
        )
        return response.choices[0].message.parsed
