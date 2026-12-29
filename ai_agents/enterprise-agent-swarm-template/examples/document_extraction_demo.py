"""Example Client: Parallel Enterprise Document Data Extraction using Agent Swarms.

Demonstrates:
1. Submitting a multi-page enterprise financial/loan dossier for parallel extraction.
2. Watching the Planner decompose the document across specialized sandbox workers.
3. Reviewer validating mathematical consistency (e.g. reconciling subtotals against total).
4. Outputting a verified, consolidated extraction dossier.
"""

import asyncio
import json
import os
import sys
import httpx

# Read from env var, CLI argument, or default to deployed Azure endpoint
DEFAULT_REMOTE_URL = "https://agent-swarm-orch.nicesand-827c0454.eastus.azurecontainerapps.io"
ORCHESTRATOR_URL = sys.argv[1] if len(sys.argv) > 1 else os.getenv("ORCHESTRATOR_URL", DEFAULT_REMOTE_URL)


SAMPLE_DOCUMENT_DOSSIER = """
=== COMMERCIAL REAL ESTATE CREDIT PACKET: APEX LOGISTICS HUB ===
[Section 1: Operating Income & Expenses (Page 1-5)]
- Gross Rental Income: $4,500,000
- Common Area Maintenance (CAM): $320,000
- Parking & Ancillary Revenue: $180,000
- Real Estate Taxes: $450,000
- Property Insurance: $120,000
- Maintenance & Repairs: $210,000
- Utilities: $95,000
- Property Management Fees (4%): $200,000

[Section 2: Rent Roll & Tenant Concentration (Page 6-12)]
- Anchor Tenant: Horizon Freight Inc | Lease Expiration: 2032 | Annual Rent: $2,250,000 (50% of GLA)
- Secondary Tenant: AeroSpeed Cargo | Lease Expiration: 2028 | Annual Rent: $1,350,000 (30% of GLA)
- In-line Tenants: Various | Total Annual Rent: $900,000 (20% of GLA)
- Total Occupancy: 96.5%

[Section 3: Requested Loan Terms & Debt Service (Page 13-16)]
- Requested Loan Amount: $32,000,000
- Interest Rate: 6.25% (Amortizing over 30 years)
- Proposed Annual Debt Service: $2,364,000
- Required Minimum Debt Service Coverage Ratio (DSCR): 1.35x
- Actual Underwritten DSCR: 1.66x
"""


async def main():
    print("=" * 70)
    print("Enterprise Document Data Extraction with ACA Agent Swarm")
    print("=" * 70)

    payload = {
        "document_title": "Apex Logistics Hub - Credit Underwriting Dossier",
        "document_content_or_url": SAMPLE_DOCUMENT_DOSSIER,
        "extraction_instructions": (
            "1. Extract all operating income items, operating expenses, and compute Net Operating Income (NOI).\n"
            "2. Extract rent roll metrics and tenant concentration percentages.\n"
            "3. Verify mathematical reconciliation: does Gross Revenues - Expenses equal NOI?\n"
            "4. Verify whether Underwritten DSCR (NOI / Annual Debt Service) meets the 1.35x covenant threshold."
        ),
    }

    async with httpx.AsyncClient(timeout=180.0) as client:
        print("\n[Client] Sending document extraction request to Orchestrator...")
        try:
            response = await client.post(f"{ORCHESTRATOR_URL}/api/extract/document", json=payload)
            response.raise_for_status()
            data = response.json()

            print("\n[Client] Extraction Swarm Completed!")
            print(f"Total Waves: {data['total_waves']}")
            print(f"Total Ephemeral Sandboxes Used: {data['total_sandboxes_used']}")
            print(f"Reviewer Approved: {data['approved']}")

            print("\n" + "=" * 40 + " CONSOLIDATED REPORT " + "=" * 40)
            print(data["final_output"])
            print("=" * 90)

        except httpx.ConnectError:
            print(f"\n[Error] Could not connect to orchestrator at {ORCHESTRATOR_URL}.")
            print("Make sure the orchestrator is running (`uvicorn main:app --port 8000` or deployed).")


if __name__ == "__main__":
    asyncio.run(main())
