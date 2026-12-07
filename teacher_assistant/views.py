import uuid

from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from courses.models import Lesson
from courses.permissions import user_is_course_member
from tutorx.models import InteractiveEvent, InteractiveVideo

from teacher_assistant.models import TeacherAssistantConversation
from teacher_assistant.services.turns import append_student_answer, finish_turn, public_messages


def _lesson_for_assistant(lesson_id):
    lesson = get_object_or_404(Lesson, id=lesson_id)
    if lesson.type != "tutorx":
        return None, Response(
            {"error": "This lesson is not a TutorX lesson"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return lesson, None


def user_can_use_teacher_assistant(user, lesson) -> bool:
    if user_is_course_member(user, lesson.course):
        return True
    profile = getattr(user, "student_profile", None)
    if profile is None:
        return False
    from student.models import EnrolledCourse

    return EnrolledCourse.objects.filter(
        student_profile=profile,
        course=lesson.course,
        status__in=["active", "completed"],
    ).exists()


def _event_id(raw) -> str | None:
    try:
        return str(uuid.UUID(str(raw or "").strip()))
    except (ValueError, TypeError, AttributeError):
        return None


def _assistant_event(lesson, event_id):
    try:
        video = lesson.interactive_video
    except InteractiveVideo.DoesNotExist:
        return None
    events = InteractiveEvent.objects.filter(
        interactive_video=video,
        event_type="assistant",
    )
    if event_id:
        match = events.filter(id=event_id).first()
        if match is not None:
            return match
    # A resave used to mint a new id, so an open lesson can still be holding the old one.
    # With a single stop on the video, that stop is the one the student is answering.
    rows = list(events[:2])
    if len(rows) == 1:
        return rows[0]
    return None


class TeacherAssistantTurnView(APIView):
    """
    One answer per POST. The server keeps the message list and the lesson text.

    GET  /api/teacher-assistant/lessons/<lesson_id>/turns/?event_id=
    POST /api/teacher-assistant/lessons/<lesson_id>/turns/
         { "event_id": "...", "answer": "..." }
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, lesson_id):
        lesson, error = _lesson_for_assistant(lesson_id)
        if error:
            return error
        if not user_can_use_teacher_assistant(request.user, lesson):
            return Response(
                {"error": "Only the course teacher or enrolled students can use this stop"},
                status=status.HTTP_403_FORBIDDEN,
            )
        event_id = _event_id(request.query_params.get("event_id"))
        event = _assistant_event(lesson, event_id) if event_id else None
        if event is None:
            return Response({"error": "Assistant stop not found"}, status=status.HTTP_404_NOT_FOUND)
        conversation = TeacherAssistantConversation.objects.filter(
            student=request.user,
            event=event,
        ).first()
        return Response({"messages": public_messages(conversation.messages) if conversation else []})

    def post(self, request, lesson_id):
        lesson, error = _lesson_for_assistant(lesson_id)
        if error:
            return error
        if not user_can_use_teacher_assistant(request.user, lesson):
            return Response(
                {"error": "Only the course teacher or enrolled students can use this stop"},
                status=status.HTTP_403_FORBIDDEN,
            )
        event_id = _event_id(request.data.get("event_id"))
        answer = request.data.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            return Response({"error": "Write an answer before you submit."}, status=status.HTTP_400_BAD_REQUEST)
        answer = answer.strip()
        if len(answer) > 4000:
            return Response({"error": "That answer is too long."}, status=status.HTTP_400_BAD_REQUEST)
        event = _assistant_event(lesson, event_id)
        if event is None:
            return Response({"error": "Assistant stop not found"}, status=status.HTTP_404_NOT_FOUND)

        conversation, messages = append_student_answer(
            user=request.user,
            event=event,
            lesson=lesson,
            answer=answer,
        )
        outcome = finish_turn(
            conversation=conversation,
            lesson_title=lesson.title or "",
            question=event.prompt or "",
            messages=messages,
        )
        if not outcome.get("success"):
            return Response(
                {"error": outcome.get("error") or "The assistant could not reply. Try again."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(
            {
                "message": outcome["message"],
                "satisfied": outcome["satisfied"],
                "messages": outcome["messages"],
            }
        )
