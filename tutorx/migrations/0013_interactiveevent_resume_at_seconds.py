from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tutorx', '0012_interactiveevent_timestamp_milliseconds'),
    ]

    operations = [
        migrations.AddField(
            model_name='interactiveevent',
            name='resume_at_seconds',
            field=models.DecimalField(
                blank=True,
                decimal_places=3,
                help_text='If set, Continue seeks here. If empty, playback continues from the pause.',
                max_digits=8,
                null=True,
            ),
        ),
    ]
