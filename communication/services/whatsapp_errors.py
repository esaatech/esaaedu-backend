"""Teacher-facing WhatsApp errors, with ops detail sent to Slack."""

from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.response import Response

from error_alerts import notify_error_alert

logger = logging.getLogger(__name__)

USER_FACING_WHATSAPP_ERROR = "WhatsApp could not be sent right now. Please try again."


def whatsapp_ops_error_response(
    *,
    error_code: str,
    log_message: str,
    user=None,
    endpoint: str = "",
    context: str = "Teacher WhatsApp send",
    http_status: int = status.HTTP_503_SERVICE_UNAVAILABLE,
) -> Response:
    """Return a human-readable error and send the real detail to Slack."""
    try:
        notify_error_alert(
            error_code=error_code,
            log_message=log_message,
            context=context,
            source="WhatsApp",
            user=user,
            endpoint=endpoint,
        )
    except Exception:
        logger.warning("WhatsApp Slack notify failed", exc_info=True)
    return Response(
        {"error": USER_FACING_WHATSAPP_ERROR},
        status=http_status,
    )
