"""Transactional email through Resend's REST API.

Uses httpx directly (like the Stripe client) so tests can swap in an
``httpx.MockTransport`` through :func:`get_http_client`. With ``EMAIL_DEV_OUTBOX``
set, messages are appended to that file as JSON lines instead of being sent.
"""

import json
import logging
import time
import uuid
from datetime import datetime, timezone

import httpx
from pydantic import BaseModel

from app.core.config import get_settings

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com"
MAX_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 1.0


class EmailMessage(BaseModel):
    to: str
    subject: str
    text: str
    html: str


def get_http_client() -> httpx.Client:
    return httpx.Client(base_url=RESEND_API_URL, timeout=15.0)


def email_configured() -> bool:
    """Whether emails can go anywhere (Resend, or the development outbox)."""
    settings = get_settings()
    return bool(settings.resend_api_key or settings.email_dev_outbox)


def send_email(message: EmailMessage) -> bool:
    """Send ``message``; returns False when it could not be sent.

    Runs as a background task, after the response, so failures are logged (never
    with the subject or body: they hold sign-in codes) instead of raised.
    """
    settings = get_settings()
    if settings.email_dev_outbox:
        line = {"sent_at": datetime.now(timezone.utc).isoformat()}
        with open(settings.email_dev_outbox, "a", encoding="utf-8") as outbox:
            outbox.write(json.dumps(line | message.model_dump()) + "\n")
        return True
    if not settings.resend_api_key:
        logger.error("Email not sent: RESEND_API_KEY is not set")
        return False

    headers = {
        "Authorization": f"Bearer {settings.resend_api_key}",
        # A retry after a lost response must not send the email twice
        "Idempotency-Key": str(uuid.uuid4()),
    }
    payload = {
        "from": settings.email_from,
        "to": [message.to],
        "subject": message.subject,
        "text": message.text,
        "html": message.html,
    }
    error = ""
    with get_http_client() as client:
        for attempt in range(MAX_ATTEMPTS):
            if attempt:
                time.sleep(RETRY_DELAY_SECONDS * attempt)
            try:
                response = client.post("/emails", json=payload, headers=headers)
            except httpx.HTTPError as exc:
                error = type(exc).__name__
                continue
            if response.is_success:
                return True
            error = f"HTTP {response.status_code} {_error_name(response)}"
            if response.status_code != 429 and response.status_code < 500:
                break
    logger.error("Email not sent: Resend request failed (%s)", error)
    return False


def _error_name(response: httpx.Response) -> str:
    """Resend's machine-readable error name; its message can quote the address."""
    try:
        return str(response.json().get("name", ""))
    except (ValueError, AttributeError):
        return ""
