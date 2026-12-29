"""Synthesizer Agent — Consolidates approved findings into the final structured deliverable."""

import logging
from typing import List, Optional
from openai import AsyncAzureOpenAI
from azure.identity import DefaultAzureCredential, get_bearer_token_provider

from config import settings
from schemas.task_schemas import WorkerFinding

logger = logging.getLogger("orchestrator.workflow.synthesizer")


SYNTHESIZER_SYSTEM_PROMPT = """You are the Lead Synthesizer Agent in an Enterprise Multi-Agent Swarm.
Your responsibility is to take all approved findings from parallel sandbox workers and produce a coherent,
high-fidelity, production-grade deliverable.

Guidelines:
1. Synthesize all extracted facts, tables, metrics, or answers without losing precision.
2. Structure the output clearly using Markdown headers, bullet points, and tables.
3. Highlight any residual anomalies or reconciliation audit notes.
4. Output professional, publication-ready enterprise analysis.
"""


class SynthesizerAgent:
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

    async def synthesize(self, objective: str, findings: List[WorkerFinding], review_rationale: str) -> str:
        """Consolidate findings into a final report/markdown document."""
        client = self._get_client()
        if not client:
            return (
                f"# Executive Summary: {objective}\n\n"
                f"**Reviewer Rationale:** {review_rationale}\n\n"
                "## Consolidated Findings\n"
                + "\n".join([f"- **{f.subtask_id}**: {f.summary}" for f in findings])
            )

        findings_blob = "\n\n".join(
            [
                f"### Finding from Subtask {f.subtask_id}\n"
                f"**Status:** {f.status} (Confidence: {f.confidence})\n"
                f"**Summary:** {f.summary}\n"
                f"**Details:** {f.details}\n"
                for f in findings
            ]
        )

        user_content = (
            f"Objective:\n{objective}\n\n"
            f"Reviewer Evaluation:\n{review_rationale}\n\n"
            f"Approved Findings:\n{findings_blob}\n\n"
            "Produce the final consolidated report."
        )

        response = await client.chat.completions.create(
            model=self.deployment,
            messages=[
                {"role": "system", "content": SYNTHESIZER_SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
        )
        return response.choices[0].message.content or ""
