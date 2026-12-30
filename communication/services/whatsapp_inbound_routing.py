"""
Route inbound WhatsApp to the teacher who sent the latest matching outbound.

Mirrors SMS reply correlation: same conversation, optional max age.
If the latest outbound is Muse/staff (or there is none), leave teacher unset
so the academy inbox / Muse can handle it.
"""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from django.conf import settings

from communication.models import WhatsAppMessage

logger = logging.getLogger(__name__)


def _reply_max_age_seconds() -> int:
    raw = getattr(settings, "COMMUNICATION_WHATSAPP_REPLY_MAX_AGE_SECONDS", 86400)
    try:
        n = int(raw)
    except (TypeError, ValueError):
        n = 86400
    return max(0, n)


def route_inbound_whatsapp_to_teacher(message_id: uuid.UUID) -> None:
    """Assign teacher/course from the latest teacher outbound in this conversation."""
    try:
        msg = WhatsAppMessage.objects.select_related("conversation").get(
            pk=message_id,
            direction=WhatsAppMessage.Direction.INBOUND,
        )
    except WhatsAppMessage.DoesNotExist:
        logger.warning("WhatsApp inbound routing: message %s not found", message_id)
        return

    if msg.teacher_id:
        return

    max_age = _reply_max_age_seconds()
    cutoff = msg.created_at - timedelta(seconds=max_age) if max_age > 0 else None

    latest_outbound = (
        WhatsAppMessage.objects.filter(
            conversation_id=msg.conversation_id,
            direction=WhatsAppMessage.Direction.OUTBOUND,
            created_at__lte=msg.created_at,
        )
        .order_by("-created_at")
        .first()
    )
    if latest_outbound is None:
        return
    if cutoff is not None and latest_outbound.created_at < cutoff:
        return
    if (
        latest_outbound.sent_by != WhatsAppMessage.SentBy.TEACHER
        or latest_outbound.teacher_id is None
    ):
        return

    WhatsAppMessage.objects.filter(pk=msg.pk, teacher_id__isnull=True).update(
        teacher_id=latest_outbound.teacher_id,
        course_id=latest_outbound.course_id,
        course_class_id=latest_outbound.course_class_id,
        in_reply_to_id=latest_outbound.id,
    )
    logger.info(
        "WhatsApp inbound routed message_id=%s -> teacher_id=%s outbound_id=%s",
        message_id,
        latest_outbound.teacher_id,
        latest_outbound.id,
    )
