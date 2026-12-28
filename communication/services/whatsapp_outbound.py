"""Outbound WhatsApp: staff, teacher, Muse."""

from __future__ import annotations

import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from communication.models import WhatsAppContentTemplate, WhatsAppConversation, WhatsAppMessage
from communication.services.phone import normalize_to_e164
from communication.services.twilio_sms import TwilioNotConfiguredError
from communication.services.twilio_whatsapp import send_whatsapp
from communication.services.whatsapp_conversation import (
    conversation_window_open,
    get_or_create_conversation,
    touch_outbound,
)

User = get_user_model()
logger = logging.getLogger(__name__)


class WindowClosedError(ValueError):
    pass


class OptedOutError(ValueError):
    pass


class TemplateRequiredError(ValueError):
    pass


def _ensure_can_send_freeform(conv: WhatsAppConversation) -> None:
    if conv.opted_out_at:
        raise OptedOutError("Parent has opted out")
    if not conversation_window_open(conv):
        raise WindowClosedError("24-hour messaging window is closed")


@transaction.atomic
def send_whatsapp_freeform_to_conversation(
    *,
    conversation: WhatsAppConversation,
    body: str,
    sent_by: str,
    in_reply_to: WhatsAppMessage | None = None,
    teacher: User | None = None,
    course=None,
    course_class=None,
) -> WhatsAppMessage:
    body = (body or "").strip()
    if not body:
        raise ValueError("Message body is required")
    _ensure_can_send_freeform(conversation)
    try:
        sid, initial_status = send_whatsapp(to_e164=conversation.parent_phone_e164, body=body)
    except TwilioNotConfiguredError:
        logger.exception("Twilio WhatsApp not configured")
        raise

    msg = WhatsAppMessage.objects.create(
        conversation=conversation,
        direction=WhatsAppMessage.Direction.OUTBOUND,
        twilio_message_sid=sid,
        body=body,
        sent_by=sent_by,
        status=initial_status or WhatsAppMessage.DeliveryStatus.QUEUED,
        in_reply_to=in_reply_to,
        teacher=teacher,
        course=course,
        course_class=course_class,
    )
    touch_outbound(conversation)
    if in_reply_to and in_reply_to.direction == WhatsAppMessage.Direction.INBOUND:
        now = timezone.now()
        WhatsAppMessage.objects.filter(pk=in_reply_to.pk).update(
            handled_at=now,
            handled_by=sent_by,
            claimed_by="",
            claimed_at=None,
        )
    return msg


@transaction.atomic
def send_whatsapp_template_to_conversation(
    *,
    conversation: WhatsAppConversation,
    template_name: str,
    template_variables: dict | None = None,
    sent_by: str,
) -> WhatsAppMessage:
    if conversation.opted_out_at:
        raise OptedOutError("Parent has opted out")
    tpl = WhatsAppContentTemplate.objects.filter(name=template_name, is_active=True).first()
    if not tpl:
        raise ValueError(f"Unknown or inactive template: {template_name}")
    vars_payload = template_variables or {}
    try:
        sid, initial_status = send_whatsapp(
            to_e164=conversation.parent_phone_e164,
            content_sid=tpl.content_sid,
            content_variables=vars_payload,
        )
    except TwilioNotConfiguredError:
        logger.exception("Twilio WhatsApp template send failed (config)")
        raise

    msg = WhatsAppMessage.objects.create(
        conversation=conversation,
        direction=WhatsAppMessage.Direction.OUTBOUND,
        twilio_message_sid=sid,
        body=f"[template:{template_name}]",
        sent_by=sent_by,
        status=initial_status or WhatsAppMessage.DeliveryStatus.QUEUED,
        template_name=template_name,
    )
    touch_outbound(conversation)
    return msg


def send_staff_whatsapp_reply(
    *,
    conversation: WhatsAppConversation,
    message_body: str,
    in_reply_to: WhatsAppMessage | None = None,
) -> WhatsAppMessage:
    return send_whatsapp_freeform_to_conversation(
        conversation=conversation,
        body=message_body,
        sent_by=WhatsAppMessage.SentBy.HUMAN,
        in_reply_to=in_reply_to,
    )


def send_teacher_whatsapp_to_student(
    *,
    teacher: User,
    student: User,
    message_body: str,
    course=None,
    course_class=None,
    target_phone: str | None = None,
) -> WhatsAppMessage:
    """Mirror teacher SMS access rules; sends on the academy WhatsApp sender."""
    from courses.models import Class as ClassModel
    from courses.models import Course as CourseModel
    from courses.permissions import classes_for_teacher, user_can_access_class, user_is_course_member
    from users.models import StudentProfile

    if not teacher.is_teacher:
        raise PermissionError("Only teachers can send WhatsApp")
    if student.role != User.Role.STUDENT:
        raise ValueError("Target user must be a student")

    resolved_class: ClassModel | None = course_class
    resolved_course: CourseModel | None = course

    if course_class is not None:
        if not user_can_access_class(teacher, course_class):
            raise PermissionError("You do not teach this class")
        if not course_class.students.filter(pk=student.pk).exists():
            raise PermissionError("Student is not in this class")
        if course is not None and course_class.course_id != course.id:
            raise ValueError("class_id does not belong to the given course_id")
        resolved_course = course_class.course
    elif course is not None:
        if not user_is_course_member(teacher, course):
            raise PermissionError("You do not teach this course")
        matches = classes_for_teacher(teacher).filter(course=course, students=student)
        n = matches.count()
        if n == 0:
            raise PermissionError("Student is not in your class for this course")
        if n > 1:
            raise PermissionError(
                "Multiple classes match this course and student; send class_id to disambiguate"
            )
        resolved_class = matches.first()
    else:
        shared = classes_for_teacher(teacher).filter(students=student).order_by("id")
        if not shared.exists():
            raise PermissionError("You have no shared class with this student")
        resolved_class = shared.first()
        resolved_course = resolved_class.course if resolved_class else None

    try:
        profile = StudentProfile.objects.get(user=student)
    except StudentProfile.DoesNotExist:
        raise ValueError("Student has no profile") from None

    child_raw = (profile.child_phone or "").strip()
    parent_raw = (profile.parent_phone or "").strip()
    if target_phone:
        target_e164 = normalize_to_e164(target_phone)
        allowed: set[str] = set()
        if child_raw:
            allowed.add(normalize_to_e164(child_raw))
        if parent_raw:
            allowed.add(normalize_to_e164(parent_raw))
        if not allowed:
            raise ValueError("No child_phone or parent_phone on student profile")
        if target_e164 not in allowed:
            raise PermissionError("target_phone is not an allowed student/parent phone for this student")
        to_e164 = target_e164
    else:
        raw_phone = parent_raw or child_raw
        if not raw_phone:
            raise ValueError("No child_phone or parent_phone on student profile")
        to_e164 = normalize_to_e164(raw_phone)

    conv, _ = get_or_create_conversation(parent_phone_e164=to_e164)
    return send_whatsapp_freeform_to_conversation(
        conversation=conv,
        body=message_body.strip(),
        sent_by=WhatsAppMessage.SentBy.TEACHER,
        teacher=teacher,
        course=resolved_course,
        course_class=resolved_class,
    )


def resolve_conversation_for_phone_or_student(
    *,
    parent_phone_e164: str | None = None,
    parent_id: int | None = None,
) -> WhatsAppConversation:
    from users.models import StudentProfile
    if parent_phone_e164:
        conv, _ = get_or_create_conversation(parent_phone_e164=parent_phone_e164)
        return conv
    if parent_id:
        student = User.objects.filter(pk=parent_id, role=User.Role.STUDENT).first()
        if not student:
            raise ValueError("parent_id must be a student user id when phone is omitted")
        try:
            profile = StudentProfile.objects.get(user=student)
        except StudentProfile.DoesNotExist:
            raise ValueError("Student has no profile") from None
        raw = (profile.parent_phone or profile.child_phone or "").strip()
        if not raw:
            raise ValueError("No phone on student profile")
        conv, _ = get_or_create_conversation(parent_phone_e164=normalize_to_e164(raw))
        if not conv.student_id:
            conv.student = student
            conv.save(update_fields=["student", "updated_at"])
        return conv
    raise ValueError("parent_phone_e164 or parent_id is required")