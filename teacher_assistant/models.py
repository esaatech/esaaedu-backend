"""
Teacher Assistant.

This app owns the pause-and-talk stop: the saved conversation, the model call,
and the Admin playground. TutorX still stores the timestamp on the video.
Audio and a talking head can be added here later without folding them into TutorX.
"""

import uuid

from django.conf import settings
from django.db import models


class TeacherAssistantConversation(models.Model):
    """One student (or previewing teacher) talking through one assistant stop."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="teacher_assistant_conversations",
    )
    event = models.ForeignKey(
        "tutorx.InteractiveEvent",
        on_delete=models.CASCADE,
        related_name="assistant_conversations",
    )
    messages = models.JSONField(default=list, blank=True)
    context_text = models.TextField(
        blank=True,
        help_text="Lesson text sent with every turn. Filled once, on the first answer.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Teacher Assistant conversation"
        verbose_name_plural = "Teacher Assistant conversations"
        constraints = [
            models.UniqueConstraint(
                fields=["student", "event"],
                name="uniq_teacher_assistant_student_event",
            )
        ]

    def __str__(self) -> str:
        return f"Assistant conversation {self.student_id} @ {self.event_id}"


class TeacherAssistantPlayground(models.Model):
    """Admin playground for the teacher_assistant AI service."""

    title = models.CharField(max_length=200, default="Teacher Assistant probe")
    prompt_config = models.ForeignKey(
        "ai_service.AIPromptConfiguration",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="teacher_assistant_playground_runs",
        help_text="Blank uses the default prompt for slug teacher_assistant.",
    )
    lesson_title = models.CharField(max_length=300, blank=True, default="Nouns")
    question = models.TextField(default="What is a noun?")
    context = models.TextField(
        blank=True,
        default="A noun is a word that names a person, a place, a thing, or an idea.",
        help_text="Lesson text. Leave blank to see how the model behaves with no transcript.",
    )
    prior_conversation = models.TextField(
        blank=True,
        help_text="Optional earlier turns, one per line: student: ... or assistant: ...",
    )
    student_answer = models.TextField(default="A noun is a naming word.")
    notes = models.TextField(blank=True)

    succeeded = models.BooleanField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    result_json = models.JSONField(null=True, blank=True)
    provider = models.CharField(max_length=32, blank=True)
    model_id = models.CharField(max_length=128, blank=True)
    temperature = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    instruction_slug = models.CharField(max_length=80, blank=True)
    raw_response_text = models.TextField(blank=True)
    last_run_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Teacher Assistant playground"
        verbose_name_plural = "Teacher Assistant playgrounds"

    def __str__(self) -> str:
        return self.title or f"Teacher Assistant playground #{self.pk}"
