"""Twilio WhatsApp send + helpers."""

from __future__ import annotations

import logging

from django.conf import settings
from twilio.rest import Client

from communication.services.phone import normalize_to_e164, strip_whatsapp_prefix
from communication.services.twilio_sms import TwilioNotConfiguredError, get_twilio_credentials

logger = logging.getLogger(__name__)


def get_twilio_whatsapp_from() -> str:
    raw = (getattr(settings, "TWILIO_WHATSAPP_FROM", None) or "").strip()
    if not raw:
        raise TwilioNotConfiguredError("TWILIO_WHATSAPP_FROM must be set")
    if raw.lower().startswith("whatsapp:"):
        inner = strip_whatsapp_prefix(raw)
        return f"whatsapp:{normalize_to_e164(inner)}"
    return f"whatsapp:{normalize_to_e164(raw)}"


def whatsapp_status_callback_url() -> str:
    base = (getattr(settings, "TWILIO_WEBHOOK_PUBLIC_BASE_URL", None) or "").strip().rstrip("/")
    if not base:
        return ""
    return f"{base}/api/webhooks/twilio/whatsapp/status/"


def send_whatsapp(
    *,
    to_e164: str,
    body: str = "",
    content_sid: str = "",
    content_variables: dict | None = None,
) -> tuple[str, str]:
    """
    Send WhatsApp via Twilio Messages API.
    Returns (message_sid, initial_status).
    """
    sid, token, _ = get_twilio_credentials()
    from_addr = get_twilio_whatsapp_from()
    to_addr = to_e164 if to_e164.lower().startswith("whatsapp:") else f"whatsapp:{normalize_to_e164(to_e164)}"

    client = Client(sid, token)
    kwargs: dict = {"to": to_addr, "from_": from_addr}
    status_cb = whatsapp_status_callback_url()
    if status_cb:
        kwargs["status_callback"] = status_cb

    if content_sid:
        kwargs["content_sid"] = content_sid
        if content_variables:
            import json

            kwargs["content_variables"] = json.dumps(content_variables)
    else:
        kwargs["body"] = body

    msg = client.messages.create(**kwargs)
    initial_status = (getattr(msg, "status", None) or "").strip().lower()[:24]
    return msg.sid, initial_status or "queued"