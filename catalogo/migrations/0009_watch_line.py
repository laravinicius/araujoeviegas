from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0008_brand_logo_upload")]

    operations = [
        migrations.AddField(
            model_name="watch",
            name="line",
            field=models.CharField(
                choices=[("premium", "Premium"), ("linha-c", "Linha C")],
                default="",
                max_length=7,
            ),
            preserve_default=False,
        ),
    ]
