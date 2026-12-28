from django.urls import path

from communication.staff_whatsapp_views import (
    StaffWhatsAppConversationDetailApiView,
    StaffWhatsAppConversationPatchApiView,
    StaffWhatsAppSendApiView,
    StaffWhatsAppSettingsApiView,
    StaffWhatsAppThreadListApiView,
)

urlpatterns = [
    path("threads/", StaffWhatsAppThreadListApiView.as_view(), name="staff_whatsapp_threads"),
    path("settings/", StaffWhatsAppSettingsApiView.as_view(), name="staff_whatsapp_settings"),
    path("send/", StaffWhatsAppSendApiView.as_view(), name="staff_whatsapp_send"),
    path(
        "conversations/<uuid:conversation_id>/",
        StaffWhatsAppConversationDetailApiView.as_view(),
        name="staff_whatsapp_conversation_detail",
    ),
    path(
        "conversations/<uuid:conversation_id>/handler/",
        StaffWhatsAppConversationPatchApiView.as_view(),
        name="staff_whatsapp_conversation_handler",
    ),
]