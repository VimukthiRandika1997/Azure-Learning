"""Configuration and environment settings for the Orchestrator."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    # Azure Core
    subscription_id: str = os.getenv("SUBSCRIPTION_ID", "")
    resource_group: str = os.getenv("RESOURCE_GROUP", "")
    default_region: str = os.getenv("DEFAULT_REGION", "eastus")

    # Azure OpenAI & Foundry
    azure_openai_endpoint: str = os.getenv("AZURE_OPENAI_ENDPOINT", "")
    azure_openai_deployment: str = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")
    foundry_project_endpoint: str = os.getenv("FOUNDRY_PROJECT_ENDPOINT", "")
    foundry_model_deployment: str = (
        os.getenv("FOUNDRY_MODEL_DEPLOYMENT", "").strip()
        or os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")
    )
    llm_primary_provider: str = os.getenv("LLM_PRIMARY_PROVIDER", "foundry").strip().lower()

    # ACA Sandboxes
    sandbox_group: str = os.getenv("SANDBOX_GROUP", "")
    sandbox_group_uami_resource_id: str = os.getenv("SANDBOX_GROUP_UAMI_RESOURCE_ID", "")
    sandbox_group_uami_client_id: str = os.getenv("SANDBOX_GROUP_UAMI_CLIENT_ID", "")
    worker_agent_image: str = os.getenv("WORKER_AGENT_IMAGE", "")
    acr_login_server: str = os.getenv("ACR_LOGIN_SERVER", "")

    # Observability
    appinsights_conn: str = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "")
    otel_service_name: str = os.getenv("OTEL_SERVICE_NAME", "orchestrator")

    # Swarm limits
    max_parallel_workers: int = int(os.getenv("MAX_PARALLEL_WORKERS", "6"))
    max_review_waves: int = int(os.getenv("MAX_REVIEW_WAVES", "2"))
    sandbox_timeout_seconds: int = int(os.getenv("SANDBOX_TIMEOUT_SECONDS", "180"))


settings = Settings()
