"""Plain text for the teacher assistant. No Django imports, so tests can run alone."""

from __future__ import annotations

import json

MAX_CONTEXT_CHARS = 16000
MAX_QUESTION_CHARS = 4000


def _inline_text(node) -> str:
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(_inline_text(item) for item in node)
    if isinstance(node, dict):
        if isinstance(node.get("text"), str):
            return node["text"]
        parts: list[str] = []
        for key in ("content", "children"):
            if key in node:
                parts.append(_inline_text(node[key]))
        return "".join(parts)
    return ""


def lesson_body_plain_text(raw: str) -> str:
    """TutorX lesson body (BlockNote JSON) as readable paragraphs."""
    text = (raw or "").strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return text

    if isinstance(parsed, list):
        paragraphs = []
        for block in parsed:
            line = _inline_text(block).strip()
            if line:
                paragraphs.append(line)
        if paragraphs:
            return "\n".join(paragraphs)

    extracted = _inline_text(parsed).strip()
    return extracted or text


def resolve_assistant_context(*, teacher_context: str, lesson_body: str) -> str:
    """Teacher paste wins. An empty box uses the whole lesson body."""
    pasted = (teacher_context or "").strip()
    if pasted:
        return pasted[:MAX_CONTEXT_CHARS]
    return lesson_body_plain_text(lesson_body)[:MAX_CONTEXT_CHARS]


def question_plain_text(raw: str) -> str:
    return lesson_body_plain_text(raw)[:MAX_QUESTION_CHARS]


def parse_prior_conversation(raw: str) -> list[dict]:
    """Lines like 'student: ...' and 'assistant: ...' become a message list."""
    messages: list[dict] = []
    current: dict | None = None
    for line in (raw or "").splitlines():
        stripped = line.strip()
        lower = stripped.lower()
        role = None
        rest = None
        for label, mapped in (("student:", "student"), ("assistant:", "assistant")):
            if lower.startswith(label):
                role = mapped
                rest = stripped[len(label) :].strip()
                break
        if role:
            current = {"role": role, "content": rest}
            messages.append(current)
        elif current is not None and stripped:
            current["content"] = (current["content"] + "\n" + stripped).strip()
    return [message for message in messages if (message.get("content") or "").strip()]
