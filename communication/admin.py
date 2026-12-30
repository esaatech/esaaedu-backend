from urllib.parse import unquote

from django.contrib import admin
from django import forms
from django.utils.html import format_html

from communication.models import (
    MessageTemplate,
    SmsRoutingLog,
    WhatsAppContentTemplate,
    WhatsAppConversation,
    WhatsAppMessage,
    WhatsAppMessagingSettings,
)
from communication.services.inbound_processing import process_inbound_sms_routing
from communication.services.staff_sms_ui import mark_admin_queue_inbound_read


class MessageTemplateAdminForm(forms.ModelForm):
    class Meta:
        model = MessageTemplate
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False
        allowed_sms = ", ".join(MessageTemplate.allowed_variables_for_channel(MessageTemplate.Channel.SMS))
        self.fields["body_template"].help_text = (
            f"Allowed variables for SMS templates: {allowed_sms}. "
            "Unknown placeholders are rejected on save."
        )
        self.fields["variables"].required = False
        self.fields["variables"].disabled = True
        self.fields["variables"].initial = self.instance.variables if self.instance and self.instance.pk else []
        self.fields["variables"].help_text = (
            "Auto-derived from body_template placeholders."
        )


@admin.register(MessageTemplate)
class MessageTemplateAdmin(admin.ModelAdmin):
    form = MessageTemplateAdminForm
    readonly_fields = ("allowed_variables_notice",)
    fields = (
        "channel",
        "slug",
        "label",
        "allowed_variables_notice",
        "body_template",
        "subject_template",
        "variables",
        "is_active",
        "sort_order",
    )
    list_display = ("label", "channel", "slug", "is_active", "sort_order", "updated_at")
    list_filter = ("channel", "is_active")
    search_fields = ("label", "slug", "body_template")
    ordering = ("channel", "sort_order", "label")

    @admin.display(description="Allowed variables")
    def allowed_variables_notice(self, obj):
        allowed_sms = ", ".join(
            MessageTemplate.allowed_variables_for_channel(MessageTemplate.Channel.SMS)
        )
        return format_html(
            "<strong>Allowed SMS placeholders:</strong> {}. "
            "Unknown placeholders are rejected on save.",
            allowed_sms,
        )


@admin.action(description="Re-run inbound SMS correlation (reset pending, then match)")
def recorrelate_inbound_sms(modeladmin, request, queryset):
    """Fix stale rows or test after deploy: only inbound logs."""
    inbound = queryset.filter(direction=SmsRoutingLog.Direction.INBOUND)
    n = 0
    for log in inbound:
        SmsRoutingLog.objects.filter(pk=log.pk).update(
            inbound_routing=SmsRoutingLog.InboundRouting.PENDING,
            teacher_id=None,
            course_id=None,
            course_class_id=None,
            related_outbound_id=None,
        )
        process_inbound_sms_routing(log.pk)
        n += 1
    modeladmin.message_user(request, f"Re-correlated {n} inbound SMS log(s).")


@admin.register(SmsRoutingLog)
class SmsRoutingLogAdmin(admin.ModelAdmin):
    actions = (recorrelate_inbound_sms,)
    list_display = (
        "created_at",
        "direction",
        "inbound_routing",
        "read_at",
        "delivery_status",
        "delivery_error_code",
        "related_outbound",
        "student_phone",
        "teacher",
        "course",
        "twilio_message_sid",
    )
    list_filter = ("direction", "inbound_routing", "delivery_status")
    search_fields = ("student_phone", "twilio_message_sid", "body")
    readonly_fields = ("id", "created_at")
    raw_id_fields = ("teacher", "course", "course_class", "related_outbound")

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if object_id is not None and request.method == "GET":
            mark_admin_queue_inbound_read(unquote(object_id))
        return super().changeform_view(request, object_id, form_url, extra_context)


@admin.register(WhatsAppMessagingSettings)
class WhatsAppMessagingSettingsAdmin(admin.ModelAdmin):
    list_display = ("default_handler_mode", "updated_at")

    def has_add_permission(self, request):
        return not WhatsAppMessagingSettings.objects.exists()


@admin.register(WhatsAppConversation)
class WhatsAppConversationAdmin(admin.ModelAdmin):
    list_display = (
        "parent_phone_e164",
        "profile_name",
        "handler_mode_override",
        "status",
        "last_inbound_at",
        "opted_out_at",
    )
    search_fields = ("parent_phone_e164", "profile_name")
    list_filter = ("status", "handler_mode_override")
    raw_id_fields = ("student",)


@admin.register(WhatsAppMessage)
class WhatsAppMessageAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "direction",
        "sent_by",
        "status",
        "conversation",
        "twilio_message_sid",
    )
    list_filter = ("direction", "sent_by", "status")
    search_fields = ("twilio_message_sid", "body")
    raw_id_fields = ("conversation", "teacher", "course", "course_class", "in_reply_to")


@admin.register(WhatsAppContentTemplate)
class WhatsAppContentTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "label", "content_sid", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "content_sid", "label", "body_template")
