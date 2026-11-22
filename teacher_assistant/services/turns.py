"""Save a student answer, call the model, and clear the thread when it is satisfied."""

from __future__ import annotations

from django.db import transaction

from teacher_assistant.models import TeacherAssistantConversation
from teacher_assistant.services.runner import run_teacher_assistant_turn
from teacher_assistant.services.text import question_plain_text, resolve_assistant_context

MAX_STORED_MESSAGES = 40


def public_messages(raw) -> list[dict]:
    if not isinstance(raw, list):
        return []
    cleaned = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role in ("student", "assistant") and isinstance(content, str) and content.strip():
            cleaned.append({"role": role, "content": content.strip()})
    return cleaned


def append_student_answer(*, user, event, lesson, answer: str) -> tuple[TeacherAssistantConversation, list[dict]]:
    """Append the new answer and return the full list the model should see."""
    with transaction.atomic():
        conversation, _created = TeacherAssistantConversation.objects.select_for_update().get_or_create(
            student=user,
            event=event,
        )
        if not (conversation.context_text or "").strip():
            conversation.context_text = resolve_assistant_context(
                teacher_context=event.explanation or "",
                lesson_body=getattr(lesson, "tutorx_content", "") or "",
            )
        messages = public_messages(conversation.messages)
        messages.append({"role": "student", "content": answer.strip()})
        if len(messages) > MAX_STORED_MESSAGES:
            messages = messages[-MAX_STORED_MESSAGES:]
        conversation.messages = messages
        conversation.save(update_fields=["messages", "context_text", "updated_at"])
        return conversation, messages


def drop_last_student_answer(conversation: TeacherAssistantConversation) -> None:
    """The model never replied, so the answer can be sent again."""
    with transaction.atomic():
        locked = TeacherAssistantConversation.objects.select_for_update().get(pk=conversation.pk)
        messages = public_messages(locked.messages)
        if messages and messages[-1]["role"] == "student":
            messages = messages[:-1]
        locked.messages = messages
        locked.save(update_fields=["messages", "updated_at"])


def finish_turn(*, conversation: TeacherAssistantConversation, lesson_title: str, question: str, messages: list[dict]) -> dict:
    result = run_teacher_assistant_turn(
        lesson_title=lesson_title,
        question=question_plain_text(question),
        context=conversation.context_text or "",
        messages=messages,
    )
    if not result.get("success"):
        drop_last_student_answer(conversation)
        return result

    payload = result.get("result") or {}
    reply = (payload.get("message") or "").strip()
    satisfied = bool(payload.get("satisfied"))
    messages = list(messages) + [{"role": "assistant", "content": reply}]

    try:
        with transaction.atomic():
            locked = TeacherAssistantConversation.objects.select_for_update().get(pk=conversation.pk)
            if satisfied:
                locked.delete()
            else:
                locked.messages = messages[-MAX_STORED_MESSAGES:]
                locked.save(update_fields=["messages", "updated_at"])
    except TeacherAssistantConversation.DoesNotExist:
        pass

    return {
        "success": True,
        "message": reply,
        "satisfied": satisfied,
        "messages": messages,
        "result": payload,
        "provider": result.get("provider") or "",
        "model_id": result.get("model_id") or "",
    }
