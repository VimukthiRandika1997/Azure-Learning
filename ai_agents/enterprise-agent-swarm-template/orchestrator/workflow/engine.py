"""Swarm Workflow Engine — Coordinates parallel fan-out, fan-in, review loops, and synthesis."""

import asyncio
import logging
from typing import Any, AsyncGenerator, Callable, Dict, List, Optional

from config import settings
from observability import trace_span
from sandbox_manager import SandboxManager
from schemas.task_schemas import (
    ReviewDecision,
    SubTask,
    SwarmResult,
    TaskPlan,
    WorkerFinding,
)
from workflow.planner import PlannerAgent
from workflow.reviewer import ReviewerAgent
from workflow.synthesizer import SynthesizerAgent

logger = logging.getLogger("orchestrator.workflow.engine")


class SwarmWorkflowEngine:
    def __init__(self, sandbox_manager: SandboxManager):
        self.sandbox_manager = sandbox_manager
        self.planner = PlannerAgent()
        self.reviewer = ReviewerAgent()
        self.synthesizer = SynthesizerAgent()

    async def execute(
        self,
        objective: str,
        event_callback: Optional[Callable[[Dict[str, Any]], Any]] = None,
    ) -> SwarmResult:
        """Run the end-to-end swarm lifecycle."""
        async def _emit(event_type: str, data: Dict[str, Any]):
            logger.info(f"[SwarmEvent] {event_type}: {list(data.keys())}")
            if event_callback:
                if asyncio.iscoroutinefunction(event_callback):
                    await event_callback({"type": event_type, "data": data})
                else:
                    event_callback({"type": event_type, "data": data})

        with trace_span("swarm.workflow", objective=objective):
            await _emit("workflow_started", {"objective": objective})

            # Stage 1: Planning
            await _emit("planning_started", {"objective": objective})
            plan: TaskPlan = await self.planner.plan(objective)
            await _emit("planning_completed", {"plan": plan.model_dump()})

            all_findings: List[WorkerFinding] = []
            current_wave = 1
            max_waves = settings.max_review_waves
            approved = False
            review_decision: Optional[ReviewDecision] = None
            total_sandboxes = 0

            current_tasks = plan.tasks

            # Stage 2: Parallel Wave Execution & Reviewer Loop
            while current_wave <= max_waves and not approved:
                await _emit(
                    "wave_started",
                    {"wave": current_wave, "task_count": len(current_tasks)},
                )

                # Fan-out: execute sub-tasks concurrently across ephemeral sandboxes
                async def _run_subtask(st: SubTask) -> WorkerFinding:
                    base_input = getattr(st, "task_input", "") or ""
                    if objective not in base_input:
                        st.task_input = f"{base_input}\n\n[Source Document / Context]:\n{objective}".strip()
                    await _emit("sandbox_provisioning", {"subtask_id": st.id, "title": st.title})
                    finding = await self.sandbox_manager.execute_subtask(st)
                    await _emit(
                        "sandbox_completed",
                        {"subtask_id": st.id, "status": finding.status, "confidence": finding.confidence},
                    )
                    return finding

                wave_findings = await asyncio.gather(*[_run_subtask(t) for t in current_tasks])
                total_sandboxes += len(current_tasks)
                all_findings.extend(wave_findings)

                # Fan-in: Reviewer audits results
                await _emit("review_started", {"wave": current_wave})
                review_decision = await self.reviewer.review(
                    objective=objective,
                    findings=all_findings,
                    current_wave=current_wave,
                    max_waves=max_waves,
                )
                await _emit("review_completed", {"decision": review_decision.model_dump()})

                if review_decision.approved:
                    approved = True
                else:
                    if review_decision.suggested_followup_tasks and current_wave < max_waves:
                        current_tasks = review_decision.suggested_followup_tasks
                        current_wave += 1
                    else:
                        break

            # Stage 3: Synthesis
            await _emit("synthesis_started", {})
            final_output = await self.synthesizer.synthesize(
                objective=objective,
                findings=all_findings,
                review_rationale=review_decision.rationale if review_decision else "Approved",
            )
            await _emit("synthesis_completed", {"output_preview": final_output[:200]})

            result = SwarmResult(
                objective=objective,
                approved=approved,
                total_waves=current_wave,
                total_sandboxes_used=total_sandboxes,
                findings=all_findings,
                final_output=final_output,
            )
            await _emit("workflow_completed", {"approved": approved, "sandboxes": total_sandboxes})
            return result
