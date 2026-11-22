"""Structured reply for one teacher-assistant turn."""

from pydantic import BaseModel, Field


class TeacherAssistantTurnOut(BaseModel):
    message: str = Field(description="What the student should read next.")
    satisfied: bool = Field(
        description="True only when the student's latest answer meets the teacher's question."
    )
