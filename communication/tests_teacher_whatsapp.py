"""Teacher WhatsApp send isolation, inbound routing, thread, and unread counts."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from communication.models import (
    WhatsAppContentTemplate,
    WhatsAppConversation,
    WhatsAppMessage,
    WhatsAppMessagingSettings,
)
from communication.services.whatsapp_inbound import store_inbound_whatsapp
from courses.models import Class, Course
from courses.permissions import ensure_owner_membership
from users.models import StudentProfile

User = get_user_model()


def _make_user(*, email: str, firebase_uid: str, role: str, first_name: str, last_name: str):
    user = User(
        email=email,
        username=email,
        firebase_uid=firebase_uid,
        role=role,
        first_name=first_name,
        last_name=last_name,
    )
    user.set_password("testpass123")
    user.save()
    return user


@override_settings(
    TWILIO_ACCOUNT_SID="ACtest",
    TWILIO_AUTH_TOKEN="test_token",
    TWILIO_FROM_NUMBER="+15550001111",
    TWILIO_WHATSAPP_FROM="+15550001111",
    COMMUNICATION_WHATSAPP_REPLY_MAX_AGE_SECONDS=86400,
    SBTY_BRIDGE_API_KEY="bridge-secret-test",
)
class TeacherWhatsAppIsolationTests(APITestCase):
    def setUp(self):
        self.teacher = _make_user(
            email="wa-teacher@test.com",
            firebase_uid="wa_teacher_uid",
            role="teacher",
            first_name="Ann",
            last_name="Teacher",
        )
        self.other_teacher = _make_user(
            email="wa-other@test.com",
            firebase_uid="wa_other_uid",
            role="teacher",
            first_name="Ben",
            last_name="Other",
        )
        self.student = _make_user(
            email="wa-student@test.com",
            firebase_uid="wa_student_uid",
            role="student",
            first_name="Jaden",
            last_name="Student",
        )
        StudentProfile.objects.create(
            user=self.student,
            parent_phone="+15551234567",
            child_phone="+15557654321",
            parent_name="Parent",
        )
        self.course = Course.objects.create(
            title="WhatsApp Course",
            description="Desc",
            long_description="Long",
            teacher=self.teacher,
            category="coding",
            age_range="8-12",
            price=0,
            is_free=True,
        )
        ensure_owner_membership(self.course)
        self.class_instance = Class.objects.create(
            name="WA Class",
            course=self.course,
            teacher=self.teacher,
        )
        self.class_instance.students.add(self.student)

        self.other_course = Course.objects.create(
            title="Other Course",
            description="Desc",
            long_description="Long",
            teacher=self.other_teacher,
            category="coding",
            age_range="8-12",
            price=0,
            is_free=True,
        )
        ensure_owner_membership(self.other_course)
        self.other_class = Class.objects.create(
            name="Other Class",
            course=self.other_course,
            teacher=self.other_teacher,
        )
        self.other_class.students.add(self.student)

        self.parent_phone = "+15551234567"
        conv = WhatsAppConversation.objects.create(parent_phone_e164=self.parent_phone)
        WhatsAppMessage.objects.create(
            conversation=conv,
            direction=WhatsAppMessage.Direction.INBOUND,
            twilio_message_sid="SMWINDOWOPEN000000000000000000001",
            body="Hi academy",
            sent_by=WhatsAppMessage.SentBy.PARENT,
        )
        conv.last_inbound_at = timezone.now()
        conv.save(update_fields=["last_inbound_at"])

    def _send_as(self, teacher, sid: str):
        self.client.force_authenticate(user=teacher)
        with patch(
            "communication.services.whatsapp_outbound.send_whatsapp",
            return_value=(sid, "queued"),
        ):
            return self.client.post(
                reverse("teacher:teacher_whatsapp_send"),
                {
                    "student_user_id": self.student.id,
                    "message": "Hello from teacher",
                    "course_id": str(
                        self.course.id if teacher == self.teacher else self.other_course.id
                    ),
                    "target_phone": self.parent_phone,
                },
                format="json",
            )

    def test_inbound_reply_routes_to_sending_teacher(self):
        send = self._send_as(self.teacher, "SMTEACHEROUT00000000000000000001")
        self.assertEqual(send.status_code, status.HTTP_201_CREATED, send.data)

        inbound = store_inbound_whatsapp(
            message_sid="SMTEACHERIN000000000000000000001",
            parent_phone_e164=self.parent_phone,
            profile_name="Parent",
            body="Thanks",
        )
        self.assertIsNotNone(inbound)
        inbound.refresh_from_db()
        self.assertEqual(inbound.teacher_id, self.teacher.id)
        self.assertEqual(inbound.course_id, self.course.id)

    def test_inbound_without_teacher_outbound_stays_unassigned(self):
        inbound = store_inbound_whatsapp(
            message_sid="SMUNASSIGNED00000000000000000001",
            parent_phone_e164="+15550009999",
            profile_name="New",
            body="Hello academy",
        )
        self.assertIsNotNone(inbound)
        inbound.refresh_from_db()
        self.assertIsNone(inbound.teacher_id)

    def test_teacher_thread_hides_other_teacher_messages(self):
        self.assertEqual(
            self._send_as(self.teacher, "SMTEACHEROUT00000000000000000002").status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(
            self._send_as(self.other_teacher, "SMOTHEROUT0000000000000000000002").status_code,
            status.HTTP_201_CREATED,
        )
        store_inbound_whatsapp(
            message_sid="SMTEACHERIN000000000000000000002",
            parent_phone_e164=self.parent_phone,
            profile_name="Parent",
            body="Reply to latest",
        )

        self.client.force_authenticate(user=self.teacher)
        thread_url = reverse(
            "teacher:teacher_student_outbound_thread",
            kwargs={"student_id": self.student.id},
        )
        r = self.client.get(
            thread_url,
            {
                "channel": "whatsapp",
                "recipient_type": "parent",
                "course_id": str(self.course.id),
                "target_phone": self.parent_phone,
            },
        )
        self.assertEqual(r.status_code, status.HTTP_200_OK, r.data)
        bodies = [row["body"] for row in r.json()["thread"]]
        self.assertIn("Hello from teacher", bodies)
        outbound_teachers = WhatsAppMessage.objects.filter(
            direction=WhatsAppMessage.Direction.OUTBOUND,
            body="Hello from teacher",
        )
        self.assertEqual(outbound_teachers.filter(teacher=self.teacher).count(), 1)
        self.assertEqual(
            len([row for row in r.json()["thread"] if row["direction"] == "outbound"]),
            1,
        )

        self.client.force_authenticate(user=self.other_teacher)
        r2 = self.client.get(
            thread_url,
            {
                "channel": "whatsapp",
                "recipient_type": "parent",
                "course_id": str(self.other_course.id),
                "target_phone": self.parent_phone,
            },
        )
        self.assertEqual(r2.status_code, status.HTTP_200_OK, r2.data)
        other_outbound = [
            row for row in r2.json()["thread"] if row["direction"] == "outbound"
        ]
        self.assertEqual(len(other_outbound), 1)
        inbound_for_other = [
            row for row in r2.json()["thread"] if row["direction"] == "inbound"
        ]
        self.assertEqual(len(inbound_for_other), 1)

        self.client.force_authenticate(user=self.teacher)
        r3 = self.client.get(
            thread_url,
            {
                "channel": "whatsapp",
                "recipient_type": "parent",
                "course_id": str(self.course.id),
                "target_phone": self.parent_phone,
            },
        )
        inbound_for_first = [
            row for row in r3.json()["thread"] if row["direction"] == "inbound"
        ]
        self.assertEqual(inbound_for_first, [])

    def test_unread_count_and_mark_read_are_teacher_scoped(self):
        self._send_as(self.teacher, "SMTEACHEROUT00000000000000000003")
        inbound = store_inbound_whatsapp(
            message_sid="SMTEACHERIN000000000000000000003",
            parent_phone_e164=self.parent_phone,
            profile_name="Parent",
            body="Unread reply",
        )
        inbound.refresh_from_db()
        self.assertEqual(inbound.teacher_id, self.teacher.id)

        self.client.force_authenticate(user=self.other_teacher)
        other_count = self.client.get(reverse("teacher:teacher_whatsapp_unread_count"))
        self.assertEqual(other_count.status_code, status.HTTP_200_OK)
        self.assertEqual(other_count.json()["total_unread"], 0)

        self.client.force_authenticate(user=self.teacher)
        mine = self.client.get(reverse("teacher:teacher_whatsapp_unread_count"))
        self.assertEqual(mine.json()["total_unread"], 1)

        mark = self.client.post(
            reverse(
                "teacher:teacher_student_outbound_thread_mark_read",
                kwargs={"student_id": self.student.id},
            ),
            {
                "channel": "whatsapp",
                "recipient_type": "parent",
                "course_id": str(self.course.id),
                "target_phone": self.parent_phone,
            },
            format="json",
        )
        self.assertEqual(mark.status_code, status.HTTP_200_OK, mark.data)
        self.assertEqual(mark.json()["marked"], 1)
        after = self.client.get(reverse("teacher:teacher_whatsapp_unread_count"))
        self.assertEqual(after.json()["total_unread"], 0)

    def test_muse_pending_skips_teacher_routed_inbound(self):
        WhatsAppMessagingSettings.objects.all().delete()
        WhatsAppMessagingSettings.objects.create(
            default_handler_mode=WhatsAppMessagingSettings.DefaultHandlerMode.MUSE
        )
        self._send_as(self.teacher, "SMTEACHEROUT00000000000000000004")
        store_inbound_whatsapp(
            message_sid="SMTEACHERIN000000000000000000004",
            parent_phone_e164=self.parent_phone,
            profile_name="Parent",
            body="Teacher reply",
        )
        url = reverse("bridge-whatsapp-pending")
        r = self.client.get(url, HTTP_AUTHORIZATION="Bearer bridge-secret-test")
        self.assertEqual(r.status_code, 200)
        bodies = [item["body"] for item in (r.json().get("items") or [])]
        self.assertNotIn("Teacher reply", bodies)

    def test_stale_teacher_outbound_does_not_claim_reply(self):
        self._send_as(self.teacher, "SMTEACHEROUT00000000000000000005")
        outbound = WhatsAppMessage.objects.get(
            twilio_message_sid="SMTEACHEROUT00000000000000000005"
        )
        WhatsAppMessage.objects.filter(pk=outbound.pk).update(
            created_at=timezone.now() - timedelta(hours=30)
        )
        inbound = store_inbound_whatsapp(
            message_sid="SMTEACHERIN000000000000000000005",
            parent_phone_e164=self.parent_phone,
            profile_name="Parent",
            body="Late reply",
        )
        inbound.refresh_from_db()
        self.assertIsNone(inbound.teacher_id)

    def _activate_class_started_template(self):
        WhatsAppContentTemplate.objects.update_or_create(
            name="class_started",
            defaults={
                "label": "Course has started",
                "content_sid": "HXaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                "body_template": (
                    "Hello, this is SBTY Academy. Just to let you know that the {{2}} class "
                    "has started for {{1}}. We're glad to have you with us!"
                ),
                "variables": [
                    {"key": "1", "source": "student_name"},
                    {"key": "2", "source": "course_title"},
                ],
                "is_active": True,
            },
        )

    def test_teacher_lists_active_whatsapp_templates(self):
        self._activate_class_started_template()
        self.client.force_authenticate(user=self.teacher)
        r = self.client.get(reverse("teacher:teacher_whatsapp_templates"))
        self.assertEqual(r.status_code, status.HTTP_200_OK, r.data)
        templates = r.json()["templates"]
        self.assertEqual(len(templates), 1)
        self.assertEqual(templates[0]["slug"], "class_started")
        self.assertIn("{course_title}", templates[0]["body_template"])
        self.assertIn("{student_name}", templates[0]["body_template"])

    def test_template_send_works_when_window_closed(self):
        self._activate_class_started_template()
        conv = WhatsAppConversation.objects.get(parent_phone_e164=self.parent_phone)
        conv.last_inbound_at = timezone.now() - timedelta(hours=30)
        conv.save(update_fields=["last_inbound_at"])

        self.client.force_authenticate(user=self.teacher)
        with patch(
            "communication.services.whatsapp_outbound.send_whatsapp",
            return_value=("SMTEMPLATESEND000000000000000001", "queued"),
        ) as send_mock:
            closed = self.client.post(
                reverse("teacher:teacher_whatsapp_send"),
                {
                    "student_user_id": self.student.id,
                    "message": "Free form should fail",
                    "course_id": str(self.course.id),
                    "target_phone": self.parent_phone,
                },
                format="json",
            )
            self.assertEqual(closed.status_code, status.HTTP_400_BAD_REQUEST)

            sent = self.client.post(
                reverse("teacher:teacher_whatsapp_send"),
                {
                    "student_user_id": self.student.id,
                    "template_name": "class_started",
                    "course_id": str(self.course.id),
                    "target_phone": self.parent_phone,
                },
                format="json",
            )
        self.assertEqual(sent.status_code, status.HTTP_201_CREATED, sent.data)
        kwargs = send_mock.call_args.kwargs
        self.assertEqual(kwargs["content_sid"], "HXaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
        self.assertEqual(kwargs["content_variables"]["1"], "Jaden")
        self.assertEqual(kwargs["content_variables"]["2"], "WhatsApp Course")
        outbound = WhatsAppMessage.objects.get(
            twilio_message_sid="SMTEMPLATESEND000000000000000001"
        )
        self.assertEqual(outbound.teacher_id, self.teacher.id)
        self.assertEqual(outbound.template_name, "class_started")
        self.assertIn("WhatsApp Course", outbound.body)
        self.assertIn("Jaden", outbound.body)

    def test_window_open_even_if_parent_messaged_admin_first(self):
        inbound = store_inbound_whatsapp(
            message_sid="SMADMINFIRST00000000000000000001",
            parent_phone_e164=self.parent_phone,
            profile_name="Parent",
            body="Hello academy first",
        )
        inbound.refresh_from_db()
        self.assertIsNone(inbound.teacher_id)

        self.client.force_authenticate(user=self.teacher)
        r = self.client.get(
            reverse("teacher:teacher_whatsapp_window"),
            {
                "student_user_id": self.student.id,
                "course_id": str(self.course.id),
                "target_phone": self.parent_phone,
            },
        )
        self.assertEqual(r.status_code, status.HTTP_200_OK, r.data)
        self.assertTrue(r.json()["window_open"])
        self.assertFalse(r.json()["opted_out"])

    def test_window_closed_when_last_inbound_is_stale(self):
        conv = WhatsAppConversation.objects.get(parent_phone_e164=self.parent_phone)
        conv.last_inbound_at = timezone.now() - timedelta(hours=30)
        conv.save(update_fields=["last_inbound_at"])

        self.client.force_authenticate(user=self.teacher)
        r = self.client.get(
            reverse("teacher:teacher_whatsapp_window"),
            {
                "student_user_id": self.student.id,
                "course_id": str(self.course.id),
                "target_phone": self.parent_phone,
            },
        )
        self.assertEqual(r.status_code, status.HTTP_200_OK, r.data)
        self.assertFalse(r.json()["window_open"])

    def test_other_teacher_cannot_check_window(self):
        self.client.force_authenticate(user=self.other_teacher)
        r = self.client.get(
            reverse("teacher:teacher_whatsapp_window"),
            {
                "student_user_id": self.student.id,
                "course_id": str(self.course.id),
                "target_phone": self.parent_phone,
            },
        )
        self.assertEqual(r.status_code, status.HTTP_404_NOT_FOUND)

    def test_other_teacher_cannot_send_template(self):
        self._activate_class_started_template()
        self.client.force_authenticate(user=self.other_teacher)
        r = self.client.post(
            reverse("teacher:teacher_whatsapp_send"),
            {
                "student_user_id": self.student.id,
                "template_name": "class_started",
                "course_id": str(self.course.id),
                "target_phone": self.parent_phone,
            },
            format="json",
        )
        self.assertEqual(r.status_code, status.HTTP_404_NOT_FOUND)

    @override_settings(
        TWILIO_ACCOUNT_SID="",
        TWILIO_AUTH_TOKEN="",
        TWILIO_FROM_NUMBER="",
        TWILIO_WHATSAPP_FROM="",
    )
    def test_twilio_config_error_is_human_readable_and_alerts_slack(self):
        self.client.force_authenticate(user=self.teacher)
        with patch("communication.services.whatsapp_errors.notify_error_alert") as notify:
            r = self.client.post(
                reverse("teacher:teacher_whatsapp_send"),
                {
                    "student_user_id": self.student.id,
                    "message": "Hello from teacher",
                    "course_id": str(self.course.id),
                    "target_phone": self.parent_phone,
                },
                format="json",
            )
        self.assertEqual(r.status_code, status.HTTP_503_SERVICE_UNAVAILABLE, r.data)
        self.assertEqual(
            r.json()["error"],
            "WhatsApp could not be sent right now. Please try again.",
        )
        self.assertNotIn("TWILIO_ACCOUNT_SID", r.json()["error"])
        notify.assert_called_once()
        self.assertEqual(
            notify.call_args.kwargs["error_code"],
            "whatsapp_twilio_not_configured",
        )
        self.assertIn("TWILIO_ACCOUNT_SID", notify.call_args.kwargs["log_message"])
        self.assertEqual(notify.call_args.kwargs["source"], "WhatsApp")

    def test_twilio_rest_error_is_human_readable_and_alerts_slack(self):
        from twilio.base.exceptions import TwilioRestException

        self.client.force_authenticate(user=self.teacher)
        with patch(
            "communication.services.whatsapp_outbound.send_whatsapp",
            side_effect=TwilioRestException(400, "/Messages", "Unable to create record"),
        ):
            with patch(
                "communication.services.whatsapp_errors.notify_error_alert"
            ) as notify:
                r = self.client.post(
                    reverse("teacher:teacher_whatsapp_send"),
                    {
                        "student_user_id": self.student.id,
                        "message": "Hello from teacher",
                        "course_id": str(self.course.id),
                        "target_phone": self.parent_phone,
                    },
                    format="json",
                )
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, r.data)
        self.assertEqual(
            r.json()["error"],
            "WhatsApp could not be sent right now. Please try again.",
        )
        notify.assert_called_once()
        self.assertEqual(
            notify.call_args.kwargs["error_code"],
            "whatsapp_twilio_send_failed",
        )
        self.assertIn("Unable to create record", notify.call_args.kwargs["log_message"])

    def test_window_closed_stays_teacher_facing_without_slack(self):
        conv = WhatsAppConversation.objects.get(parent_phone_e164=self.parent_phone)
        conv.last_inbound_at = timezone.now() - timedelta(hours=25)
        conv.save(update_fields=["last_inbound_at"])
        self.client.force_authenticate(user=self.teacher)
        with patch("communication.services.whatsapp_errors.notify_error_alert") as notify:
            r = self.client.post(
                reverse("teacher:teacher_whatsapp_send"),
                {
                    "student_user_id": self.student.id,
                    "message": "Hello from teacher",
                    "course_id": str(self.course.id),
                    "target_phone": self.parent_phone,
                },
                format="json",
            )
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, r.data)
        self.assertIn("24-hour messaging window is closed", r.json()["error"])
        notify.assert_not_called()
