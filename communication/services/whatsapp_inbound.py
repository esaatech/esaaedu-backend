"""Store inbound WhatsApp from Twilio webhook."""

from __future__ import annotations

import logging
import re

from django.db import transaction
from django.utils import timezone

from communication.models import WhatsAppMessage
from communication.services.whatsapp_conversation import get_or_create_conversation, touch_inbound
from communication.services.whatsapp_inbound_routing import route_inbound_whatsapp_to_teacher

logger = logging.getLogger(__name__)

_STOP_RE = re.compile(r"^\s*(stop|unsubscribe|cancel|end|quit)\s*\.?\s*$", re.I)
_START_RE = re.compile(r"^\s*(start|unstop|subscribe)\s*\.?\s*$", re.I)


def _collect_media(request) -> list[dict]:
    items: list[dict] = []
    try:
        n = int(request.POST.get("NumMedia") or 0)
    except (TypeError, ValueError):
        n = 0
    for i in range(n):
        url = (request.POST.get(f"MediaUrl{i}") or "").strip()
        ctype = (request.POST.get(f"MediaContentType{i}") or "").strip()
        if url:
            items.append({"content_type": ctype, "twilio_url": url})
    return items


@transaction.atomic
def store_inbound_whatsapp(
    *,
    message_sid: str,
    parent_phone_e164: str,
    profile_name: str,
    body: str,
    media: list[dict] | None = None,
) -> WhatsAppMessage | None:
    conv, _ = get_or_create_conversation(
        parent_phone_e164=parent_phone_e164,
        profile_name=profile_name,
    )
    if WhatsAppMessage.objects.filter(twilio_message_sid=message_sid).exists():
        return None

    text = body or ""
    if _STOP_RE.match(text):
        conv.opted_out_at = timezone.now()
        conv.save(update_fields=["opted_out_at", "updated_at"])
    elif _START_RE.match(text):
        conv.opted_out_at = None
        conv.save(update_fields=["opted_out_at", "updated_at"])

    msg = WhatsAppMessage.objects.create(
        conversation=conv,
        direction=WhatsAppMessage.Direction.INBOUND,
        twilio_message_sid=message_sid,
        body=text,
        media=media or [],
        sent_by=WhatsAppMessage.SentBy.PARENT,
        status=WhatsAppMessage.DeliveryStatus.RECEIVED,
    )
    touch_inbound(conv)
    try:
        route_inbound_whatsapp_to_teacher(msg.id)
        msg.refresh_from_db()
    except Exception:
        logger.exception("WhatsApp inbound teacher routing failed message_id=%s", msg.id)
    logger.info(
        "WhatsApp inbound stored sid=%s conversation=%s teacher_id=%s",
        message_sid,
        conv.pk,
        msg.teacher_id,
    )
    return msg


def parse_inbound_from_request(request) -> dict:
    return {
        "message_sid": (request.POST.get("MessageSid") or "").strip(),
        "body": request.POST.get("Body") or "",
        "profile_name": (request.POST.get("ProfileName") or "").strip(),
        "media": _collect_media(request),
    }