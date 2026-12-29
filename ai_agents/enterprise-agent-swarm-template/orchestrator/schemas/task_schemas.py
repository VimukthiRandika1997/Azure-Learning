"""Pydantic schemas for generic multi-agent task planning and execution."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class SubTask(BaseModel):
    id: str = Field(description="Unique identifier for the sub-task (e.g. task-1)")
    title: str = Field(description="Short title of the task")
    description: str = Field(description="Detailed instructions and objective for the worker agent")
    worker_type: str = Field(default="general", description="Worker specialization: 'general', 'document_extractor', or 'code_analyst'")
    task_input: str = Field(default="", description="Specific document section, query, target data fields, or code input for this task")


class TaskPlan(BaseModel):
    plan_rationale: str = Field(description="Explanation of why this task was split into these sub-tasks")
    tasks: List[SubTask] = Field(description="List of sub-tasks to execute in parallel across sandboxes")


class WorkerFinding(BaseModel):
    subtask_id: str
    status: str = Field(description="'success' or 'failure'")
    summary: str = Field(description="Concise summary of findings or extracted data")
    details: Dict[str, Any] = Field(default_factory=dict, description="Structured data, extracted fields, or code execution output")
    confidence: float = Field(default=1.0, description="Confidence score from 0.0 to 1.0")
    error: Optional[str] = Field(default=None, description="Error message if execution failed")


class ReviewDecision(BaseModel):
    approved: bool = Field(description="True if findings completely satisfy the objective; False if gaps remain")
    rationale: str = Field(description="Detailed evaluation of collected findings against requirements")
    missing_points: List[str] = Field(default_factory=list, description="Specific gaps that must be answered in a follow-up wave")
    suggested_followup_tasks: List[SubTask] = Field(
        default_factory=list,
        description="Follow-up sub-tasks if approved is False (empty if approved)"
    )


class SwarmResult(BaseModel):
    objective: str
    approved: bool
    total_waves: int
    total_sandboxes_used: int
    findings: List[WorkerFinding]
    final_output: str = Field(description="Final consolidated synthesis, report, or structured deliverable")
