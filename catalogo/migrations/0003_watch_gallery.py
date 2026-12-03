from django.db import migrations, models
import django.db.models.deletion


def migrate_media(apps, schema_editor):
    Watch = apps.get_model("catalogo", "Watch")
    WatchMedia = apps.get_model("catalogo", "WatchMedia")
    database = schema_editor.connection.alias
    for watch in Watch.objects.using(database).iterator():
        media = []
        if watch.photo or watch.photo_url:
            media.append(WatchMedia(watch_id=watch.pk, kind="photo", file=watch.photo, url=watch.photo_url))
        if watch.video or watch.video_url:
            media.append(WatchMedia(
                watch_id=watch.pk, kind="video", file=watch.video, url=watch.video_url, poster=watch.poster,
            ))
        WatchMedia.objects.using(database).bulk_create(media)


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0002_watch_media_urls")]

    operations = [
        migrations.CreateModel(
            name="WatchMedia",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("photo", "Photo"), ("video", "Video")], max_length=5)),
                ("url", models.URLField(blank=True, max_length=2048)),
                ("file", models.CharField(blank=True, db_index=True, max_length=40)),
                ("poster", models.CharField(blank=True, db_index=True, max_length=40)),
                ("watch", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="media", to="catalogo.watch",
                )),
            ],
            options={"ordering": ["pk"]},
        ),
        migrations.RunPython(migrate_media),
        migrations.RemoveField(model_name="watch", name="photo"),
        migrations.RemoveField(model_name="watch", name="photo_url"),
        migrations.RemoveField(model_name="watch", name="video"),
        migrations.RemoveField(model_name="watch", name="video_url"),
        migrations.RemoveField(model_name="watch", name="poster"),
    ]
