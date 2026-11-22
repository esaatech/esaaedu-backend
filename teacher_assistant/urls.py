from django.urls import path

from teacher_assistant.views import TeacherAssistantTurnView

urlpatterns = [
    path(
        "lessons/<uuid:lesson_id>/turns/",
        TeacherAssistantTurnView.as_view(),
        name="teacher-assistant-turns",
    ),
]
