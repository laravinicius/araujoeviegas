import re
from unicodedata import combining, normalize

from django.db import migrations, models
from django.db.models import deletion


INITIAL_BRANDS = (
    "Audemars Piguet", "Bulova", "Bvlgari", "Calvin Klein", "Cartier", "Casio", "Citizen", "Edifice",
    "G-SHOCK", "Gucci", "Hublot", "IWC Schaffhausen", "Jacob & Co.", "Jaeger-LeCoultre",
    "Montblanc", "Omega", "Panerai", "Patek Philippe", "Richard Mille", "Seiko", "TAG Heuer",
    "Tissot", "Vacheron Constantin", "Victorinox",
)


def legacy_brand_key(name):
    decomposed = normalize("NFD", name.casefold())
    folded = "".join(character for character in decomposed if not combining(character))
    key = "".join(re.findall(r"[^\W_]+", folded))
    return "iwcschaffhausen" if key == "iwc" else key or folded or name


def register_existing_brands(apps, schema_editor):
    database = schema_editor.connection.alias
    brands = apps.get_model("catalogo", "Brand").objects.using(database)
    watches = apps.get_model("catalogo", "Watch").objects.using(database)
    legacy_names = dict.fromkeys(watches.order_by("pk").values_list("legacy_brand", flat=True))
    brand_ids = {}
    for name in INITIAL_BRANDS:
        key = legacy_brand_key(name)
        brand_ids[key] = brands.create(name=name, key=key).pk
    for raw_name in legacy_names:
        name = " ".join(raw_name.split())
        if not name:
            continue
        key = legacy_brand_key(name)
        if key not in brand_ids:
            brand_ids[key] = brands.create(name=name, key=key).pk
        watches.filter(legacy_brand=raw_name).update(brand_id=brand_ids[key])


def restore_brand_names(apps, schema_editor):
    database = schema_editor.connection.alias
    brands = apps.get_model("catalogo", "Brand").objects.using(database)
    watches = apps.get_model("catalogo", "Watch").objects.using(database)
    for pk, name in brands.values_list("pk", "name"):
        watches.filter(brand_id=pk).update(legacy_brand=name)


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0005_watch_metadata")]

    operations = [
        migrations.CreateModel(
            name="Brand",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120)),
                ("key", models.CharField(max_length=360, unique=True, editable=False)),
            ],
            options={"ordering": ["key"]},
        ),
        migrations.RenameField(model_name="watch", old_name="brand", new_name="legacy_brand"),
        migrations.AddField(
            model_name="watch", name="brand",
            field=models.ForeignKey(null=True, on_delete=deletion.PROTECT, related_name="watches", to="catalogo.brand"),
        ),
        migrations.RunPython(register_existing_brands, restore_brand_names),
        migrations.RemoveField(model_name="watch", name="legacy_brand"),
    ]
