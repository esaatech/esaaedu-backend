from calendar import monthrange
from collections import Counter
from datetime import datetime, time, timedelta
from decimal import Decimal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from django import template
from django.db.models import Count, Q, Sum
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from billings.models import Payment, Subscribers
from communication.models import SmsRoutingLog
from communication.services.staff_sms_ui import admin_queue_inbound_queryset
from communication.services.staff_whatsapp_ui import whatsapp_unread_count
from communication.models import WhatsAppConversation
from courses.models import ClassEvent, ClassSession
from settings.models import get_calendar_timezone_fallback_detail
from student.models import EnrolledCourse, Message
from users.admin_calendar_tz import resolve_admin_calendar_timezone_detail
from users.models import StudentProfile, User

register = template.Library()

_PAYMENT_CARD_LIST_LIMIT = 200
_MESSAGE_CARD_PREVIEW_LIMIT = 3
_MESSAGE_PREVIEW_CHARS = 120

_SCHEDULABLE_EVENT_TYPES = frozenset(
    {
        "lesson",
        "meeting",
        "break",
        "test",
        "exam",
    },
)


def _teacher_admin_change_url(teacher):
    if teacher is None:
        return ""
    try:
        base = reverse("staff-teacher-roster")
        return f"{base}?{urlencode({'focus': teacher.pk})}"
    except NoReverseMatch:
        return ""


def _user_display_label(user) -> str:
    if user is None:
        return "—"
    name = (user.get_full_name() or "").strip()
    return name or user.email or str(user.pk)


def _truncate_message_preview(text: str, max_len: int = _MESSAGE_PREVIEW_CHARS) -> str:
    t = (text or "").strip().replace("\n", " ")
    if len(t) <= max_len:
        return t
    return f"{t[: max_len - 1]}…"


def _staff_whatsapp_inbox_url(*, conversation_id: str) -> str:
    try:
        base = reverse("staff-messages-inbox")
    except NoReverseMatch:
        return ""
    return f"{base}?{urlencode({'channel': 'whatsapp', 'conversation': conversation_id})}"


def _whatsapp_preview_items(*, limit: int = _MESSAGE_CARD_PREVIEW_LIMIT) -> list[dict]:
    rows: list[dict] = []
    for conv in WhatsAppConversation.objects.order_by("-last_inbound_at", "-updated_at")[:limit]:
        latest = conv.messages.order_by("-created_at").first()
        item = {
            "label": conv.parent_phone_e164 or "—",
            "detail": _truncate_message_preview(latest.body if latest else ""),
            "conversation_id": str(conv.pk),
        }
        url = _staff_whatsapp_inbox_url(conversation_id=str(conv.pk))
        if url:
            item["inbox_url"] = url
        rows.append(item)
    return rows


def _staff_sms_inbox_url(*, bucket: str, log_id: str) -> str:
    try:
        base = reverse("staff-messages-inbox")
    except NoReverseMatch:
        return ""
    return f"{base}?{urlencode({'bucket': bucket, 'log': log_id})}"


def _sms_routing_preview_items(
    qs,
    *,
    limit: int = _MESSAGE_CARD_PREVIEW_LIMIT,
    bucket: str | None = None,
) -> list[dict]:
    rows: list[dict] = []
    for row in qs.order_by("-created_at")[:limit]:
        log_id = str(row.pk)
        item: dict = {
            "label": row.student_phone or "—",
            "detail": _truncate_message_preview(row.body),
            "log_id": log_id,
        }
        if bucket:
            url = _staff_sms_inbox_url(bucket=bucket, log_id=log_id)
            if url:
                item["inbox_url"] = url
        rows.append(item)
    return rows


def _inapp_message_preview_items(qs, *, limit: int = _MESSAGE_CARD_PREVIEW_LIMIT) -> list[dict]:
    rows: list[dict] = []
    qs = qs.select_related("sender", "conversation").order_by("-created_at")
    for msg in qs[:limit]:
        rows.append(
            {
                "label": _user_display_label(msg.sender),
                "detail": _truncate_message_preview(msg.content),
            }
        )
    return rows


def _subscriber_due_rows(qs):
    rows = []
    for sub in (
        qs.select_related("user", "course")
        .order_by("user__last_name", "user__first_name", "user__email")[
            :_PAYMENT_CARD_LIST_LIMIT
        ]
    ):
        rows.append(
            {
                "label": _user_display_label(sub.user),
                "course": sub.course.title if sub.course_id else "",
                "amount": sub.next_invoice_amount,
            }
        )
    return rows


def _payment_paid_rows(qs):
    rows = []
    for p in qs.order_by("-paid_at")[:_PAYMENT_CARD_LIST_LIMIT]:
        rows.append(
            {
                "label": _user_display_label(p.user),
                "amount": p.amount,
            }
        )
    return rows


def _new_enrollment_rows(enrollments_qs):
    rows = []
    for ec in (
        enrollments_qs.select_related("student_profile__user", "course")
        .order_by(
            "-enrollment_date",
            "student_profile__user__last_name",
            "student_profile__user__email",
            "course__title",
        )[:_PAYMENT_CARD_LIST_LIMIT]
    ):
        user = ec.student_profile.user
        rows.append(
            {
                "label": _user_display_label(user),
                "course": ec.course.title if ec.course_id else "",
                "date": ec.enrollment_date,
            }
        )
    return rows


def _new_student_rows(enrollments_qs):
    counts_by_sp = {
        sid: c
        for sid, c in enrollments_qs.values("student_profile_id")
        .annotate(c=Count("id"))
        .values_list("student_profile_id", "c")
    }
    if not counts_by_sp:
        return []
    rows = []
    for sp in (
        StudentProfile.objects.filter(pk__in=counts_by_sp.keys())
        .select_related("user")
        .order_by("user__last_name", "user__first_name", "user__email")[
            :_PAYMENT_CARD_LIST_LIMIT
        ]
    ):
        rows.append(
            {
                "label": _user_display_label(sp.user),
                "enrollments_this_week": counts_by_sp.get(sp.pk, 0),
            }
        )
    return rows


def _session_time_key(t):
    if not t:
        return None
    return (t.hour, t.minute, t.second)


def _combine_today_slot(today, t, cal_tz, end_crosses_midnight=False):
    naive = datetime.combine(today, t)
    if end_crosses_midnight:
        naive = naive + timedelta(days=1)
    return naive.replace(tzinfo=cal_tz)


def _calendar_day_bounds(today, cal_tz):
    """[range_start, range_end) in aware UTC-compatible datetimes for DB filters."""
    start = datetime.combine(today, time.min).replace(tzinfo=cal_tz)
    end = datetime.combine(today + timedelta(days=1), time.min).replace(tzinfo=cal_tz)
    return start, end


def _window_from_session_and_event(today, session, event, cal_tz):
    if (
        event
        and event.start_time
        and event.end_time
        and event.event_type in _SCHEDULABLE_EVENT_TYPES
    ):
        start = event.start_time.astimezone(cal_tz)
        end = event.end_time.astimezone(cal_tz)
        return start, end

    start = _combine_today_slot(today, session.start_time, cal_tz)
    end_t = session.end_time
    start_t = session.start_time
    crosses = end_t <= start_t
    end = _combine_today_slot(today, end_t, cal_tz, end_crosses_midnight=crosses)
    return start, end


def _window_from_orphan_event(event, cal_tz):
    start = event.start_time.astimezone(cal_tz)
    if event.end_time:
        end = event.end_time.astimezone(cal_tz)
    else:
        end = start + timedelta(hours=1)
    return start, end


def _classify_row(start, end, cal_now):
    if cal_now < start:
        return "upcoming"
    if end and cal_now > end:
        return "past"
    return "ongoing"


def _format_time_range(start, end):
    return (
        f"{start.strftime('%I:%M %p')} – {end.strftime('%I:%M %p')}"
        if end
        else start.strftime("%I:%M %p")
    )


def _build_timetable_sections(cal_now, today, weekday, cal_tz):
    sessions_today = (
        ClassSession.objects.filter(
            is_active=True,
            day_of_week=weekday,
            class_instance__is_active=True,
            # Only show live/monitorable classes: exclude archived + self-paced courses.
            class_instance__course__status__in=["draft", "published"],
            class_instance__course__delivery_type__in=["live", "hybrid"],
        )
        .select_related(
            "class_instance",
            "class_instance__course",
            "class_instance__teacher",
        )
        .order_by(
            "class_instance__course__title",
            "class_instance__name",
            "session_number",
            "start_time",
        )
    )

    class_ids = list(
        sessions_today.values_list("class_instance_id", flat=True).distinct()
    )

    range_start, range_end = _calendar_day_bounds(today, cal_tz)
    events_for_match = []
    if class_ids:
        events_for_match = list(
            ClassEvent.objects.filter(
                class_instance_id__in=class_ids,
                event_type__in=_SCHEDULABLE_EVENT_TYPES,
                start_time__gte=range_start,
                start_time__lt=range_end,
                start_time__isnull=False,
                class_instance__is_active=True,
                class_instance__course__status__in=["draft", "published"],
                class_instance__course__delivery_type__in=["live", "hybrid"],
            ).select_related("class_instance", "class_instance__course", "lesson")
        )

    event_by_class_start = {}
    for ev in events_for_match:
        lt = ev.start_time.astimezone(cal_tz)
        if lt.date() != today:
            continue
        t = lt.time().replace(microsecond=0)
        key = (ev.class_instance_id, _session_time_key(t))
        if key not in event_by_class_start:
            event_by_class_start[key] = ev

    matched_event_ids = set()
    rows = []

    for session in sessions_today:
        cls = session.class_instance
        st = session.start_time.replace(microsecond=0)
        key = (cls.id, _session_time_key(st))
        event = event_by_class_start.get(key)
        if event:
            matched_event_ids.add(event.id)
        scheduled = event is not None

        start_dt, end_dt = _window_from_session_and_event(today, session, event, cal_tz)
        bucket = _classify_row(start_dt, end_dt, cal_now)

        teacher = cls.teacher
        teacher_label = (
            teacher.get_full_name() or teacher.email or str(teacher.pk)
        )

        rows.append(
            {
                "class_instance_id": cls.id,
                "time_range": start_dt and _format_time_range(start_dt, end_dt),
                "start_sort": start_dt,
                "class_name": cls.name,
                "course_title": cls.course.title,
                "teacher_label": teacher_label,
                "teacher_admin_url": _teacher_admin_change_url(teacher),
                "session_number": session.session_number,
                "from_timetable": True,
                "scheduled": scheduled,
                "event_title": event.title if event else "",
                "bucket": bucket,
            }
        )

    orphan_events = [ev for ev in events_for_match if ev.id not in matched_event_ids]
    # Weekly timetable vs one-off ClassEvent often disagree on wall-clock time (or TZ
    # conversion), so matching fails and the same class appears twice. When there is
    # only one session row for that class on this weekday, prefer the ClassEvent row
    # and drop the timetable-only row.
    if orphan_events:
        session_counts = Counter(s.class_instance_id for s in sessions_today)
        orphan_cids = {ev.class_instance_id for ev in orphan_events}
        rows = [
            r
            for r in rows
            if not (
                r["class_instance_id"] in orphan_cids
                and r["from_timetable"]
                and not r["scheduled"]
                and session_counts.get(r["class_instance_id"], 0) == 1
            )
        ]
    for event in orphan_events:
        lt = event.start_time.astimezone(cal_tz)
        if lt.date() != today:
            continue
        cls = event.class_instance
        start_dt, end_dt = _window_from_orphan_event(event, cal_tz)
        bucket = _classify_row(start_dt, end_dt, cal_now)
        teacher = cls.teacher
        teacher_label = (
            teacher.get_full_name() or teacher.email or str(teacher.pk)
        )
        rows.append(
            {
                "class_instance_id": cls.id,
                "time_range": _format_time_range(start_dt, end_dt),
                "start_sort": start_dt,
                "class_name": cls.name,
                "course_title": cls.course.title,
                "teacher_label": teacher_label,
                "teacher_admin_url": _teacher_admin_change_url(teacher),
                "session_number": None,
                "from_timetable": False,
                "scheduled": True,
                "event_title": event.title,
                "bucket": bucket,
            }
        )

    scheduled_count = sum(1 for r in rows if r["scheduled"])

    ongoing = [r for r in rows if r["bucket"] == "ongoing"]
    upcoming = [r for r in rows if r["bucket"] == "upcoming"]
    past = [r for r in rows if r["bucket"] == "past"]

    ongoing.sort(key=lambda r: r["start_sort"])
    upcoming.sort(key=lambda r: r["start_sort"])
    past.sort(key=lambda r: r["start_sort"], reverse=True)

    for group in (ongoing, upcoming, past):
        for r in group:
            del r["bucket"]
            del r["start_sort"]
            cid = r["class_instance_id"]
            del r["class_instance_id"]
            try:
                r["class_detail_url"] = reverse(
                    "admin:courses_class_detail", args=[cid]
                )
            except NoReverseMatch:
                r["class_detail_url"] = ""

    return {
        "ongoing": ongoing,
        "upcoming": upcoming,
        "past": past,
        "scheduled_count": scheduled_count,
    }


@register.simple_tag(takes_context=True)
def admin_dashboard_snapshot(context):
    request = context.get("request")
    calendar_tz_edit_url = ""
    if request is None:
        cal_tz_name, cal_tz_source = get_calendar_timezone_fallback_detail()
        calendar_tz_from_user = False
    else:
        cal_tz_name, cal_tz_source = resolve_admin_calendar_timezone_detail(request)
        calendar_tz_from_user = cal_tz_source == "user"
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            try:
                opts = User._meta
                calendar_tz_edit_url = reverse(
                    f"admin:{opts.app_label}_{opts.model_name}_change",
                    args=[user.pk],
                )
            except NoReverseMatch:
                calendar_tz_edit_url = ""
    cal_tz = ZoneInfo(cal_tz_name)
    cal_now = timezone.now().astimezone(cal_tz)
    today = cal_now.date()
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)
    weekday = today.weekday()

    day_start = datetime.combine(today, time.min).replace(tzinfo=cal_tz)
    day_end = datetime.combine(today, time.max).replace(tzinfo=cal_tz)

    week_start_dt = datetime.combine(week_start, time.min).replace(tzinfo=cal_tz)
    week_end_dt = datetime.combine(week_end, time.max).replace(tzinfo=cal_tz)

    month_first = today.replace(day=1)
    _last_dom = monthrange(month_first.year, month_first.month)[1]
    month_last = month_first.replace(day=_last_dom)
    month_start_dt = datetime.combine(month_first, time.min).replace(tzinfo=cal_tz)
    month_end_dt = datetime.combine(month_last, time.max).replace(tzinfo=cal_tz)

    tt = _build_timetable_sections(cal_now, today, weekday, cal_tz)
    ongoing = tt["ongoing"]
    upcoming = tt["upcoming"]
    past = tt["past"]
    scheduled_count = tt["scheduled_count"]

    timetable_rows_total = len(ongoing) + len(upcoming) + len(past)

    sessions_today = ClassSession.objects.filter(
        is_active=True,
        day_of_week=weekday,
        class_instance__is_active=True,
    )
    distinct_class_ids = set(
        sessions_today.values_list("class_instance_id", flat=True).distinct()
    )
    timetable_slots_today = sessions_today.count()
    classes_today_count = len(distinct_class_ids)

    teachers_with_classes_today = len(
        set(sessions_today.values_list("class_instance__teacher_id", flat=True))
    )

    students_with_classes_today = 0
    if distinct_class_ids:
        students_with_classes_today = (
            User.objects.filter(
                role=User.Role.STUDENT,
                enrolled_classes__id__in=distinct_class_ids,
            )
            .distinct()
            .count()
        )

    payments_due_today = Subscribers.objects.filter(
        next_invoice_date__gte=day_start,
        next_invoice_date__lte=day_end,
        status__in=[
            Subscribers.STATUS_ACTIVE,
            Subscribers.STATUS_TRIALING,
            Subscribers.STATUS_PAST_DUE,
        ],
    )
    payments_due_week = Subscribers.objects.filter(
        next_invoice_date__gte=week_start_dt,
        next_invoice_date__lte=week_end_dt,
        status__in=[
            Subscribers.STATUS_ACTIVE,
            Subscribers.STATUS_TRIALING,
            Subscribers.STATUS_PAST_DUE,
        ],
    )
    due_today_total = payments_due_today.aggregate(total=Sum("next_invoice_amount"))[
        "total"
    ] or Decimal("0.00")
    due_week_total = payments_due_week.aggregate(total=Sum("next_invoice_amount"))[
        "total"
    ] or Decimal("0.00")

    enrollments_this_week = EnrolledCourse.objects.filter(
        enrollment_date__gte=week_start,
        enrollment_date__lte=week_end,
    )
    new_enrollments_count = enrollments_this_week.count()
    new_students_count = enrollments_this_week.values("student_profile").distinct().count()
    new_enrollment_items = _new_enrollment_rows(enrollments_this_week)
    new_student_items = _new_student_rows(enrollments_this_week)

    paid_today_qs = Payment.objects.filter(
        paid_at__gte=day_start,
        paid_at__lte=day_end,
        status=Payment.STATUS_SUCCEEDED,
    ).select_related("user")
    paid_week_qs = Payment.objects.filter(
        paid_at__gte=week_start_dt,
        paid_at__lte=week_end_dt,
        status=Payment.STATUS_SUCCEEDED,
    ).select_related("user")
    paid_month_qs = Payment.objects.filter(
        paid_at__gte=month_start_dt,
        paid_at__lte=month_end_dt,
        status=Payment.STATUS_SUCCEEDED,
    ).select_related("user")

    paid_today_total = paid_today_qs.aggregate(total=Sum("amount"))["total"] or Decimal(
        "0.00"
    )
    paid_payments_this_week = paid_week_qs.aggregate(total=Sum("amount"))[
        "total"
    ] or Decimal("0.00")
    paid_payments_this_month = paid_month_qs.aggregate(total=Sum("amount"))[
        "total"
    ] or Decimal("0.00")

    paid_today_count = paid_today_qs.count()
    paid_week_count = paid_week_qs.count()
    paid_month_count = paid_month_qs.count()

    due_today_items = _subscriber_due_rows(payments_due_today)
    due_week_items = _subscriber_due_rows(payments_due_week)
    paid_today_items = _payment_paid_rows(paid_today_qs)
    paid_week_items = _payment_paid_rows(paid_week_qs)
    paid_month_items = _payment_paid_rows(paid_month_qs)
    new_users_this_week = User.objects.filter(
        date_joined__gte=week_start_dt,
        date_joined__lte=week_end_dt,
    ).count()

    now = timezone.now()
    active_classes = (
        ClassEvent.objects.filter(
            start_time__gte=now,
            start_time__lte=(now + timedelta(days=7)),
        )
        .values("class_instance")
        .distinct()
        .count()
    )

    # Admin Messages card: SMS via SmsRoutingLog (read_at) + in-app via Message (read_at).
    # Counts = unread (read_at is null). Preview rows = latest 3 per bucket.
    admin_sms_base = admin_queue_inbound_queryset()
    teacher_sms_base = SmsRoutingLog.objects.filter(
        direction=SmsRoutingLog.Direction.INBOUND,
        inbound_routing=SmsRoutingLog.InboundRouting.ROUTED,
    )
    student_msg_base = Message.objects.filter(
        conversation__recipient_type="student",
        sender__role=User.Role.STUDENT,
    )
    parent_msg_base = Message.objects.filter(
        conversation__recipient_type="parent",
        sender__role=User.Role.PARENT,
    )

    admin_message_count = admin_sms_base.filter(read_at__isnull=True).count()
    whatsapp_message_count = whatsapp_unread_count()
    teacher_message_count = teacher_sms_base.filter(read_at__isnull=True).count()
    student_message_count = student_msg_base.filter(read_at__isnull=True).count()
    parent_message_count = parent_msg_base.filter(read_at__isnull=True).count()

    try:
        staff_messages_inbox_url = reverse("staff-messages-inbox")
    except NoReverseMatch:
        staff_messages_inbox_url = ""

    admin_message_items = _sms_routing_preview_items(admin_sms_base, bucket="admin")
    whatsapp_message_items = _whatsapp_preview_items()
    teacher_message_items = _sms_routing_preview_items(teacher_sms_base, bucket="teacher")
    student_message_items = _inapp_message_preview_items(student_msg_base)
    parent_message_items = _inapp_message_preview_items(parent_msg_base)

    return {
        "today": today,
        "week_start": week_start,
        "week_end": week_end,
        "timezone_name": cal_tz_name,
        "calendar_timezone_source": cal_tz_source,
        "calendar_timezone_from_user": calendar_tz_from_user,
        "calendar_timezone_edit_url": calendar_tz_edit_url,
        "timetable_rows_total": timetable_rows_total,
        "timetable_slots_today": timetable_slots_today,
        "timetable_slots_scheduled": scheduled_count,
        "timetable_ongoing": ongoing,
        "timetable_upcoming": upcoming,
        "timetable_past": past,
        "timetable_ongoing_count": len(ongoing),
        "timetable_upcoming_count": len(upcoming),
        "timetable_past_count": len(past),
        "classes_today_count": classes_today_count,
        "teachers_with_classes_today": teachers_with_classes_today,
        "students_with_classes_today": students_with_classes_today,
        "payments_due_today_count": payments_due_today.count(),
        "payments_due_week_count": payments_due_week.count(),
        "due_today_total": due_today_total,
        "due_week_total": due_week_total,
        "due_today_items": due_today_items,
        "due_week_items": due_week_items,
        "paid_today_total": paid_today_total,
        "paid_today_count": paid_today_count,
        "paid_week_count": paid_week_count,
        "paid_month_count": paid_month_count,
        "paid_today_items": paid_today_items,
        "paid_week_items": paid_week_items,
        "paid_month_items": paid_month_items,
        "new_enrollments_count": new_enrollments_count,
        "new_students_count": new_students_count,
        "new_enrollment_items": new_enrollment_items,
        "new_student_items": new_student_items,
        "paid_payments_this_week": paid_payments_this_week,
        "paid_payments_this_month": paid_payments_this_month,
        "new_users_this_week": new_users_this_week,
        "active_classes_next_7_days": active_classes,
        "admin_message_count": admin_message_count,
        "whatsapp_message_count": whatsapp_message_count,
        "whatsapp_message_items": whatsapp_message_items,
        "teacher_message_count": teacher_message_count,
        "student_message_count": student_message_count,
        "parent_message_count": parent_message_count,
        "staff_messages_inbox_url": staff_messages_inbox_url,
        "admin_message_items": admin_message_items,
        "teacher_message_items": teacher_message_items,
        "student_message_items": student_message_items,
        "parent_message_items": parent_message_items,
    }
