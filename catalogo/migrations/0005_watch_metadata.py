from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalogo", "0004_watchmedia_photo_preview"),
    ]

    operations = [
        migrations.AddField(
            model_name="watch", name="brand",
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.AddField(
            model_name="watch", name="model",
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.AddField(
            model_name="watch", name="details",
            field=models.TextField(blank=True, max_length=2000),
        ),
        migrations.AddField(
            model_name="watch", name="gender",
            field=models.CharField(
                blank=True, max_length=6,
                choices=[("masc", "Masculino"), ("fem", "Feminino"), ("unisex", "Unissex")],
            ),
        ),
    ]
