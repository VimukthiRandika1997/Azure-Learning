"""Synthesizer Agent — Consolidates approved findings into the final structured deliverable."""

import logging
from typing import List

from model_router import model_router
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
    async def synthesize(self, objective: str, findings: List[WorkerFinding], review_rationale: str) -> str:
        """Consolidate findings into a final report/markdown document."""
        if not model_router.has_configured_provider():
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

        response = await model_router.call(
            "synthesizer",
            lambda client, deployment: client.chat.completions.create(
                model=deployment,
                messages=[
                    {"role": "system", "content": SYNTHESIZER_SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
            ),
        )
        return response.choices[0].message.content or ""
