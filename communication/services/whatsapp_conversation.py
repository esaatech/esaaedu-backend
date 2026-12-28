"""Resolve/create WhatsApp conversations and parent matching."""

from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from communication.models import WhatsAppConversation, WhatsAppMessage
from communication.services.phone import normalize_to_e164, phone_match_candidates
from users.models import StudentProfile, User


def match_student_for_phone(parent_phone_e164: str) -> User | None:
    cands = phone_match_candidates(parent_phone_e164)
    if not cands:
        return None
    for profile in StudentProfile.objects.select_related("user").filter(parent_phone__gt=""):
        try:
            norm = normalize_to_e164(profile.parent_phone)
        except ValueError:
            continue
        if norm in cands or profile.parent_phone.strip() in cands:
            return profile.user
    return None


@transaction.atomic
def get_or_create_conversation(
    *,
    parent_phone_e164: str,
    profile_name: str = "",
) -> tuple[WhatsAppConversation, bool]:
    phone = normalize_to_e164(parent_phone_e164)
    conv, created = WhatsAppConversation.objects.select_for_update().get_or_create(
        parent_phone_e164=phone,
        defaults={
            "profile_name": (profile_name or "").strip()[:120],
        },
    )
    if profile_name and not conv.profile_name:
        conv.profile_name = profile_name.strip()[:120]
        conv.save(update_fields=["profile_name", "updated_at"])
    if created or conv.student_id is None:
        student = match_student_for_phone(phone)
        if student and conv.student_id != student.pk:
            conv.student = student
            conv.save(update_fields=["student", "updated_at"])
    return conv, created


def conversation_window_open(conv: WhatsAppConversation, *, now=None) -> bool:
    if not conv.last_inbound_at:
        return False
    now = now or timezone.now()
    return conv.last_inbound_at + timedelta(hours=24) > now


def touch_inbound(conv: WhatsAppConversation, at=None) -> None:
    at = at or timezone.now()
    conv.last_inbound_at = at
    conv.status = WhatsAppConversation.Status.OPEN
    conv.save(update_fields=["last_inbound_at", "status", "updated_at"])


def touch_outbound(conv: WhatsAppConversation, at=None) -> None:
    at = at or timezone.now()
    conv.last_outbound_at = at
    conv.save(update_fields=["last_outbound_at", "updated_at"])


def recent_history(conv: WhatsAppConversation, limit: int = 10) -> list[dict]:
    qs = (
        WhatsAppMessage.objects.filter(conversation=conv)
        .order_by("-created_at")[:limit]
    )
    items = []
    for m in reversed(list(qs)):
        items.append(
            {
                "direction": m.direction,
                "body": m.body,
                "sent_by": m.sent_by,
                "created_at": m.created_at.isoformat(),
            }
        )
    return items