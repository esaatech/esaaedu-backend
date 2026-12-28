"""Apply Twilio status callbacks to WhatsApp outbound messages."""

from __future__ import annotations

from django.utils import timezone

from communication.models import WhatsAppMessage


def apply_whatsapp_message_status(
    *,
    message_sid: str,
    status: str,
    error_code: str = "",
    error_message: str = "",
) -> int:
    sid = (message_sid or "").strip()
    if not sid:
        return 0
    st = (status or "").strip().lower()[:20]
    code = (error_code or "").strip()[:32]
    msg = (error_message or "").strip()[:500]
    status_map = {
        "queued": WhatsAppMessage.DeliveryStatus.QUEUED,
        "sent": WhatsAppMessage.DeliveryStatus.SENT,
        "delivered": WhatsAppMessage.DeliveryStatus.DELIVERED,
        "read": WhatsAppMessage.DeliveryStatus.READ,
        "failed": WhatsAppMessage.DeliveryStatus.FAILED,
        "undelivered": WhatsAppMessage.DeliveryStatus.UNDELIVERED,
    }
    delivery = status_map.get(st, st or WhatsAppMessage.DeliveryStatus.QUEUED)
    return WhatsAppMessage.objects.filter(
        twilio_message_sid=sid,
        direction=WhatsAppMessage.Direction.OUTBOUND,
    ).update(
        status=delivery,
        error_code=code,
        error_message=msg,
    )