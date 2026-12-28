import logging

from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework.views import APIView

from communication.services.phone import normalize_whatsapp_address
from communication.services.twilio_sms import validate_inbound_webhook_signature
from communication.services.whatsapp_delivery import apply_whatsapp_message_status
from communication.services.whatsapp_inbound import parse_inbound_from_request, store_inbound_whatsapp
from communication.models import WhatsAppMessage

logger = logging.getLogger(__name__)


@method_decorator(csrf_exempt, name="dispatch")
class TwilioInboundWhatsAppWebhookView(APIView):
    permission_classes = []
    authentication_classes = []

    def get(self, request):
        return HttpResponse("Twilio WhatsApp inbound webhook — use POST.", status=200, content_type="text/plain")

    def head(self, request):
        return HttpResponse(status=200)

    def post(self, request):
        if not validate_inbound_webhook_signature(request):
            return HttpResponse("Forbidden", status=403)

        parsed = parse_inbound_from_request(request)
        message_sid = parsed["message_sid"]
        from_raw = (request.POST.get("From") or "").strip()
        if not message_sid or not from_raw:
            return HttpResponse("Bad Request", status=400)

        if WhatsAppMessage.objects.filter(twilio_message_sid=message_sid).exists():
            return HttpResponse('<Response/>', status=200, content_type="text/xml")

        try:
            parent_phone = normalize_whatsapp_address(from_raw)
        except ValueError:
            return HttpResponse("Bad Request", status=400)

        store_inbound_whatsapp(
            message_sid=message_sid,
            parent_phone_e164=parent_phone,
            profile_name=parsed["profile_name"],
            body=parsed["body"],
            media=parsed["media"],
        )
        return HttpResponse('<Response/>', status=200, content_type="text/xml")


@method_decorator(csrf_exempt, name="dispatch")
class TwilioWhatsAppStatusWebhookView(APIView):
    permission_classes = []
    authentication_classes = []

    def post(self, request):
        if not validate_inbound_webhook_signature(request):
            return HttpResponse("Forbidden", status=403)
        sid = (request.POST.get("MessageSid") or "").strip()
        st = (request.POST.get("MessageStatus") or "").strip()
        code = (request.POST.get("ErrorCode") or "").strip()
        err = (request.POST.get("ErrorMessage") or "").strip()[:500]
        if not sid:
            return HttpResponse("Bad Request", status=400)
        n = apply_whatsapp_message_status(
            message_sid=sid,
            status=st,
            error_code=code,
            error_message=err,
        )
        logger.debug("WhatsApp status sid=%s status=%s rows=%s", sid, st, n)
        return HttpResponse("", status=200, content_type="text/plain")