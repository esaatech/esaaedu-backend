"""WhatsApp webhook and bridge tests."""

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from communication.models import WhatsAppConversation, WhatsAppMessage, WhatsAppMessagingSettings
from communication.services.whatsapp_inbound import store_inbound_whatsapp


@override_settings(
    TWILIO_ACCOUNT_SID="ACtest",
    TWILIO_AUTH_TOKEN="test_token",
    TWILIO_FROM_NUMBER="+15550001111",
    SBTY_BRIDGE_API_KEY="bridge-secret-test",
)
class WhatsAppInboundStoreTests(APITestCase):
    def test_idempotent_message_sid(self):
        store_inbound_whatsapp(
            message_sid="SM12345678901234567890123456789012",
            parent_phone_e164="+15551234567",
            profile_name="Test",
            body="Hello",
        )
        again = store_inbound_whatsapp(
            message_sid="SM12345678901234567890123456789012",
            parent_phone_e164="+15551234567",
            profile_name="Test",
            body="Hello",
        )
        self.assertIsNone(again)
        self.assertEqual(WhatsAppMessage.objects.count(), 1)

    def test_stop_sets_opt_out(self):
        store_inbound_whatsapp(
            message_sid="SM22222222222222222222222222222222",
            parent_phone_e164="+15559998888",
            profile_name="",
            body="STOP",
        )
        conv = WhatsAppConversation.objects.get(parent_phone_e164="+15559998888")
        self.assertIsNotNone(conv.opted_out_at)


@override_settings(SBTY_BRIDGE_API_KEY="bridge-secret-test")
class BridgeApiTests(APITestCase):
    def test_health_requires_key(self):
        url = reverse("bridge-health")
        r = self.client.get(url)
        self.assertIn(r.status_code, (401, 403))

    def test_health_with_key(self):
        url = reverse("bridge-health")
        r = self.client.get(url, HTTP_AUTHORIZATION="Bearer bridge-secret-test")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json().get("ok"))

    def test_pending_claims_for_muse_default(self):
        WhatsAppMessagingSettings.objects.all().delete()
        WhatsAppMessagingSettings.objects.create(
            default_handler_mode=WhatsAppMessagingSettings.DefaultHandlerMode.MUSE
        )
        conv = WhatsAppConversation.objects.create(parent_phone_e164="+15551112222")
        WhatsAppMessage.objects.create(
            conversation=conv,
            direction=WhatsAppMessage.Direction.INBOUND,
            twilio_message_sid="SM33333333333333333333333333333333",
            body="Hi",
            sent_by=WhatsAppMessage.SentBy.PARENT,
        )
        url = reverse("bridge-whatsapp-pending")
        r = self.client.get(url, HTTP_AUTHORIZATION="Bearer bridge-secret-test")
        self.assertEqual(r.status_code, 200)
        items = r.json().get("items") or []
        self.assertEqual(len(items), 1)
        msg = WhatsAppMessage.objects.get(pk=items[0]["message_id"])
        self.assertEqual(msg.claimed_by, "muse")