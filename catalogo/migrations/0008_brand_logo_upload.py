from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0007_brand_logo")]

    operations = [
        migrations.AddField(
            model_name="brand", name="logo_file", field=models.CharField(blank=True, db_index=True, max_length=40),
        ),
        migrations.AddField(
            model_name="brand", name="logo_preview", field=models.CharField(blank=True, db_index=True, max_length=40),
        ),
        migrations.AddField(
            model_name="brand", name="logo_width", field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="brand", name="logo_preview_width", field=models.PositiveSmallIntegerField(default=0),
        ),
    ]
