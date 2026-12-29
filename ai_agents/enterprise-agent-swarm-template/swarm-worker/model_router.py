"""Foundry-first model routing for the sandbox worker."""

import logging
import os
from typing import Any, Awaitable, Callable, Dict, Tuple, TypeVar

from openai import APIConnectionError, APITimeoutError, AsyncOpenAI

logger = logging.getLogger("worker.model_router")

T = TypeVar("T")
ModelOperation = Callable[[Any, str], Awaitable[T]]
PROXY_INJECTED_AUTH = "injected-by-egress-proxy"


class ModelProviderUnavailable(RuntimeError):
    """Raised when no configured worker model provider can complete a request."""


class WorkerModelRouter:
    """Route worker model calls to Foundry first and Azure OpenAI as fallback."""

    def __init__(self):
        self.primary_provider = os.getenv("LLM_PRIMARY_PROVIDER", "foundry").strip().lower()
        if self.primary_provider not in {"foundry", "azure_openai"}:
            raise ValueError("LLM_PRIMARY_PROVIDER must be either 'foundry' or 'azure_openai'.")

        self.foundry_endpoint = os.getenv("FOUNDRY_PROJECT_ENDPOINT", "").strip()
        self.azure_openai_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "").strip()
        self.azure_openai_deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4o").strip()
        self.foundry_model_deployment = (
            os.getenv("FOUNDRY_MODEL_DEPLOYMENT", "").strip()
            or self.azure_openai_deployment
        )
        self._clients: Dict[str, AsyncOpenAI] = {}

    @property
    def provider_order(self) -> Tuple[str, str]:
        if self.primary_provider == "azure_openai":
            return ("azure_openai", "foundry")
        return ("foundry", "azure_openai")

    def is_configured(self, provider: str) -> bool:
        if provider == "foundry":
            return bool(self.foundry_endpoint and self.foundry_model_deployment)
        if provider == "azure_openai":
            return bool(self.azure_openai_endpoint and self.azure_openai_deployment)
        return False

    def has_configured_provider(self) -> bool:
        return any(self.is_configured(provider) for provider in self.provider_order)

    def _get_client(self, provider: str) -> Tuple[AsyncOpenAI, str]:
        if provider == "foundry":
            endpoint = self.foundry_endpoint.rstrip("/") + "/openai/v1/"
            deployment = self.foundry_model_deployment
        else:
            endpoint = self.azure_openai_endpoint.rstrip("/") + "/openai/v1/"
            deployment = self.azure_openai_deployment

        if provider not in self._clients:
            self._clients[provider] = AsyncOpenAI(
                base_url=endpoint,
                api_key=PROXY_INJECTED_AUTH,
            )
        return self._clients[provider], deployment

    @staticmethod
    def _is_provider_availability_error(error: Exception) -> bool:
        if isinstance(error, (APIConnectionError, APITimeoutError, TimeoutError)):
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
        failures = []

        for index, provider in enumerate(self.provider_order):
            if not self.is_configured(provider):
                logger.info("Worker model provider is not configured", extra={"provider": provider, "stage": stage})
                continue

            client, deployment = self._get_client(provider)
            try:
                response = await operation(client, deployment)
                logger.info(
                    "Worker model request completed",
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
                        for candidate in self.provider_order[index + 1 :]
                        if self.is_configured(candidate)
                    ),
                    None,
                )
                if next_provider:
                    logger.warning(
                        "Worker model provider unavailable; trying fallback",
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
                f"All configured worker model providers failed during '{stage}': {details}"
            ) from failures[-1][1]

        raise ModelProviderUnavailable(
            "No worker model provider is configured. Set a Foundry project endpoint and deployment, "
            "or configure the Azure OpenAI fallback."
        )

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.close()
