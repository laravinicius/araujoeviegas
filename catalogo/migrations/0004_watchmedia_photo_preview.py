from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalogo", "0003_watch_gallery"),
    ]

    operations = [
        migrations.AddField(
            model_name="watchmedia",
            name="preview",
            field=models.CharField(blank=True, db_index=True, max_length=40),
        ),
        migrations.AddField(
            model_name="watchmedia",
            name="width",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="watchmedia",
            name="preview_width",
            field=models.PositiveSmallIntegerField(default=0),
        ),
    ]
