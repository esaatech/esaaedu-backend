import json

from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from ai_service.admin_playground import AIPlaygroundAdminMixin

from teacher_assistant.models import TeacherAssistantConversation, TeacherAssistantPlayground
from teacher_assistant.services.runner import playground_run


@admin.register(TeacherAssistantConversation)
class TeacherAssistantConversationAdmin(admin.ModelAdmin):
    list_display = ("student", "event", "updated_at")
    search_fields = ("student__email", "event__title")
    raw_id_fields = ("student", "event")
    readonly_fields = ("created_at", "updated_at")


@admin.register(TeacherAssistantPlayground)
class TeacherAssistantPlaygroundAdmin(AIPlaygroundAdminMixin, admin.ModelAdmin):
    change_form_template = (
        "admin/teacher_assistant/teacherassistantplayground/change_form.html"
    )
    playground_runner = staticmethod(playground_run)
    playground_input_fields = (
        "lesson_title",
        "question",
        "context",
        "prior_conversation",
        "student_answer",
    )

    list_display = ("title", "succeeded", "provider", "model_id", "last_run_at")
    list_filter = ("succeeded", "provider")
    search_fields = ("title", "question", "notes", "error_message")
    autocomplete_fields = ("prompt_config",)
    readonly_fields = (
        "succeeded_display",
        "error_message_display",
        "result_json_display",
        "provider",
        "model_id",
        "temperature",
        "instruction_slug",
        "raw_response_text_display",
        "last_run_at",
        "created_at",
        "updated_at",
    )
    fieldsets = (
        (
            None,
            {
                "fields": (
                    "title",
                    "prompt_config",
                    "lesson_title",
                    "question",
                    "context",
                    "prior_conversation",
                    "student_answer",
                    "notes",
                )
            },
        ),
        (
            "Last run results",
            {
                "fields": (
                    "succeeded_display",
                    "error_message_display",
                    "result_json_display",
                    "provider",
                    "model_id",
                    "temperature",
                    "instruction_slug",
                    "raw_response_text_display",
                    "last_run_at",
                )
            },
        ),
        (
            "Timestamps",
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )

    @admin.display(description="Succeeded")
    def succeeded_display(self, obj):
        if obj.succeeded is True:
            return format_html('<img src="/static/admin/img/icon-yes.svg" alt="True">')
        if obj.succeeded is False:
            return format_html('<img src="/static/admin/img/icon-no.svg" alt="False">')
        return "—"

    @admin.display(description="Error")
    def error_message_display(self, obj):
        if not obj.error_message:
            return "—"
        return format_html(
            '<span style="color:#ba2121;white-space:pre-wrap;">{}</span>',
            obj.error_message,
        )

    @admin.display(description="Result JSON")
    def result_json_display(self, obj):
        if obj.result_json is None:
            return "—"
        body = json.dumps(obj.result_json, indent=2, default=str)
        return format_html(
            '<pre id="ai-playground-ro-result" style="white-space:pre-wrap;font-size:12px;max-height:420px;overflow:auto;'
            'background:#0d1117;color:#e6edf3;padding:14px;border-radius:6px;margin:0;">{}</pre>',
            body[:200000],
        )

    @admin.display(description="Raw response")
    def raw_response_text_display(self, obj):
        if not obj.raw_response_text:
            return "—"
        return format_html(
            '<pre style="white-space:pre-wrap;font-size:12px;max-height:280px;overflow:auto;'
            'background:#f8f9fa;padding:12px;border-radius:6px;margin:0;">{}</pre>',
            obj.raw_response_text[:14000],
        )

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        extra_context = extra_context or {}
        opts = self.model._meta
        basename = f"{opts.app_label}_{opts.model_name}"
        extra_context["ai_playground_run_url"] = reverse(f"admin:{basename}_run_preview")
        if object_id:
            extra_context["ai_playground_persist_url"] = reverse(
                f"admin:{basename}_persist_run",
                args=[object_id],
            )
        else:
            extra_context["ai_playground_persist_url"] = ""
        return super().changeform_view(request, object_id, form_url, extra_context)
