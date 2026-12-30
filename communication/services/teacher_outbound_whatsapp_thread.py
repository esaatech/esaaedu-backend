"""Teacher-facing WhatsApp thread: same phone line as send, scoped to this teacher."""

from __future__ import annotations

import uuid
from typing import Any

from django.contrib.auth import get_user_model
from django.utils import timezone

from communication.models import WhatsAppConversation, WhatsAppMessage
from communication.services.phone import normalize_to_e164, phone_match_candidates
from communication.services.teacher_outbound_thread import _resolve_course_class
from courses.models import Class, Course
from users.models import StudentProfile

User = get_user_model()

WHATSAPP_THREAD_LIMIT = 80


def resolve_teacher_whatsapp_peer_e164(
    *,
    teacher,
    student: User,
    course: Course | None = None,
    course_class: Class | None = None,
    recipient_type: str,
    target_phone: str | None = None,
) -> tuple[str, Course | None, Class | None]:
    """E.164 peer phone after the same class/course access checks as SMS."""
    resolved_course, resolved_class = _resolve_course_class(
        teacher=teacher, student=student, course=course, course_class=course_class
    )

    try:
        profile = StudentProfile.objects.get(user=student)
    except StudentProfile.DoesNotExist as e:
        raise ValueError("Student has no profile") from e

    child_raw = (profile.child_phone or "").strip()
    parent_raw = (profile.parent_phone or "").strip()

    if target_phone:
        target_e164 = normalize_to_e164(target_phone.strip())
        allowed: set[str] = set()
        if child_raw:
            allowed.add(normalize_to_e164(child_raw))
        if parent_raw:
            allowed.add(normalize_to_e164(parent_raw))
        if not allowed:
            raise ValueError("No child_phone or parent_phone on student profile")
        if target_e164 not in allowed:
            raise PermissionError(
                "target_phone is not an allowed student/parent phone for this student"
            )
        to_e164 = target_e164
    else:
        if recipient_type == "parent":
            raw = parent_raw or child_raw
        else:
            raw = child_raw
        if not raw:
            raise ValueError("No phone on file for this recipient line")
        to_e164 = normalize_to_e164(raw)

    return to_e164, resolved_course, resolved_class


def _conversation_for_phone(student_phone_e164: str) -> WhatsAppConversation | None:
    cands = phone_match_candidates(student_phone_e164)
    if not cands:
        return None
    return WhatsAppConversation.objects.filter(parent_phone_e164__in=cands).first()


def queryset_teacher_whatsapp_thread(
    *,
    teacher,
    student_phone_e164: str,
    course_id: uuid.UUID | None,
):
    conv = _conversation_for_phone(student_phone_e164)
    if conv is None:
        return WhatsAppMessage.objects.none()
    qs = WhatsAppMessage.objects.filter(conversation=conv, teacher=teacher)
    if course_id is not None:
        qs = qs.filter(course_id=course_id)
    return qs.order_by("-created_at")[: max(1, min(WHATSAPP_THREAD_LIMIT, 200))]


def serialize_whatsapp_message_row(msg: WhatsAppMessage) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": str(msg.id),
        "direction": msg.direction,
        "body": msg.body or "",
        "created_at": msg.created_at.isoformat(),
    }
    if msg.direction == WhatsAppMessage.Direction.INBOUND:
        row["read_at"] = msg.read_at.isoformat() if msg.read_at else None
    else:
        row["delivery_status"] = (msg.status or "").strip()
        row["delivery_error_code"] = (msg.error_code or "").strip()
    return row


def mark_teacher_whatsapp_thread_inbound_read(
    *,
    teacher,
    student_phone_e164: str,
    course_id: uuid.UUID | None,
) -> int:
    conv = _conversation_for_phone(student_phone_e164)
    if conv is None:
        return 0
    flt = WhatsAppMessage.objects.filter(
        conversation=conv,
        teacher=teacher,
        direction=WhatsAppMessage.Direction.INBOUND,
        read_at__isnull=True,
    )
    if course_id is not None:
        flt = flt.filter(course_id=course_id)
    return flt.update(read_at=timezone.now())


def count_teacher_unread_inbound_whatsapp(*, teacher_user) -> int:
    return WhatsAppMessage.objects.filter(
        direction=WhatsAppMessage.Direction.INBOUND,
        teacher=teacher_user,
        read_at__isnull=True,
    ).count()
