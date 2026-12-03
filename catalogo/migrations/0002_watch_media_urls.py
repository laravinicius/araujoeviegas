from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="watch",
            name="photo_url",
            field=models.URLField(blank=True, max_length=2048),
        ),
        migrations.AddField(
            model_name="watch",
            name="video_url",
            field=models.URLField(blank=True, max_length=2048),
        ),
    ]
