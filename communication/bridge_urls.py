from django.urls import path

from communication import bridge_views

urlpatterns = [
    path("health/", bridge_views.BridgeHealthView.as_view(), name="bridge-health"),
    path(
        "whatsapp/pending/",
        bridge_views.BridgeWhatsAppPendingView.as_view(),
        name="bridge-whatsapp-pending",
    ),
    path(
        "whatsapp/reply/",
        bridge_views.BridgeWhatsAppReplyView.as_view(),
        name="bridge-whatsapp-reply",
    ),
    path(
        "whatsapp/ack/",
        bridge_views.BridgeWhatsAppAckView.as_view(),
        name="bridge-whatsapp-ack",
    ),
    path(
        "whatsapp/conversations/<uuid:conversation_id>/",
        bridge_views.BridgeWhatsAppConversationView.as_view(),
        name="bridge-whatsapp-conversation",
    ),
]