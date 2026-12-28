"""Staff session APIs for WhatsApp inbox."""

from __future__ import annotations

import uuid

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from communication.models import WhatsAppConversation, WhatsAppHandlerModeAudit, WhatsAppMessage, WhatsAppMessagingSettings
from communication.services.phone import normalize_to_e164
from communication.services.staff_whatsapp_ui import (
    conversation_thread_summaries,
    mark_conversation_inbound_read,
    serialize_conversation_detail,
)
from communication.services.twilio_sms import TwilioNotConfiguredError
from communication.services.whatsapp_mode import effective_handler_mode
from communication.services.whatsapp_outbound import (
    TemplateRequiredError,
    WindowClosedError,
    resolve_conversation_for_phone_or_student,
    send_staff_whatsapp_reply,
    send_whatsapp_freeform_to_conversation,
    send_whatsapp_template_to_conversation,
)


class StaffWhatsAppThreadListApiView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    def get(self, request):
        try:
            recent_limit = int(request.query_params.get("recent_limit") or 25)
        except ValueError:
            recent_limit = 25
        unread_threads, recent_threads = conversation_thread_summaries(recent_limit=recent_limit)
        return Response(
            {
                "unread_threads": unread_threads,
                "recent_threads": recent_threads,
            }
        )


class StaffWhatsAppConversationDetailApiView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    def get(self, request, conversation_id):
        try:
            pk = uuid.UUID(str(conversation_id))
        except ValueError:
            return Response({"detail": "Invalid conversation id."}, status=status.HTTP_400_BAD_REQUEST)
        conv = get_object_or_404(WhatsAppConversation, pk=pk)
        mark_conversation_inbound_read(conv)
        return Response(serialize_conversation_detail(conv))


class StaffWhatsAppConversationPatchApiView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    def patch(self, request, conversation_id):
        try:
            pk = uuid.UUID(str(conversation_id))
        except ValueError:
            return Response({"detail": "Invalid conversation id."}, status=status.HTTP_400_BAD_REQUEST)
        conv = get_object_or_404(WhatsAppConversation, pk=pk)
        raw_mode = request.data.get("handler_mode_override")
        if raw_mode is not None:
            mode = str(raw_mode).strip().lower()
            allowed = {"", "muse", "manual", "backend_agent", "inherit", "default"}
            if mode not in allowed:
                return Response(
                    {
                        "detail": "handler_mode_override must be muse, agent, manual, or empty (use global).",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if mode in ("inherit", "default"):
                mode = ""
            old_eff = effective_handler_mode(conv)
            conv.handler_mode_override = mode
            conv.save(update_fields=["handler_mode_override", "updated_at"])
            WhatsAppHandlerModeAudit.objects.create(
                conversation=conv,
                changed_by=request.user,
                from_mode=old_eff,
                to_mode=effective_handler_mode(conv),
            )
        return Response(serialize_conversation_detail(conv))


class StaffWhatsAppSendApiView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    def post(self, request):
        mode = (request.data.get("mode") or "reply").strip().lower()
        message = (request.data.get("message") or "").strip()
        template_name = (request.data.get("template_name") or "").strip()
        template_variables = request.data.get("template_variables")

        if mode == "reply":
            raw_id = request.data.get("conversation_id")
            try:
                cid = uuid.UUID(str(raw_id))
            except (TypeError, ValueError):
                return Response({"detail": "conversation_id must be a UUID."}, status=status.HTTP_400_BAD_REQUEST)
            conv = get_object_or_404(WhatsAppConversation, pk=cid)
            latest_in = (
                conv.messages.filter(direction=WhatsAppMessage.Direction.INBOUND)
                .order_by("-created_at")
                .first()
            )
            try:
                out = send_staff_whatsapp_reply(
                    conversation=conv,
                    message_body=message,
                    in_reply_to=latest_in,
                )
            except WindowClosedError:
                return Response(
                    {"detail": "24-hour window closed; use an approved template."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            except ValueError as e:
                return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
            except TwilioNotConfiguredError:
                return Response(
                    {"detail": "Failed to send WhatsApp (check Twilio configuration)."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            return Response(
                {
                    "ok": True,
                    "message_id": str(out.pk),
                    "twilio_message_sid": out.twilio_message_sid,
                },
                status=status.HTTP_201_CREATED,
            )

        if mode == "compose_phone":
            raw_phone = (request.data.get("to_phone") or "").strip()
            if not raw_phone:
                return Response({"detail": "to_phone is required."}, status=status.HTTP_400_BAD_REQUEST)
            try:
                phone = normalize_to_e164(raw_phone)
            except ValueError as e:
                return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
            conv = resolve_conversation_for_phone_or_student(parent_phone_e164=phone)
            try:
                if template_name:
                    out = send_whatsapp_template_to_conversation(
                        conversation=conv,
                        template_name=template_name,
                        template_variables=template_variables if isinstance(template_variables, dict) else None,
                        sent_by=WhatsAppMessage.SentBy.HUMAN,
                    )
                elif message:
                    out = send_whatsapp_freeform_to_conversation(
                        conversation=conv,
                        body=message,
                        sent_by=WhatsAppMessage.SentBy.HUMAN,
                    )
                else:
                    return Response(
                        {"detail": "message or template_name is required."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            except (WindowClosedError, TemplateRequiredError):
                return Response(
                    {"detail": "24-hour window closed; provide template_name."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            except ValueError as e:
                return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
            except TwilioNotConfiguredError:
                return Response(
                    {"detail": "Failed to send WhatsApp (check Twilio configuration)."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            return Response(
                {
                    "ok": True,
                    "message_id": str(out.pk),
                    "twilio_message_sid": out.twilio_message_sid,
                },
                status=status.HTTP_201_CREATED,
            )

        return Response({"detail": 'mode must be "reply" or "compose_phone".'}, status=status.HTTP_400_BAD_REQUEST)


class StaffWhatsAppSettingsApiView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    def get(self, request):
        solo = WhatsAppMessagingSettings.get_solo()
        return Response({"default_handler_mode": solo.default_handler_mode})

    def patch(self, request):
        solo = WhatsAppMessagingSettings.get_solo()
        raw = request.data.get("default_handler_mode")
        if raw is not None:
            mode = str(raw).strip().lower()
            if mode not in (
                WhatsAppMessagingSettings.DefaultHandlerMode.MUSE,
                WhatsAppMessagingSettings.DefaultHandlerMode.BACKEND_AGENT,
                WhatsAppMessagingSettings.DefaultHandlerMode.MANUAL,
            ):
                return Response(
                    {"detail": "default_handler_mode must be muse, backend_agent, or manual."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            solo.default_handler_mode = mode
            solo.save(update_fields=["default_handler_mode", "updated_at"])
        return Response({"default_handler_mode": solo.default_handler_mode})