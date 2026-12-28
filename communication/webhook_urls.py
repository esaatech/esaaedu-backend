"""
Inbound provider webhooks (Twilio SMS, future WhatsApp, etc.).

Mount under api/webhooks/ from backend/urls.py.
"""
from django.urls import path

from communication import views
from communication import whatsapp_webhook_views

urlpatterns = [
    path(
        "twilio/sms/",
        views.TwilioInboundSmsWebhookView.as_view(),
        name="twilio-sms-inbound",
    ),
    path(
        "twilio/sms/status/",
        views.TwilioSmsStatusWebhookView.as_view(),
        name="twilio-sms-status",
    ),
    path(
        "twilio/whatsapp/",
        whatsapp_webhook_views.TwilioInboundWhatsAppWebhookView.as_view(),
        name="twilio-whatsapp-inbound",
    ),
    path(
        "twilio/whatsapp/status/",
        whatsapp_webhook_views.TwilioWhatsAppStatusWebhookView.as_view(),
        name="twilio-whatsapp-status",
    ),
]
