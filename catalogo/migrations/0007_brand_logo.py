from importlib import import_module

from django.db import migrations, models
from django.utils.text import slugify


def attach_existing_logos(apps, schema_editor):
    initial_brands = import_module("catalogo.migrations.0006_brand_registration").INITIAL_BRANDS
    brands = apps.get_model("catalogo", "Brand").objects.using(schema_editor.connection.alias)
    for name in initial_brands:
        brands.filter(name=name).update(logo_slug=slugify(name))


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0006_brand_registration")]

    operations = [
        migrations.AddField(model_name="brand", name="logo_slug", field=models.SlugField(blank=True, editable=False)),
        migrations.RunPython(attach_existing_logos, migrations.RunPython.noop),
    ]
