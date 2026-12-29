"""Local Smoke Test for Swarm Workflow Engine.

Can run entirely locally with mock sandbox executions to verify workflow orchestration,
event streaming, and state machine transitions without deploying to Azure.
"""

import asyncio
import os
import sys

# Add orchestrator to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "orchestrator")))

from sandbox_manager import SandboxManager
from workflow.engine import SwarmWorkflowEngine


async def test_workflow():
    print("--- Starting Local Swarm Workflow Test ---")
    mgr = SandboxManager()
    engine = SwarmWorkflowEngine(mgr)

    async def log_event(event: dict):
        event_type = event.get("type")
        data = event.get("data", {})
        print(f" [Event] {event_type:<22} -> {list(data.keys())}")

    objective = (
        "Extract, reconcile, and audit the 2026 balance sheet, cash flows, and executive risks "
        "from the provided quarterly filing report."
    )

    result = await engine.execute(objective, event_callback=log_event)

    print("\n--- Workflow Execution Result ---")
    print(f"Approved: {result.approved}")
    print(f"Total Waves: {result.total_waves}")
    print(f"Total Sandboxes Provisioned: {result.total_sandboxes_used}")
    print(f"Collected Findings: {len(result.findings)}")
    print("\n--- Final Consolidated Output Preview ---")
    print(result.final_output[:400] + ("..." if len(result.final_output) > 400 else ""))
    print("\n--- Smoke Test Passed Successfully ---")

    await mgr.aclose()


if __name__ == "__main__":
    asyncio.run(test_workflow())
