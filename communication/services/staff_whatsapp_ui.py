"""Staff inbox summaries for WhatsApp."""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Max
from django.utils import timezone

from communication.models import WhatsAppConversation, WhatsAppMessage
from communication.services.staff_contact_display import build_student_phone_norm_to_label, lookup_display_name
from communication.services.whatsapp_conversation import conversation_window_open
from communication.services.whatsapp_mode import effective_handler_mode

THREAD_LIMIT = 80


def _preview(body: str, n: int = 80) -> str:
    b = (body or "").replace("\n", " ").strip()
    if len(b) <= n:
        return b
    return b[: n - 1] + "…"


def conversation_thread_summaries(*, recent_limit: int = 25) -> tuple[list[dict], list[dict]]:
    inbound_unread = WhatsAppMessage.objects.filter(
        direction=WhatsAppMessage.Direction.INBOUND,
        read_at__isnull=True,
    )
    unread_by_conv = (
        inbound_unread.values("conversation_id")
        .annotate(
            unread_count=Count("id"),
            last_at=Max("created_at"),
        )
        .order_by("-last_at")[:recent_limit]
    )
    conv_ids = [row["conversation_id"] for row in unread_by_conv]
    conv_map = {
        c.pk: c
        for c in WhatsAppConversation.objects.filter(pk__in=conv_ids)
    }
    norm = build_student_phone_norm_to_label()
    unread_threads = []
    for row in unread_by_conv:
        conv = conv_map.get(row["conversation_id"])
        if not conv:
            continue
        latest = (
            WhatsAppMessage.objects.filter(conversation=conv)
            .order_by("-created_at")
            .first()
        )
        unread_threads.append(_thread_row(conv, latest, row["unread_count"], norm))

    recent_qs = (
        WhatsAppConversation.objects.annotate(last_msg_at=Max("messages__created_at"))
        .filter(last_msg_at__isnull=False)
        .order_by("-last_msg_at")[:recent_limit]
    )
    recent_threads = []
    for conv in recent_qs:
        latest = conv.messages.order_by("-created_at").first()
        unread_count = conv.messages.filter(
            direction=WhatsAppMessage.Direction.INBOUND,
            read_at__isnull=True,
        ).count()
        recent_threads.append(_thread_row(conv, latest, unread_count, norm))

    return unread_threads, recent_threads


def _thread_row(conv, latest, unread_count, norm) -> dict:
    phone = conv.parent_phone_e164
    display = lookup_display_name(phone, norm) or (conv.profile_name or "").strip()
    window_open = conversation_window_open(conv)
    expires = ""
    if conv.last_inbound_at:
        expires = (conv.last_inbound_at + timedelta(hours=24)).isoformat()
    return {
        "conversation_id": str(conv.pk),
        "parent_phone_e164": phone,
        "contact_display_name": display,
        "profile_name": conv.profile_name,
        "preview": _preview(latest.body if latest else ""),
        "last_activity_at": (latest.created_at.isoformat() if latest else conv.updated_at.isoformat()),
        "has_unread": unread_count > 0,
        "unread_count": unread_count,
        "status": conv.status,
        "handler_mode_override": conv.handler_mode_override or "",
        "effective_handler_mode": effective_handler_mode(conv),
        "window_open": window_open,
        "window_expires_at": expires,
        "opted_out": conv.opted_out_at is not None,
    }


def mark_conversation_inbound_read(conversation: WhatsAppConversation) -> int:
    now = timezone.now()
    return WhatsAppMessage.objects.filter(
        conversation=conversation,
        direction=WhatsAppMessage.Direction.INBOUND,
        read_at__isnull=True,
    ).update(read_at=now)


def serialize_conversation_detail(conversation: WhatsAppConversation, *, limit: int = 200) -> dict:
    norm = build_student_phone_norm_to_label()
    phone = conversation.parent_phone_e164
    display = lookup_display_name(phone, norm) or (conversation.profile_name or "").strip()
    thread = []
    for m in conversation.messages.order_by("created_at")[:limit]:
        thread.append(
            {
                "id": str(m.pk),
                "direction": m.direction,
                "body": m.body,
                "sent_by": m.sent_by,
                "status": m.status,
                "error_code": m.error_code,
                "error_message": m.error_message,
                "created_at": m.created_at.isoformat(),
                "delivery_status": m.status if m.direction == WhatsAppMessage.Direction.OUTBOUND else "",
            }
        )
    window_open = conversation_window_open(conversation)
    expires = ""
    if conversation.last_inbound_at:
        expires = (conversation.last_inbound_at + timedelta(hours=24)).isoformat()
    return {
        "conversation": {
            "id": str(conversation.pk),
            "parent_phone_e164": phone,
            "contact_display_name": display,
            "profile_name": conversation.profile_name,
            "status": conversation.status,
            "handler_mode_override": conversation.handler_mode_override or "",
            "effective_handler_mode": effective_handler_mode(conversation),
            "escalation_note": conversation.escalation_note,
            "window_open": window_open,
            "window_expires_at": expires,
            "opted_out": conversation.opted_out_at is not None,
        },
        "thread": thread,
    }


def whatsapp_unread_count() -> int:
    return WhatsAppMessage.objects.filter(
        direction=WhatsAppMessage.Direction.INBOUND,
        read_at__isnull=True,
    ).count()