from django.db import migrations, models


CLASS_STARTED_BODY = (
    "Hello, this is SBTY Academy. Just to let you know that the {{2}} class "
    "has started for {{1}}. We're glad to have you with us!"
)
CLASS_STARTED_VARIABLES = [
    {"key": "1", "source": "student_name"},
    {"key": "2", "source": "course_title"},
]


def seed_class_started(apps, schema_editor):
    WhatsAppContentTemplate = apps.get_model("communication", "WhatsAppContentTemplate")
    WhatsAppContentTemplate.objects.update_or_create(
        name="class_started",
        defaults={
            "label": "Course has started",
            "body_template": CLASS_STARTED_BODY,
            "variables": CLASS_STARTED_VARIABLES,
            "is_active": False,
        },
    )


def unseed_class_started(apps, schema_editor):
    WhatsAppContentTemplate = apps.get_model("communication", "WhatsAppContentTemplate")
    WhatsAppContentTemplate.objects.filter(name="class_started", content_sid="").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("communication", "0011_whatsapp_handler_agent"),
    ]

    operations = [
        migrations.AddField(
            model_name="whatsappcontenttemplate",
            name="body_template",
            field=models.TextField(
                blank=True,
                default="",
                help_text="Approved WhatsApp body with {{1}} / {{2}} placeholders, used for teacher preview.",
            ),
        ),
        migrations.AlterField(
            model_name="whatsappcontenttemplate",
            name="content_sid",
            field=models.CharField(blank=True, default="", max_length=34),
        ),
        migrations.AlterField(
            model_name="whatsappcontenttemplate",
            name="variables",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text=(
                    'Twilio ContentVariables mapping, e.g. '
                    '[{"key":"1","source":"student_name"},{"key":"2","source":"course_title"}].'
                ),
            ),
        ),
        migrations.RunPython(seed_class_started, unseed_class_started),
    ]
