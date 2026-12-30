"""
Map inbound unread WhatsApp rows to teacher roster enrollments (course + profile phones).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Optional, Tuple
import uuid

from communication.models import WhatsAppMessage
from communication.services.phone import normalize_to_e164


def _normalize_or_none(raw: Optional[str]) -> Optional[str]:
    if not raw or not str(raw).strip():
        return None
    try:
        return normalize_to_e164(str(raw).strip())
    except ValueError:
        return None


def build_teacher_whatsapp_unread_pair_counts(
    teacher,
) -> Dict[Tuple[Optional[uuid.UUID], str], int]:
    counts: Dict[Tuple[Optional[uuid.UUID], str], int] = defaultdict(int)
    qs = WhatsAppMessage.objects.filter(
        teacher=teacher,
        direction=WhatsAppMessage.Direction.INBOUND,
        read_at__isnull=True,
    ).select_related("conversation")
    for msg in qs:
        phone = (msg.conversation.parent_phone_e164 or "").strip()
        if not phone:
            continue
        counts[(msg.course_id, phone)] += 1
    return dict(counts)


def whatsapp_unread_fields_for_enrollment(
    pair_counts: Dict[Tuple[Optional[uuid.UUID], str], int],
    *,
    course_id: uuid.UUID,
    profile,
) -> Dict[str, Any]:
    child_e164 = _normalize_or_none(getattr(profile, "child_phone", None))
    parent_e164 = _normalize_or_none(getattr(profile, "parent_phone", None))

    def cnt(phone: Optional[str]) -> int:
        if not phone:
            return 0
        return int(pair_counts.get((course_id, phone), 0))

    if not child_e164 and not parent_e164:
        return {"whatsapp_unread_count": 0}

    if child_e164 and parent_e164 and child_e164 == parent_e164:
        total = cnt(child_e164)
        return {"whatsapp_unread_count": total}

    st = cnt(child_e164)
    pr = cnt(parent_e164)
    if st == 0 and pr == 0:
        return {"whatsapp_unread_count": 0}
    return {
        "whatsapp_unread_count": st + pr,
        "student_whatsapp_unread_count": st,
        "parent_whatsapp_unread_count": pr,
    }
