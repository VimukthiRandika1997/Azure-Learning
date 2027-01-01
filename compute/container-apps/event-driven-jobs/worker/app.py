"""Single-message Azure Storage Queue worker for an ACA event-driven job."""

from __future__ import annotations

import base64
import json
import logging
import os
import random
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Event, Lock, Thread
from typing import Any

from azure.identity import DefaultAzureCredential
from azure.storage.queue import QueueClient


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("queue_worker")

MAX_WORK_MESSAGE_BYTES = 40 * 1024
MAX_POISON_ENVELOPE_BYTES = 60 * 1024
MAX_FAILURE_REASON_LENGTH = 500


class PermanentMessageError(ValueError):
    """Raised when a message cannot succeed through another delivery."""


@dataclass(frozen=True)
class WorkerSettings:
    storage_account_name: str
    queue_name: str
    poison_queue_name: str
    managed_identity_client_id: str | None
    visibility_timeout_seconds: int
    max_dequeue_count: int
    retry_base_delay_seconds: int
    retry_max_delay_seconds: int


def log_event(level: int, event: str, **fields: Any) -> None:
    logger.log(level, json.dumps({"event": event, **fields}, default=str, separators=(",", ":")))


def required_setting(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Required environment variable {name} is not set")
    return value


def integer_setting(name: str, default: int, minimum: int, maximum: int) -> int:
    raw_value = os.getenv(name, str(default))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def load_settings() -> WorkerSettings:
    settings = WorkerSettings(
        storage_account_name=required_setting("AZURE_STORAGE_ACCOUNT_NAME"),
        queue_name=required_setting("AZURE_STORAGE_QUEUE_NAME"),
        poison_queue_name=required_setting("AZURE_STORAGE_POISON_QUEUE_NAME"),
        managed_identity_client_id=os.getenv("AZURE_CLIENT_ID") or None,
        visibility_timeout_seconds=integer_setting(
            "QUEUE_VISIBILITY_TIMEOUT_SECONDS", 120, 15, 604800
        ),
        max_dequeue_count=integer_setting("MESSAGE_MAX_DEQUEUE_COUNT", 5, 1, 100),
        retry_base_delay_seconds=integer_setting(
            "MESSAGE_RETRY_BASE_DELAY_SECONDS", 30, 1, 604800
        ),
        retry_max_delay_seconds=integer_setting(
            "MESSAGE_RETRY_MAX_DELAY_SECONDS", 900, 1, 604800
        ),
    )
    if settings.retry_base_delay_seconds > settings.retry_max_delay_seconds:
        raise ValueError(
            "MESSAGE_RETRY_BASE_DELAY_SECONDS cannot exceed "
            "MESSAGE_RETRY_MAX_DELAY_SECONDS"
        )
    if settings.queue_name == settings.poison_queue_name:
        raise ValueError("The work queue and poison queue must have different names")
    return settings


def parse_work_message(content: str) -> dict[str, Any]:
    if len(content.encode("utf-8")) > MAX_WORK_MESSAGE_BYTES:
        raise PermanentMessageError(
            f"Message exceeds the {MAX_WORK_MESSAGE_BYTES}-byte application limit"
        )

    try:
        message = json.loads(content)
    except json.JSONDecodeError as exc:
        raise PermanentMessageError("Message is not valid JSON") from exc

    if not isinstance(message, dict):
        raise PermanentMessageError("Message must be a JSON object")

    message_id = message.get("messageId")
    message_type = message.get("messageType")
    schema_version = message.get("schemaVersion")
    correlation_id = message.get("correlationId")
    if not isinstance(message_id, str) or not message_id.strip():
        raise PermanentMessageError("messageId must be a non-empty string")
    if not isinstance(message_type, str) or not message_type.strip():
        raise PermanentMessageError("messageType must be a non-empty string")
    if (
        isinstance(schema_version, bool)
        or not isinstance(schema_version, int)
        or schema_version != 1
    ):
        raise PermanentMessageError("schemaVersion must be the supported version 1")
    if not isinstance(correlation_id, str) or not correlation_id.strip():
        raise PermanentMessageError("correlationId must be a non-empty string")
    if "payload" not in message:
        raise PermanentMessageError("payload is required")

    return message


def process_business_message(message: dict[str, Any]) -> None:
    """Replace this starter operation with the idempotent business action.

    Use messageId as the idempotency key at the business system. Do not log the
    payload because it can contain sensitive data.
    """
    payload = message["payload"]
    log_event(
        logging.INFO,
        "business_message_received",
        messageId=message["messageId"],
        messageType=message["messageType"],
        schemaVersion=message["schemaVersion"],
        correlationId=message["correlationId"],
        payloadType=type(payload).__name__,
    )


class MessageVisibilityLease:
    """Renews a received message's invisibility while business work runs."""

    def __init__(self, queue_client: QueueClient, message: Any, visibility_timeout: int):
        self._queue_client = queue_client
        self._message = message
        self._visibility_timeout = visibility_timeout
        self._interval = max(5, min(60, visibility_timeout // 3))
        self._stop_event = Event()
        self._lost_event = Event()
        self._receipt_lock = Lock()
        self._pop_receipt = message.pop_receipt
        self._thread = Thread(target=self._renew, name="queue-lease-renewal", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _renew(self) -> None:
        while not self._stop_event.wait(self._interval):
            with self._receipt_lock:
                current_receipt = self._pop_receipt
            try:
                result = self._queue_client.update_message(
                    self._message.id,
                    current_receipt,
                    visibility_timeout=self._visibility_timeout,
                )
                with self._receipt_lock:
                    self._pop_receipt = result.pop_receipt
            except Exception as exc:
                self._lost_event.set()
                self._stop_event.set()
                log_event(
                    logging.ERROR,
                    "message_visibility_lease_renewal_failed",
                    sourceMessageId=self._message.id,
                    failureType=type(exc).__name__,
                    failureReason=safe_failure_reason(exc),
                )
                return

    def stop(self) -> tuple[str, bool]:
        self._stop_event.set()
        if self._thread.is_alive():
            self._thread.join()
        with self._receipt_lock:
            return self._pop_receipt, self._lost_event.is_set()


def safe_failure_reason(error: Exception) -> str:
    return str(error).replace("\n", " ")[:MAX_FAILURE_REASON_LENGTH]


def retry_delay_seconds(attempt: int, settings: WorkerSettings) -> int:
    exponent = min(max(attempt - 1, 0), 30)
    base_delay = min(
        settings.retry_base_delay_seconds * (2**exponent),
        settings.retry_max_delay_seconds,
    )
    return max(
        1,
        min(
            settings.retry_max_delay_seconds,
            round(base_delay * random.uniform(0.8, 1.2)),
        ),
    )


def poison_message_content(
    original_content: str,
    source_message_id: str,
    dequeue_count: int,
    error: Exception,
) -> tuple[str, str]:
    poison_envelope = {
        "poisonVersion": 1,
        "sourceQueueMessageId": source_message_id,
        "dequeueCount": dequeue_count,
        "failedAtUtc": datetime.now(timezone.utc).isoformat(),
        "failureType": type(error).__name__,
        "failureReason": safe_failure_reason(error),
        "originalContentBase64": base64.b64encode(original_content.encode("utf-8")).decode(
            "ascii"
        ),
    }
    encoded_envelope = json.dumps(poison_envelope, separators=(",", ":"))
    if len(encoded_envelope.encode("utf-8")) <= MAX_POISON_ENVELOPE_BYTES:
        return encoded_envelope, "diagnostic-envelope"

    # Keep oversized queue messages intact. Their diagnostic details are in the
    # structured log event correlated by poisonQueueMessageId.
    return original_content, "original-content"


def quarantine_message(
    work_queue: QueueClient,
    poison_queue: QueueClient,
    message: Any,
    pop_receipt: str,
    error: Exception,
) -> int:
    poison_content, poison_format = poison_message_content(
        message.content,
        message.id,
        message.dequeue_count,
        error,
    )
    try:
        poison_copy = poison_queue.send_message(poison_content)
    except Exception as exc:
        log_event(
            logging.ERROR,
            "poison_queue_write_failed",
            sourceMessageId=message.id,
            dequeueCount=message.dequeue_count,
            failureType=type(exc).__name__,
            failureReason=safe_failure_reason(exc),
        )
        return 1

    log_event(
        logging.WARNING,
        "message_quarantined",
        sourceMessageId=message.id,
        poisonQueueMessageId=poison_copy.id,
        dequeueCount=message.dequeue_count,
        poisonFormat=poison_format,
        failureType=type(error).__name__,
        failureReason=safe_failure_reason(error),
    )
    try:
        work_queue.delete_message(message.id, pop_receipt)
    except Exception as exc:
        # Copy-then-delete is not atomic. A duplicate poison copy is possible
        # if this delete fails; sourceMessageId is recorded for reconciliation.
        log_event(
            logging.ERROR,
            "quarantined_source_delete_failed",
            sourceMessageId=message.id,
            poisonQueueMessageId=poison_copy.id,
            failureType=type(exc).__name__,
            failureReason=safe_failure_reason(exc),
        )
        return 1
    return 0


def handle_received_message(
    work_queue: QueueClient,
    poison_queue: QueueClient,
    message: Any,
    settings: WorkerSettings,
) -> int:
    lease = MessageVisibilityLease(
        work_queue,
        message,
        settings.visibility_timeout_seconds,
    )
    lease.start()
    try:
        try:
            work_message = parse_work_message(message.content)
            process_business_message(work_message)
        except PermanentMessageError as exc:
            pop_receipt, lease_lost = lease.stop()
            if lease_lost:
                log_event(
                    logging.ERROR,
                    "message_lease_lost_before_quarantine",
                    sourceMessageId=message.id,
                )
                return 1
            return quarantine_message(
                work_queue,
                poison_queue,
                message,
                pop_receipt,
                exc,
            )
        except Exception as exc:
            pop_receipt, lease_lost = lease.stop()
            if lease_lost:
                log_event(
                    logging.ERROR,
                    "message_lease_lost_after_processing_failure",
                    sourceMessageId=message.id,
                    dequeueCount=message.dequeue_count,
                    failureType=type(exc).__name__,
                )
                return 1

            if message.dequeue_count >= settings.max_dequeue_count:
                return quarantine_message(
                    work_queue,
                    poison_queue,
                    message,
                    pop_receipt,
                    exc,
                )

            delay = retry_delay_seconds(message.dequeue_count, settings)
            try:
                work_queue.update_message(
                    message.id,
                    pop_receipt,
                    visibility_timeout=delay,
                )
            except Exception as update_error:
                log_event(
                    logging.ERROR,
                    "message_retry_schedule_failed",
                    sourceMessageId=message.id,
                    dequeueCount=message.dequeue_count,
                    intendedDelaySeconds=delay,
                    failureType=type(update_error).__name__,
                    failureReason=safe_failure_reason(update_error),
                )
                return 1

            log_event(
                logging.ERROR,
                "message_processing_retry_scheduled",
                sourceMessageId=message.id,
                messageId=best_effort_message_id(message.content),
                correlationId=best_effort_correlation_id(message.content),
                dequeueCount=message.dequeue_count,
                maxDequeueCount=settings.max_dequeue_count,
                retryDelaySeconds=delay,
                failureType=type(exc).__name__,
                failureReason=safe_failure_reason(exc),
            )
            # Record the failed execution for alerting. The queue owns retry timing.
            return 1

        pop_receipt, lease_lost = lease.stop()
        if lease_lost:
            log_event(
                logging.ERROR,
                "message_lease_lost_after_processing_success",
                sourceMessageId=message.id,
                messageId=work_message["messageId"],
                correlationId=work_message["correlationId"],
            )
            return 1

        try:
            work_queue.delete_message(message.id, pop_receipt)
        except Exception as exc:
            log_event(
                logging.ERROR,
                "processed_message_delete_failed",
                sourceMessageId=message.id,
                messageId=work_message["messageId"],
                correlationId=work_message["correlationId"],
                failureType=type(exc).__name__,
                failureReason=safe_failure_reason(exc),
            )
            return 1

        log_event(
            logging.INFO,
            "message_processed_and_deleted",
            sourceMessageId=message.id,
            messageId=work_message["messageId"],
            correlationId=work_message["correlationId"],
            dequeueCount=message.dequeue_count,
        )
        return 0
    finally:
        lease.stop()


def best_effort_message_id(content: str) -> str | None:
    try:
        value = json.loads(content).get("messageId")
        return value if isinstance(value, str) else None
    except (json.JSONDecodeError, AttributeError):
        return None


def best_effort_correlation_id(content: str) -> str | None:
    try:
        value = json.loads(content).get("correlationId")
        return value if isinstance(value, str) else None
    except (json.JSONDecodeError, AttributeError):
        return None


def main() -> int:
    settings = load_settings()
    credential = DefaultAzureCredential(
        managed_identity_client_id=settings.managed_identity_client_id
    )
    account_url = f"https://{settings.storage_account_name}.queue.core.windows.net"
    work_queue = QueueClient(
        account_url=account_url,
        queue_name=settings.queue_name,
        credential=credential,
    )
    poison_queue = QueueClient(
        account_url=account_url,
        queue_name=settings.poison_queue_name,
        credential=credential,
    )

    try:
        messages = work_queue.receive_messages(
            messages_per_page=1,
            visibility_timeout=settings.visibility_timeout_seconds,
        )
        message = next(iter(messages), None)
        if message is None:
            log_event(logging.INFO, "no_visible_message")
            return 0

        log_event(
            logging.INFO,
            "message_received",
            sourceMessageId=message.id,
            dequeueCount=message.dequeue_count,
        )
        return handle_received_message(work_queue, poison_queue, message, settings)
    finally:
        work_queue.close()
        poison_queue.close()
        credential.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log_event(
            logging.ERROR,
            "worker_execution_failed",
            failureType=type(exc).__name__,
            failureReason=safe_failure_reason(exc),
        )
        sys.exit(1)
