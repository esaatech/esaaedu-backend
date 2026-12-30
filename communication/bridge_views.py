"""Muse bridge API for WhatsApp."""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.exceptions import Throttled
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from backend.rate_limit_middleware import fixed_window_allow
from communication.bridge_auth import BridgeApiKeyAuthentication
from communication.models import (
    WhatsAppBridgeIdempotency,
    WhatsAppConversation,
    WhatsAppMessage,
    WhatsAppMessagingSettings,
)
from communication.services.staff_whatsapp_ui import serialize_conversation_detail
from communication.services.whatsapp_conversation import conversation_window_open, recent_history
from communication.services.whatsapp_mode import effective_handler_mode, muse_should_handle
from communication.services.whatsapp_outbound import (
    OptedOutError,
    WindowClosedError,
    send_whatsapp_freeform_to_conversation,
)

logger = logging.getLogger(__name__)

MUSE_CLAIM_TTL = timedelta(minutes=10)


class BridgeRateLimitedAPIView(APIView):
    authentication_classes = [BridgeApiKeyAuthentication]
    permission_classes = [AllowAny]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        limit = int(getattr(settings, "SBTY_BRIDGE_RATE_LIMIT_PER_MINUTE", 60) or 60)
        key = f"bridge:{getattr(request, 'auth', 'key')}"
        if not fixed_window_allow(f"wa_bridge:{key}", limit, 60):
            raise Throttled(detail="Rate limit exceeded")


class BridgeHealthView(BridgeRateLimitedAPIView):
    def get(self, request):
        solo = WhatsAppMessagingSettings.get_solo()
        return Response(
            {
                "ok": True,
                "default_handler_mode": solo.default_handler_mode,
            }
        )


class BridgeWhatsAppPendingView(BridgeRateLimitedAPIView):
    def get(self, request):
        since_raw = (request.query_params.get("since") or "").strip()
        since_dt = parse_datetime(since_raw) if since_raw else None
        try:
            limit = int(request.query_params.get("limit") or 50)
        except ValueError:
            limit = 50
        limit = max(1, min(limit, 50))
        now = timezone.now()
        claim_expired_before = now - MUSE_CLAIM_TTL

        pending_q = Q(
            direction=WhatsAppMessage.Direction.INBOUND,
            handled_at__isnull=True,
            teacher_id__isnull=True,
        )
        if since_dt:
            pending_q &= Q(created_at__gte=since_dt)

        solo = WhatsAppMessagingSettings.get_solo()
        muse_q = Q(handler_mode_override=WhatsAppConversation.HandlerModeOverride.MUSE)
        if solo.default_handler_mode == WhatsAppMessagingSettings.DefaultHandlerMode.MUSE:
            muse_q |= Q(handler_mode_override="")
        # backend_agent / manual defaults: only explicit muse override is polled
        muse_conv_ids = WhatsAppConversation.objects.filter(
            muse_q,
            opted_out_at__isnull=True,
        ).values_list("pk", flat=True)

        qs = (
            WhatsAppMessage.objects.filter(pending_q, conversation_id__in=muse_conv_ids)
            .select_related("conversation")
            .order_by("created_at")[: limit * 2]
        )

        items = []
        for msg in qs:
            if msg.claimed_by == "muse" and msg.claimed_at and msg.claimed_at > claim_expired_before:
                continue
            conv = msg.conversation
            items.append(
                {
                    "message_id": str(msg.pk),
                    "conversation_id": str(conv.pk),
                    "parent_phone_e164": conv.parent_phone_e164,
                    "profile_name": conv.profile_name,
                    "body": msg.body,
                    "media": [],
                    "received_at": msg.created_at.isoformat(),
                    "window_expires_at": (
                        (conv.last_inbound_at + timedelta(hours=24)).isoformat()
                        if conv.last_inbound_at
                        else None
                    ),
                    "recent_history": recent_history(conv, limit=10),
                }
            )
            WhatsAppMessage.objects.filter(pk=msg.pk).update(
                claimed_by="muse",
                claimed_at=now,
            )
            if len(items) >= limit:
                break

        return Response({"items": items})


class BridgeWhatsAppReplyView(BridgeRateLimitedAPIView):
    def post(self, request):
        conv_id = request.data.get("conversation_id")
        reply_to = request.data.get("in_reply_to_message_id")
        body = (request.data.get("body") or "").strip()
        idem_key = (request.META.get("HTTP_IDEMPOTENCY_KEY") or "").strip()

        if not conv_id or not body:
            return Response(
                {"error": "conversation_id and body are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        conv = get_object_or_404(WhatsAppConversation, pk=conv_id)
        if idem_key:
            existing = WhatsAppBridgeIdempotency.objects.filter(
                idempotency_key=idem_key,
                conversation=conv,
            ).first()
            if existing:
                return Response(existing.response_payload, status=status.HTTP_200_OK)

        if not muse_should_handle(conv):
            return Response({"error": "conversation_not_muse"}, status=status.HTTP_409_CONFLICT)
        if conv.opted_out_at:
            return Response({"error": "opted_out"}, status=status.HTTP_409_CONFLICT)
        if not conversation_window_open(conv):
            return Response({"error": "window_closed"}, status=status.HTTP_409_CONFLICT)

        in_reply = None
        if reply_to:
            in_reply = get_object_or_404(WhatsAppMessage, pk=reply_to, conversation=conv)

        try:
            out = send_whatsapp_freeform_to_conversation(
                conversation=conv,
                body=body,
                sent_by=WhatsAppMessage.SentBy.MUSE,
                in_reply_to=in_reply,
            )
        except WindowClosedError:
            return Response({"error": "window_closed"}, status=status.HTTP_409_CONFLICT)
        except OptedOutError:
            return Response({"error": "opted_out"}, status=status.HTTP_409_CONFLICT)

        payload = {
            "message_id": str(out.pk),
            "twilio_message_sid": out.twilio_message_sid,
            "status": out.status,
        }
        if idem_key:
            WhatsAppBridgeIdempotency.objects.create(
                idempotency_key=idem_key,
                conversation=conv,
                response_payload=payload,
            )
        return Response(payload, status=status.HTTP_201_CREATED)


class BridgeWhatsAppAckView(BridgeRateLimitedAPIView):
    def post(self, request):
        message_id = request.data.get("message_id")
        action = (request.data.get("action") or "").strip()
        note = (request.data.get("note") or "").strip()
        if not message_id or action not in ("handled_no_reply", "escalate"):
            return Response({"error": "invalid_request"}, status=status.HTTP_400_BAD_REQUEST)

        msg = get_object_or_404(
            WhatsAppMessage.objects.select_related("conversation"),
            pk=message_id,
            direction=WhatsAppMessage.Direction.INBOUND,
        )
        conv = msg.conversation
        now = timezone.now()
        if action == "handled_no_reply":
            WhatsAppMessage.objects.filter(pk=msg.pk).update(
                handled_at=now,
                handled_by="muse",
                claimed_by="",
                claimed_at=None,
            )
            return Response({"ok": True})

        conv.status = WhatsAppConversation.Status.NEEDS_HUMAN
        conv.escalation_note = note[:2000]
        conv.save(update_fields=["status", "escalation_note", "updated_at"])
        WhatsAppMessage.objects.filter(pk=msg.pk).update(
            handled_at=now,
            handled_by="muse",
        )
        return Response({"ok": True, "status": conv.status})


class BridgeWhatsAppConversationView(BridgeRateLimitedAPIView):
    def get(self, request, conversation_id):
        conv = get_object_or_404(WhatsAppConversation, pk=conversation_id)
        data = serialize_conversation_detail(conv)
        data["effective_handler_mode"] = effective_handler_mode(conv)
        return Response(data)