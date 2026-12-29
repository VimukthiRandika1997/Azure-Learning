"""Async Foundry-first model routing with Azure OpenAI fallback."""

import asyncio
import logging
from typing import Any, Awaitable, Callable, Dict, List, Tuple, TypeVar

from azure.core.exceptions import AzureError
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
import httpx
from openai import (
    APIConnectionError,
    APITimeoutError,
    AsyncAzureOpenAI,
    AsyncOpenAI,
)

from config import settings
from observability import trace_span

logger = logging.getLogger("orchestrator.model_router")

T = TypeVar("T")
ModelOperation = Callable[[Any, str], Awaitable[T]]


class _EntraBearerAuth(httpx.Auth):
    """Refresh a Foundry Entra token for each outbound HTTP request."""

    def __init__(self, token_provider: Callable[[], str]):
        self._token_provider = token_provider

    async def async_auth_flow(self, request: httpx.Request):
        token = await asyncio.to_thread(self._token_provider)
        request.headers["Authorization"] = f"Bearer {token}"
        yield request


class ModelProviderUnavailable(RuntimeError):
    """Raised when no configured model provider can complete a request."""


class ModelProviderRouter:
    """Try the preferred provider first, then fail over on provider availability errors."""

    _PROVIDERS = ("foundry", "azure_openai")

    def __init__(self):
        self.primary_provider = settings.llm_primary_provider
        if self.primary_provider not in self._PROVIDERS:
            raise ValueError(
                "LLM_PRIMARY_PROVIDER must be either 'foundry' or 'azure_openai'."
            )
        self._clients: Dict[str, Any] = {}
        self._credentials: List[DefaultAzureCredential] = []

    @property
    def provider_order(self) -> Tuple[str, str]:
        if self.primary_provider == "azure_openai":
            return ("azure_openai", "foundry")
        return self._PROVIDERS

    def is_configured(self, provider: str) -> bool:
        if provider == "foundry":
            return bool(settings.foundry_project_endpoint and settings.foundry_model_deployment)
        if provider == "azure_openai":
            return bool(settings.azure_openai_endpoint and settings.azure_openai_deployment)
        return False

    def has_configured_provider(self) -> bool:
        return any(self.is_configured(provider) for provider in self.provider_order)

    def _get_client(self, provider: str) -> Tuple[Any, str]:
        if provider in self._clients:
            return self._clients[provider]

        credential = DefaultAzureCredential()
        self._credentials.append(credential)

        if provider == "foundry":
            endpoint = settings.foundry_project_endpoint.rstrip("/") + "/openai/v1/"
            token_provider = get_bearer_token_provider(
                credential,
                "https://ai.azure.com/.default",
            )
            http_client = httpx.AsyncClient(
                auth=_EntraBearerAuth(token_provider),
                timeout=httpx.Timeout(600.0, connect=5.0),
            )
            client = AsyncOpenAI(
                base_url=endpoint,
                # httpx auth replaces this placeholder with a refreshed Entra token.
                api_key="entra-token-injected-per-request",
                http_client=http_client,
            )
            deployment = settings.foundry_model_deployment
        else:
            token_provider = get_bearer_token_provider(
                credential,
                "https://cognitiveservices.azure.com/.default",
            )
            client = AsyncAzureOpenAI(
                azure_endpoint=settings.azure_openai_endpoint,
                azure_ad_token_provider=token_provider,
                api_version="2024-10-21",
            )
            deployment = settings.azure_openai_deployment

        self._clients[provider] = (client, deployment)
        return client, deployment

    @staticmethod
    def _is_provider_availability_error(error: Exception) -> bool:
        if isinstance(error, (APIConnectionError, APITimeoutError, AzureError, TimeoutError)):
            return True

        status_code = getattr(error, "status_code", None)
        return status_code in {401, 403, 404, 408, 429} or (
            isinstance(status_code, int) and status_code >= 500
        )

    @staticmethod
    def _error_summary(error: Exception) -> str:
        status_code = getattr(error, "status_code", None)
        if status_code is not None:
            return f"{type(error).__name__} (HTTP {status_code})"
        return type(error).__name__

    async def call(self, stage: str, operation: ModelOperation[T]) -> T:
        failures: List[Tuple[str, Exception]] = []

        for provider in self.provider_order:
            if not self.is_configured(provider):
                logger.info("Model provider is not configured", extra={"provider": provider, "stage": stage})
                continue

            client, deployment = self._get_client(provider)
            try:
                with trace_span("llm.inference", provider=provider, deployment=deployment, stage=stage):
                    response = await operation(client, deployment)
                logger.info(
                    "Model request completed",
                    extra={"provider": provider, "deployment": deployment, "stage": stage},
                )
                return response
            except Exception as error:
                if not self._is_provider_availability_error(error):
                    raise

                failures.append((provider, error))
                next_provider = next(
                    (
                        candidate
                        for candidate in self.provider_order[self.provider_order.index(provider) + 1 :]
                        if self.is_configured(candidate)
                    ),
                    None,
                )
                if next_provider:
                    logger.warning(
                        "Model provider unavailable; trying fallback",
                        extra={
                            "provider": provider,
                            "fallback_provider": next_provider,
                            "stage": stage,
                            "error": self._error_summary(error),
                        },
                    )

        if failures:
            details = ", ".join(
                f"{provider}: {self._error_summary(error)}" for provider, error in failures
            )
            raise ModelProviderUnavailable(
                f"All configured model providers failed during '{stage}': {details}"
            ) from failures[-1][1]

        raise ModelProviderUnavailable(
            "No model provider is configured. Set a Foundry project endpoint and deployment, "
            "or configure the Azure OpenAI fallback."
        )

    async def aclose(self) -> None:
        for client, _ in self._clients.values():
            await client.close()
        for credential in self._credentials:
            credential.close()


model_router = ModelProviderRouter()
