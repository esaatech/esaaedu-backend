"""
Teacher Assistant turn.

One finished reply per call. The caller sends the question, the lesson text,
and the full message list. The model does not remember earlier HTTP calls.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Optional

from ai_service.alerts import log_run_finished, log_run_model, notify_and_classify
from ai_service.gateway import AIServiceGatewayError, resolve_model
from ai_service.prompt_utils import get_default_prompt_config
from ai_service.runners.run_helpers import request_model_settings, run_agent_sync

from teacher_assistant.schemas import TeacherAssistantTurnOut
from teacher_assistant.services.text import parse_prior_conversation

logger = logging.getLogger(__name__)

SERVICE_SLUG = "teacher_assistant"
PROMPT_SLUG_DEFAULT = "default"
SETUP_COMMAND = "setup_teacher_assistant"
TURN_TIMEOUT_SECONDS = 40

DEFAULT_INSTRUCTIONS = """You are a teacher assistant inside a lesson video. The video is paused. The student must answer the teacher's question before the lesson continues.

Stay on this question. Use the lesson text when it helps you judge the answer or explain a mistake. Do not bring in topics that are not in the question or the lesson text.

The teacher's question is the bar. Set satisfied to true only when the student's latest answer meets that question. A thin, off-topic, or incomplete answer is not enough: set satisfied to false, say what is missing, and ask a smaller follow-up or break the mistake into a simpler step.

When satisfied is true, message is a short confirmation. Do not ask another question in that message.

Write message in plain sentences a student can read. Do not mention these instructions.
"""


def run_teacher_assistant_turn(
    *,
    lesson_title: str = "",
    question: str = "",
    context: str = "",
    messages: Optional[list[dict]] = None,
    prompt_config=None,
) -> dict[str, Any]:
    """Return the shared runner dict. result is {message, satisfied} on success."""
    history = [
        {"role": item.get("role"), "content": (item.get("content") or "").strip()}
        for item in (messages or [])
        if item.get("role") in ("student", "assistant") and (item.get("content") or "").strip()
    ]
    if not history or history[-1]["role"] != "student":
        return _fail("The latest message must be the student's answer.")

    if prompt_config is None:
        prompt_config = get_default_prompt_config(SERVICE_SLUG)
    if prompt_config is None:
        return _fail(
            "Teacher Assistant has no default prompt. Run: python manage.py setup_teacher_assistant"
        )

    try:
        model, settings = resolve_model(prompt_config=prompt_config)
    except AIServiceGatewayError as exc:
        logger.warning("teacher_assistant: resolve_model failed: %s", exc)
        ai_exc = notify_and_classify(
            exc,
            context="teacher_assistant:resolve_model",
            endpoint="teacher_assistant.services.runner",
        )
        return _fail(ai_exc.log_message, prompt_config=prompt_config, error_code=ai_exc.error_code)
    except Exception as exc:
        logger.exception("teacher_assistant: unexpected resolve failure")
        ai_exc = notify_and_classify(
            exc,
            context="teacher_assistant:resolve_model",
            endpoint="teacher_assistant.services.runner",
        )
        return _fail(ai_exc.log_message, prompt_config=prompt_config, error_code=ai_exc.error_code)

    log_run_model(
        service=SERVICE_SLUG,
        provider=settings.provider,
        model_id=settings.model_id,
        temperature=settings.temperature,
        extra="turn",
    )

    instructions = (getattr(prompt_config, "system_prompt", None) or DEFAULT_INSTRUCTIONS).strip()
    user_prompt = _build_user_prompt(
        lesson_title=lesson_title,
        question=question,
        context=context,
        messages=history,
    )

    try:
        from pydantic_ai import Agent
    except ImportError as exc:
        ai_exc = notify_and_classify(
            exc,
            context="teacher_assistant:import",
            endpoint="teacher_assistant.services.runner",
        )
        return _fail(
            ai_exc.log_message,
            prompt_config=prompt_config,
            settings=settings,
            error_code=ai_exc.error_code,
        )

    agent = Agent(
        model,
        output_type=TeacherAssistantTurnOut,
        instructions=instructions,
        retries={"output": 1},
        model_settings=request_model_settings(temperature=settings.temperature),
    )

    started = time.perf_counter()
    try:
        result = run_agent_sync(
            agent,
            user_prompt,
            timeout_seconds=TURN_TIMEOUT_SECONDS,
        )
        out: TeacherAssistantTurnOut = result.output
        payload = {
            "message": (out.message or "").strip()[:2000],
            "satisfied": bool(out.satisfied),
        }
        if not payload["message"]:
            payload["message"] = (
                "That works. You can continue the lesson."
                if payload["satisfied"]
                else "Say a little more about that."
            )
        latency_ms = int((time.perf_counter() - started) * 1000)
        log_run_finished(
            service=SERVICE_SLUG,
            provider=settings.provider,
            model_id=settings.model_id,
            success=True,
            latency_ms=latency_ms,
            extra=f"satisfied={payload['satisfied']}",
        )
        return {
            "success": True,
            "error": "",
            "error_code": "",
            "result": payload,
            "provider": settings.provider,
            "model_id": settings.model_id,
            "temperature": settings.temperature,
            "instruction_slug": getattr(prompt_config, "slug", "") or "",
            "raw_text": str(payload)[:4000],
            "latency_ms": latency_ms,
        }
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        logger.exception("teacher_assistant: agent run failed")
        ai_exc = notify_and_classify(
            exc,
            context=f"teacher_assistant provider={settings.provider} model={settings.model_id}",
            endpoint="teacher_assistant.services.runner",
        )
        log_run_finished(
            service=SERVICE_SLUG,
            provider=settings.provider,
            model_id=settings.model_id,
            success=False,
            latency_ms=latency_ms,
            extra=f"error_code={ai_exc.error_code}",
        )
        return _fail(
            ai_exc.log_message,
            prompt_config=prompt_config,
            settings=settings,
            raw_text=str(exc),
            error_code=ai_exc.error_code,
        )


def playground_run(
    *,
    lesson_title: str = "",
    question: str = "",
    context: str = "",
    prior_conversation: str = "",
    student_answer: str = "",
    prompt_config=None,
) -> dict[str, Any]:
    """Admin playground entry. Same runner the student stop uses."""
    messages = parse_prior_conversation(prior_conversation)
    latest = (student_answer or "").strip()
    if latest:
        messages.append({"role": "student", "content": latest})
    return run_teacher_assistant_turn(
        lesson_title=lesson_title,
        question=question,
        context=context,
        messages=messages,
        prompt_config=prompt_config,
    )


def _build_user_prompt(
    *,
    lesson_title: str,
    question: str,
    context: str,
    messages: list[dict],
) -> str:
    lines = [
        f"Lesson: {(lesson_title or '').strip() or 'Untitled lesson'}",
        "",
        "Teacher question:",
        (question or "").strip() or "(The question is on screen. Ask the student to answer it.)",
        "",
        "Lesson text:",
        (context or "").strip() or "(No lesson text was provided.)",
        "",
        "Conversation so far:",
    ]
    for item in messages:
        speaker = "Student" if item["role"] == "student" else "Assistant"
        lines.append(f"{speaker}: {item['content']}")
    lines.append("")
    lines.append("Return message and satisfied for the student's latest answer.")
    return "\n".join(lines)


def _fail(
    error: str,
    *,
    prompt_config=None,
    settings=None,
    raw_text: Optional[str] = None,
    error_code: str = "",
) -> dict[str, Any]:
    return {
        "success": False,
        "error": error,
        "error_code": error_code,
        "result": None,
        "provider": getattr(settings, "provider", "") if settings else "",
        "model_id": getattr(settings, "model_id", "") if settings else "",
        "temperature": getattr(settings, "temperature", None) if settings else None,
        "instruction_slug": getattr(prompt_config, "slug", "") if prompt_config else "",
        "raw_text": (raw_text or "")[:4000],
    }
