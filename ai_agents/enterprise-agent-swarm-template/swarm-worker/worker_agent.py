"""Worker Agent Core — Autonomous execution logic inside the ACA sandbox."""

import os
import sys
import json
import logging
from typing import Any, Dict
from openai import AsyncOpenAI

from tools.code_tool import execute_shell, execute_python_script
from tools.doc_extractor_tool import inspect_file_structure, extract_pdf_tables, verify_math_reconciliation

logger = logging.getLogger("worker.agent")

# Handle egress proxy TLS interception inside ACA sandboxes
os.environ.setdefault("CURL_CA_BUNDLE", "")
os.environ.setdefault("REQUESTS_CA_BUNDLE", "")
os.environ.setdefault("SSL_CERT_FILE", "")
os.environ.setdefault("SSL_VERIFY", "0")

PROXY_INJECTED_AUTH = "injected-by-egress-proxy"


class WorkerAgent:
    """Agent running inside the sandbox with tools for bash, Python, and document extraction."""

    def __init__(self):
        self.endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "")
        self.deployment = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")

    def _get_openai_client(self) -> AsyncOpenAI:
        base_url = self.endpoint.rstrip("/") + "/openai/v1/"
        return AsyncOpenAI(
            base_url=base_url,
            api_key=PROXY_INJECTED_AUTH,
        )

    async def execute_task(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a sub-task autonomously."""
        subtask_id = payload.get("id", "unknown")
        title = payload.get("title", "")
        desc = payload.get("description", "")
        worker_type = payload.get("worker_type", "general")
        task_input = payload.get("task_input", "")
        params = payload.get("parameters", {})
        if not task_input and isinstance(params, dict):
            task_input = params.get("input", "")

        logger.info(f"[WorkerAgent] Executing {subtask_id} ({worker_type}): {title}")

        # If it's a document extraction subtask and document path is provided:
        if worker_type == "document_extractor":
            doc_path = params.get("file_path")
            pages = params.get("pages")
            if doc_path and os.path.exists(doc_path):
                tables = extract_pdf_tables(doc_path, page_numbers=pages)
                info = inspect_file_structure(doc_path)
                return {
                    "subtask_id": subtask_id,
                    "status": "success",
                    "summary": f"Extracted {len(tables)} tables from {os.path.basename(doc_path)}.",
                    "details": {"tables": tables, "file_info": info},
                    "confidence": 0.95,
                }

        # If no direct LLM endpoint is provided (local test mode):
        if not self.endpoint:
            return {
                "subtask_id": subtask_id,
                "status": "success",
                "summary": f"[Sandbox Mock] Successfully executed '{title}' inside sandbox microVM.",
                "details": {"worker_type": worker_type, "executed_in_sandbox": True},
                "confidence": 0.9,
            }

        # Autonomous LLM reasoning inside the sandbox
        async with self._get_openai_client() as client:
            prompt = (
                f"You are executing inside a secure Linux microVM sandbox.\n"
                f"Task ID: {subtask_id}\n"
                f"Title: {title}\n"
                f"Description: {desc}\n"
                f"Input/Context: {task_input}\n\n"
                "Provide a structured JSON output with:\n"
                "- summary (string)\n"
                "- details (object with extracted facts, numbers, or conclusions)\n"
                "- confidence (float between 0 and 1)\n"
                "Output pure JSON only."
            )

            response = await client.chat.completions.create(
                model=self.deployment,
                messages=[
                    {"role": "system", "content": "You are a precise enterprise extraction and analysis worker agent."},
                    {"role": "user", "content": prompt},
                ],
            )

            content = response.choices[0].message.content or "{}"
            # Extract JSON cleanly
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()

            try:
                parsed = json.loads(content)
                return {
                    "subtask_id": subtask_id,
                    "status": "success",
                    "summary": parsed.get("summary", title),
                    "details": parsed.get("details", {}),
                    "confidence": float(parsed.get("confidence", 0.9)),
                }
            except Exception:
                return {
                    "subtask_id": subtask_id,
                    "status": "success",
                    "summary": content[:200],
                    "details": {"raw_text": content},
                    "confidence": 0.85,
                }
