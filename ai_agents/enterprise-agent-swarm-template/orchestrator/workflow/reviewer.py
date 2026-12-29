"""Reviewer Agent — Audits worker findings against the objective and drives the reflection loop."""

import logging
from typing import List, Optional

from model_router import model_router
from schemas.task_schemas import ReviewDecision, SubTask, WorkerFinding

logger = logging.getLogger("orchestrator.workflow.reviewer")


REVIEWER_SYSTEM_PROMPT = """You are the Senior Reviewer Agent in an Enterprise Multi-Agent Swarm.
Your task is to critically evaluate findings collected from parallel sandbox workers against the original objective.

Evaluate:
1. Completeness: Did the workers answer all parts of the user objective?
2. Consistency: Are there contradictions between findings from different sandboxes?
3. Accuracy: For data extraction, do figures reconcile (e.g. sums of components equal reported totals)?

Decision Criteria:
- Set approved = True ONLY if all required data is collected and verified.
- Set approved = False IF there are major information gaps, failed tasks, or unresolved contradictions.
- If approved = False, specify missing_points and construct 1 to 3 targeted suggested_followup_tasks
  to resolve the gaps in a subsequent wave. Ensure each followup task contains the relevant document excerpt, data, or context in its task_input field.
"""


class ReviewerAgent:
    async def review(
        self, objective: str, findings: List[WorkerFinding], current_wave: int, max_waves: int
    ) -> ReviewDecision:
        """Evaluate findings. If at max_waves, force approved=True with audit notes."""
        if current_wave >= max_waves:
            return ReviewDecision(
                approved=True,
                rationale=f"Wave limit reached ({current_wave}/{max_waves}). Concluding with available findings.",
                missing_points=[],
                suggested_followup_tasks=[],
            )

        if not model_router.has_configured_provider():
            # Mock review for local testing
            return ReviewDecision(
                approved=True,
                rationale="[Local Mock] Review completed. All findings approved.",
                missing_points=[],
                suggested_followup_tasks=[],
            )

        findings_summary = "\n\n".join(
            [
                f"--- SubTask {f.subtask_id} (Status: {f.status}, Confidence: {f.confidence}) ---\n"
                f"Summary: {f.summary}\nDetails: {f.details}\nError: {f.error}"
                for f in findings
            ]
        )

        user_content = (
            f"Original Objective:\n{objective}\n\n"
            f"Collected Findings (Wave {current_wave}):\n{findings_summary}\n\n"
            "Assess completeness and decide whether follow-up tasks are required."
        )

        response = await model_router.call(
            "reviewer",
            lambda client, deployment: client.beta.chat.completions.parse(
                model=deployment,
                messages=[
                    {"role": "system", "content": REVIEWER_SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
                response_format=ReviewDecision,
            ),
        )
        return response.choices[0].message.parsed
