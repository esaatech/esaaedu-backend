from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tutorx', '0011_teacher_assistant'),
    ]

    operations = [
        migrations.AlterField(
            model_name='interactiveevent',
            name='timestamp_seconds',
            field=models.DecimalField(decimal_places=3, max_digits=8),
        ),
    ]
