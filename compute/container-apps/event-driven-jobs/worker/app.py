"""Single-message Azure Storage Queue worker for an ACA event-driven job."""

from __future__ import annotations

import logging
import os
import sys

from azure.identity import DefaultAzureCredential
from azure.storage.queue import QueueClient


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("queue_worker")


def process_message(content: str) -> None:
    """Perform the application's work for one message.

    Replace this starter implementation with the real business operation.
    Raise an exception when processing fails so the job run fails and the
    message remains available for a later retry.
    """
    logger.info("Processing message payload (%d characters)", len(content))


def required_setting(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Required environment variable {name} is not set")
    return value


def main() -> int:
    storage_account_name = required_setting("AZURE_STORAGE_ACCOUNT_NAME")
    queue_name = required_setting("AZURE_STORAGE_QUEUE_NAME")
    managed_identity_client_id = os.getenv("AZURE_CLIENT_ID")
    visibility_timeout = int(os.getenv("QUEUE_VISIBILITY_TIMEOUT_SECONDS", "3600"))

    if not 1 <= visibility_timeout <= 604800:
        raise ValueError("QUEUE_VISIBILITY_TIMEOUT_SECONDS must be between 1 and 604800")

    credential = DefaultAzureCredential(
        managed_identity_client_id=managed_identity_client_id or None
    )
    queue_client = QueueClient(
        account_url=f"https://{storage_account_name}.queue.core.windows.net",
        queue_name=queue_name,
        credential=credential,
    )

    try:
        messages = queue_client.receive_messages(
            messages_per_page=1,
            visibility_timeout=visibility_timeout,
        )
        message = next(iter(messages), None)

        # A scale event and another execution can race. An empty receive is a
        # successful no-op; the next queue poll will start work if needed.
        if message is None:
            logger.info("No visible message was available; exiting successfully")
            return 0

        try:
            process_message(message.content)
        except Exception:
            logger.exception(
                "Processing failed for message %s; leaving it in the queue",
                message.id,
            )
            return 1

        try:
            queue_client.delete_message(message.id, message.pop_receipt)
        except Exception:
            # Processing may be repeated if acknowledgement fails, so the
            # application's operation should be idempotent.
            logger.exception(
                "Could not delete processed message %s; it may be delivered again",
                message.id,
            )
            return 1

        logger.info(
            "Processed and deleted message %s (dequeue count %s)",
            message.id,
            message.dequeue_count,
        )
        return 0
    finally:
        queue_client.close()
        credential.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        logger.exception("Queue worker could not complete its execution")
        sys.exit(1)
