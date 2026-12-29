"""Worker Service — Listens on port 8080 inside the ACA Sandbox."""

import logging
import os
from typing import Any, Dict
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from worker_agent import WorkerAgent

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("worker.service")

app = FastAPI(title="Sandbox Worker Service")
worker_agent = WorkerAgent()


class TaskPayload(BaseModel):
    id: str
    title: str
    description: str
    worker_type: str = "general"
    task_input: str = ""
    parameters: Dict[str, Any] = {}


@app.get("/health")
async def health_check() -> Dict[str, str]:
    return {"status": "ready", "runtime": "aca_sandbox"}


@app.post("/execute")
async def execute_task(payload: TaskPayload) -> Dict[str, Any]:
    try:
        result = await worker_agent.execute_task(payload.model_dump())
        return result
    except Exception as ex:
        logger.error(f"Worker task execution failed: {ex}", exc_info=True)
        return {
            "subtask_id": payload.id,
            "status": "failure",
            "summary": f"Sandbox execution failed: {str(ex)}",
            "error": str(ex),
            "confidence": 0.0,
        }
