"""Orchestrator Service — FastAPI REST API & real-time SSE streaming for Agent Swarms."""

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Any, Dict

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field

from config import settings
from observability import setup_telemetry
from model_router import model_router
from sandbox_manager import SandboxManager
from schemas.task_schemas import SwarmResult
from workflow.engine import SwarmWorkflowEngine

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("orchestrator.api")

sandbox_manager = SandboxManager()
workflow_engine = SwarmWorkflowEngine(sandbox_manager)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup & shutdown events."""
    logger.info("Initializing Orchestrator Service...")
    setup_telemetry(settings.appinsights_conn)

    # Pre-warm sandbox disk image in background so first request doesn't wait
    asyncio.create_task(sandbox_manager.prewarm_disk_image())
    yield
    logger.info("Shutting down Orchestrator Service...")
    await sandbox_manager.aclose()
    await model_router.aclose()


app = FastAPI(
    title="Enterprise Multi-Agent Swarm Orchestrator",
    description="Orchestrates hardware-isolated parallel agent swarms on Azure Container Apps Sandboxes",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class SwarmRequest(BaseModel):
    objective: str = Field(description="The primary objective, task, or document extraction instruction")


class DocumentExtractionRequest(BaseModel):
    document_title: str
    document_content_or_url: str
    extraction_instructions: str = Field(
        default="Extract all tabular data, line items, monetary values, and verify mathematical consistency."
    )


@app.get("/", include_in_schema=False)
async def root():
    """Redirect root requests to the interactive Swagger UI docs."""
    return RedirectResponse(url="/docs")


@app.get("/api/health")
async def health_check() -> Dict[str, Any]:
    model_provider = next(
        (
            provider
            for provider in model_router.provider_order
            if model_router.is_configured(provider)
        ),
        None,
    )
    model_deployments = {
        "foundry": settings.foundry_model_deployment,
        "azure_openai": settings.azure_openai_deployment,
    }
    return {
        "status": "healthy",
        "sandbox_group": settings.sandbox_group,
        "region": settings.default_region,
        "model_provider": model_provider or "mock",
        "model_deployment": model_deployments.get(model_provider),
        "max_workers": settings.max_parallel_workers,
    }


@app.get("/api/debug/disk-images")
async def debug_disk_images():
    """Inspect disk images in the sandbox group."""
    client = sandbox_manager._get_group_client()
    if not client:
        return {"status": "no_client"}
    try:
        images = await asyncio.to_thread(lambda: list(client.list_disk_images()))
        return {
            "worker_image": sandbox_manager.worker_image,
            "current_disk_image_id": sandbox_manager._current_disk_image_id,
            "images": [
                {
                    "id": getattr(img, "id", None),
                    "name": getattr(img, "name", None),
                    "status": getattr(img.status, "state", None) if hasattr(img, "status") else None,
                    "labels": getattr(img, "labels", None),
                }
                for img in images
            ],
        }
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/debug/create-disk-image")
async def trigger_create_disk_image(force: bool = False):
    """Explicitly trigger creation and readiness of disk image."""
    try:
        disk_id = await sandbox_manager.ensure_disk_image(force=force)
        return {"status": "success", "disk_image_id": disk_id}
    except Exception as e:
        logger.error(f"Failed to ensure disk image: {e}", exc_info=True)
        return {"status": "error", "error": str(e), "type": type(e).__name__}


@app.post("/api/swarm/execute", response_model=SwarmResult)
async def execute_swarm(request: SwarmRequest):
    """Executes the multi-agent swarm synchronously and returns the complete result."""
    if not request.objective.strip():
        raise HTTPException(status_code=400, detail="Objective must not be empty.")
    try:
        result = await workflow_engine.execute(objective=request.objective)
        return result
    except Exception as ex:
        logger.error(f"Error during swarm execution: {ex}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(ex))


@app.post("/api/extract/document", response_model=SwarmResult)
async def extract_document(request: DocumentExtractionRequest):
    """Specialized endpoint for parallel document data extraction."""
    compound_objective = (
        f"DOCUMENT EXTRACTION TASK:\n"
        f"Document Title: {request.document_title}\n"
        f"Content/Location: {request.document_content_or_url[:500]}...\n\n"
        f"Instructions: {request.extraction_instructions}\n"
        f"Requirement: Shard the document across sections/pages, parse tables, extract fields, "
        f"and execute code in sandbox to verify reconciliation rules."
    )
    return await workflow_engine.execute(objective=compound_objective)


@app.get("/api/swarm/stream")
async def stream_swarm_progress(objective: str):
    """Server-Sent Events (SSE) endpoint streaming real-time swarm orchestration events."""
    if not objective.strip():
        raise HTTPException(status_code=400, detail="Objective must not be empty.")

    async def event_generator():
        queue: asyncio.Queue = asyncio.Queue()

        async def _callback(event: dict):
            await queue.put(event)

        async def _run():
            try:
                res = await workflow_engine.execute(objective=objective, event_callback=_callback)
                await queue.put({"type": "final_result", "data": res.model_dump()})
            except Exception as e:
                await queue.put({"type": "error", "data": {"error": str(e)}})
            finally:
                await queue.put(None)  # Sentinel to finish

        asyncio.create_task(_run())

        while True:
            item = await queue.get()
            if item is None:
                break
            yield f"data: {json.dumps(item)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")
