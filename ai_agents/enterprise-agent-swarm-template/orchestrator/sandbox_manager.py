"""Sandbox Manager — Async lifecycle wrapper around Azure Container Apps Sandboxes.

Handles:
- Ephemeral sandbox creation with hardware microVM isolation
- Default-deny L7 egress policy with Entra ID token injection (keyless auth)
- Task dispatch to worker sandbox over private port
- OpenTelemetry trace propagation
- Automatic sandbox teardown and error handling
"""

import asyncio
import logging
import os
import time
import uuid
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

try:
    import httpx
except ImportError:
    httpx = None

from azure.identity import DefaultAzureCredential

logger = logging.getLogger("orchestrator.sandbox_manager")

# Check if SDK is available
try:
    from azure.containerapps.sandbox import (
        AddPortRequest,
        DiskImage,
        EgressHeader,
        EgressHeaderValueRef,
        EgressHostRule,
        EgressManagedIdentityRef,
        EgressPolicy,
        EgressRule,
        EgressRuleAction,
        EgressRuleMatch,
        PortAuthConfig,
        SandboxClient,
        SandboxGroupClient,
        endpoint_for_region,
    )
    _SDK_AVAILABLE = True
except ImportError:
    _SDK_AVAILABLE = False
    logger.warning("azure-containerapps-sandbox SDK not installed. Running in mock/local mode.")

from config import settings
from observability import inject_traceparent, trace_span
from schemas.task_schemas import SubTask, WorkerFinding


class SandboxManager:
    """Manages creation, execution, and cleanup of ACA Sandboxes."""

    def __init__(self):
        self.subscription_id = settings.subscription_id
        self.resource_group = settings.resource_group
        self.region = settings.default_region
        self.sandbox_group = settings.sandbox_group
        self.worker_image = settings.worker_agent_image
        self.uami_resource_id = settings.sandbox_group_uami_resource_id
        self.uami_client_id = settings.sandbox_group_uami_client_id

        self._credential = None
        self._group_client = None
        self._http = httpx.AsyncClient(timeout=httpx.Timeout(120.0)) if httpx is not None else None
        self._current_disk_image_id: Optional[str] = None
        self._disk_lock = asyncio.Lock()
        self._throttle = asyncio.Semaphore(settings.max_parallel_workers)

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()
        if self._group_client:
            await asyncio.to_thread(self._group_client.close)

    def _get_group_client(self):
        if not _SDK_AVAILABLE:
            return None
        if self._group_client is None:
            self._credential = DefaultAzureCredential()
            endpoint = endpoint_for_region(self.region)
            self._group_client = SandboxGroupClient(
                endpoint,
                self._credential,
                subscription_id=self.subscription_id,
                resource_group=self.resource_group,
                sandbox_group=self.sandbox_group,
            )
        return self._group_client

    def _build_egress_policy(self) -> Any:
        """Construct a default-deny egress policy with managed identity token injection."""
        if not _SDK_AVAILABLE:
            return None

        rules: List[EgressRule] = []

        def _inject_identity_header(url: str, audience: str, rule_name: str):
            host = urlparse(url).hostname if url else None
            if not host or not self.uami_resource_id:
                return
            token_ref = EgressHeaderValueRef(
                managed_identity_ref=EgressManagedIdentityRef(
                    identity_type="UserAssigned",
                    identity_resource_id=self.uami_resource_id,
                    resource=audience,
                    format="Bearer {value}",
                )
            )
            rules.append(
                EgressRule(
                    name=rule_name,
                    match=EgressRuleMatch(host=host),
                    action=EgressRuleAction(
                        type="Transform",
                        headers=[EgressHeader(operation="Set", name="Authorization", value_ref=token_ref)],
                    ),
                )
            )

        # Inject Entra tokens for Azure OpenAI & Foundry endpoints
        _inject_identity_header(settings.azure_openai_endpoint, "https://cognitiveservices.azure.com", "aoai-token")
        _inject_identity_header(settings.foundry_project_endpoint, "https://ai.azure.com", "foundry-token")

        # Telemetry allow-list
        host_rules = [
            EgressHostRule(pattern="*.applicationinsights.azure.com", action="Allow"),
            EgressHostRule(pattern="dc.services.visualstudio.com", action="Allow"),
        ]

        return EgressPolicy(
            default_action="Deny",
            traffic_inspection="Full",
            host_rules=host_rules,
            rules=rules,
        )

    async def ensure_disk_image(self, force: bool = False) -> str:
        """Ensure a Ready disk image exists for the worker container image and return its ID."""
        if not force and self._current_disk_image_id:
            return self._current_disk_image_id

        async with self._disk_lock:
            if not force and self._current_disk_image_id:
                return self._current_disk_image_id

            client = self._get_group_client()
            if not client:
                return ""

            if force:
                try:
                    images = await asyncio.to_thread(lambda: list(client.list_disk_images()))
                    for img in images:
                        try:
                            await asyncio.to_thread(client.delete_disk_image, img.id)
                            logger.info(f"[DiskImage] Deleted old disk image: {img.id}")
                        except Exception as del_err:
                            logger.warning(f"[DiskImage] Could not delete disk image {img.id}: {del_err}")
                    self._current_disk_image_id = None
                except Exception as ex:
                    logger.warning(f"[DiskImage] Error cleaning up old disk images: {ex}")
            else:
                # 1. Check existing disk images in the sandbox group
                try:
                    images = await asyncio.to_thread(lambda: list(client.list_disk_images()))
                    for img in images:
                        state = getattr(img.status, "state", None) if img.status else None
                        if state == "Ready":
                            self._current_disk_image_id = img.id
                            logger.info(f"[DiskImage] Reusing ready disk image: {img.id}")
                            return img.id
                except Exception as ex:
                    logger.warning(f"[DiskImage] Failed to list existing disk images: {ex}")

            # 2. Create disk image using v2 endpoint with managed identity
            logger.info(f"[DiskImage] Creating new disk image for {self.worker_image}...")
            body: Dict[str, Any] = {
                "labels": {"source_image": self.worker_image, "created_by": "swarm_orchestrator"},
                "source": {
                    "kind": "registry",
                    "imageUrl": self.worker_image,
                },
            }
            if self.uami_client_id:
                body["source"]["managedIdentityClientId"] = self.uami_client_id

            try:
                raw = await asyncio.to_thread(client._dp_put, f"{client._group_path}/diskimages/v2", body)
                disk = DiskImage._from_dict(raw)
            except Exception as ex:
                logger.warning(f"[DiskImage] v2 create failed, trying begin_create_disk_image fallback: {ex}")
                poller = client.begin_create_disk_image(
                    base_image=self.worker_image,
                    managed_identity_resource_id=self.uami_resource_id,
                    managed_identity_client_id=self.uami_client_id,
                )
                disk = await asyncio.to_thread(poller.result)

            # 3. Wait until ready
            for _ in range(120):
                await asyncio.sleep(2)
                disk = await asyncio.to_thread(client.get_disk_image, disk.id)
                state = getattr(disk.status, "state", None) if disk.status else None
                if state == "Ready":
                    self._current_disk_image_id = disk.id
                    logger.info(f"[DiskImage] Disk image {disk.id} is Ready")
                    return disk.id
                elif state == "Failed":
                    err = getattr(disk.status, "message", None) if disk.status else "unknown error"
                    raise RuntimeError(f"Disk image creation failed: {err}")

            raise TimeoutError("Disk image creation timed out waiting for Ready state")

    async def prewarm_disk_image(self) -> None:
        """Verify connectivity and prepare cached disk image from container image."""
        if not _SDK_AVAILABLE or not self.sandbox_group:
            logger.info("[PreWarm] Skipping disk image pre-warm (running in local/mock mode).")
            return

        try:
            disk_id = await self.ensure_disk_image()
            logger.info(f"[PreWarm] Disk image ready: {disk_id}")
        except Exception as ex:
            logger.warning(f"[PreWarm] Disk image check failed (will try on demand): {ex}")

    async def execute_subtask(self, subtask: SubTask) -> WorkerFinding:
        """Provisions an ephemeral sandbox, executes sub-task, and tears it down."""
        sandbox_name = f"sbx-{subtask.id[:8]}-{uuid.uuid4().hex[:6]}"
        start_time = time.time()

        with trace_span("sandbox.lifecycle", subtask_id=subtask.id, sandbox_name=sandbox_name):
            if not _SDK_AVAILABLE or not self.sandbox_group:
                # Mock execution for local testing
                await asyncio.sleep(1.0)
                return WorkerFinding(
                    subtask_id=subtask.id,
                    status="success",
                    summary=f"[Local Mock] Executed task '{subtask.title}' successfully.",
                    details={"mock_execution": True, "worker_type": subtask.worker_type, "elapsed_s": round(time.time() - start_time, 2)},
                    confidence=0.95,
                )

            async with self._throttle:
                client = self._get_group_client()
                sandbox_client = None

                try:
                    logger.info(f"[{sandbox_name}] Provisioning sandbox for subtask {subtask.id}...")
                    env = {
                        "SUBTASK_ID": subtask.id,
                        "SUBTASK_TITLE": subtask.title,
                        "SUBTASK_DESCRIPTION": subtask.description,
                        "WORKER_TYPE": subtask.worker_type,
                        "AZURE_OPENAI_ENDPOINT": settings.azure_openai_endpoint,
                        "AZURE_OPENAI_DEPLOYMENT": settings.azure_openai_deployment,
                        "FOUNDRY_PROJECT_ENDPOINT": settings.foundry_project_endpoint,
                        "FOUNDRY_MODEL_DEPLOYMENT": settings.foundry_model_deployment,
                        "LLM_PRIMARY_PROVIDER": settings.llm_primary_provider,
                    }
                    if settings.appinsights_conn:
                        env["APPLICATIONINSIGHTS_CONNECTION_STRING"] = settings.appinsights_conn
                        env["OTEL_SERVICE_NAME"] = "swarm-worker"
                        env.update(inject_traceparent())

                    disk_id = await self.ensure_disk_image()
                    if not disk_id:
                        raise RuntimeError("No ready disk image available for sandbox provisioning.")

                    # Provision sandbox with 8080 port exposed
                    poller = client.begin_create_sandbox(
                        disk_id=disk_id,
                        cpu="1.0",
                        memory="2Gi",
                        ports=[AddPortRequest(port=8080, auth=PortAuthConfig(anonymous=True))],
                        environment=env,
                        labels={"task_id": subtask.id, "name": sandbox_name},
                        egress_policy=self._build_egress_policy(),
                    )
                    sandbox_client = await asyncio.to_thread(poller.result)
                    info = await asyncio.to_thread(sandbox_client.get)

                    ports = getattr(info, "ports", None) or []
                    if not ports or not ports[0].url:
                        raise RuntimeError(f"Sandbox {sandbox_name} did not expose an external port.")

                    worker_url = ports[0].url.rstrip("/")
                    logger.info(f"[{sandbox_name}] Sandbox running at {worker_url}. Triggering work...")

                    # Poll or dispatch task to worker HTTP API inside the sandbox
                    payload = {
                        "id": subtask.id,
                        "title": subtask.title,
                        "description": subtask.description,
                        "worker_type": subtask.worker_type,
                        "task_input": getattr(subtask, "task_input", ""),
                        "parameters": {"input": getattr(subtask, "task_input", "")},
                    }

                    # Wait for worker service to be ready and get result
                    result = await self._call_worker_service(worker_url, payload)
                    return result

                except Exception as ex:
                    logger.error(f"[{sandbox_name}] Failed: {ex}", exc_info=True)
                    return WorkerFinding(
                        subtask_id=subtask.id,
                        status="failure",
                        summary=f"Execution error on worker sandbox: {str(ex)}",
                        error=str(ex),
                        confidence=0.0,
                    )
                finally:
                    # Guarantee ephemeral sandbox cleanup
                    if sandbox_client:
                        try:
                            logger.info(f"[{sandbox_name}] Cleaning up sandbox...")
                            await asyncio.to_thread(sandbox_client.delete)
                        except Exception as del_ex:
                            logger.warning(f"[{sandbox_name}] Error deleting sandbox: {del_ex}")

    async def _call_worker_service(self, base_url: str, payload: dict) -> WorkerFinding:
        """Invokes worker service inside sandbox with health polling."""
        ready = False
        for attempt in range(45):  # up to 45 seconds waiting for port routing & uvicorn cold start
            try:
                r = await self._http.get(f"{base_url}/health", timeout=3.0)
                if r.status_code == 200:
                    ready = True
                    logger.info(f"Worker service at {base_url} is ready after {attempt + 1}s.")
                    break
            except Exception:
                await asyncio.sleep(1.0)

        if not ready:
            raise TimeoutError("Worker service inside sandbox failed to become healthy.")

        response = await self._http.post(
            f"{base_url}/execute",
            json=payload,
            timeout=settings.sandbox_timeout_seconds,
        )
        response.raise_for_status()
        data = response.json()
        return WorkerFinding(**data)
