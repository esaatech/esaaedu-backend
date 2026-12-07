from django.db import migrations

DEFAULT_INSTRUCTIONS = """You are a teacher assistant inside a lesson video. The video is paused. The student must answer the teacher's question before the lesson continues.

Stay on this question. Use the lesson text when it helps you judge the answer or explain a mistake. Do not bring in topics that are not in the question or the lesson text.

The teacher's question is the bar. Set satisfied to true only when the student's latest answer meets that question. A thin, off-topic, or incomplete answer is not enough: set satisfied to false, say what is missing, and ask a smaller follow-up or break the mistake into a simpler step.

When satisfied is true, message is a short confirmation. Do not ask another question in that message.

Write message in plain sentences a student can read. Do not mention these instructions.
"""

GEMINI_MODEL_IDS = (
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.5-flash-lite",
)


def seed_teacher_assistant(apps, schema_editor):
    AIModel = apps.get_model("ai_service", "AIModel")
    AIService = apps.get_model("ai_service", "AIService")
    AIPromptConfiguration = apps.get_model("ai_service", "AIPromptConfiguration")

    gemini_model = None
    for model_id in GEMINI_MODEL_IDS:
        gemini_model = AIModel.objects.filter(
            provider="gemini",
            model_id=model_id,
            is_active=True,
        ).first()
        if gemini_model:
            break
    if gemini_model is None:
        print(
            "teacher_assistant seed skipped: no active Gemini AIModel. "
            "Run python manage.py setup_teacher_assistant after setup_ai_models."
        )
        return

    service, _created = AIService.objects.get_or_create(
        slug="teacher_assistant",
        defaults={
            "name": "Teacher Assistant",
            "description": (
                "Conversational check at a TutorX video stop. The student answers "
                "in text. The model follows up until the answer meets the question."
            ),
            "is_active": True,
        },
    )
    AIPromptConfiguration.objects.get_or_create(
        service=service,
        slug="default",
        defaults={
            "name": "Teacher Assistant — Default",
            "system_prompt": DEFAULT_INSTRUCTIONS,
            "ai_model": gemini_model,
            "temperature": "0.40",
            "is_active": True,
            "is_default": True,
        },
    )


def unseed_teacher_assistant(apps, schema_editor):
    AIService = apps.get_model("ai_service", "AIService")
    AIService.objects.filter(slug="teacher_assistant").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("teacher_assistant", "0001_teacher_assistant"),
        ("ai_service", "0015_studiovisualplayground_kind_concept_only"),
    ]

    operations = [
        migrations.RunPython(seed_teacher_assistant, unseed_teacher_assistant),
    ]
