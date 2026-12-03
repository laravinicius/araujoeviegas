from django.conf import settings
from django.db import models
from django.utils.functional import cached_property


class Brand(models.Model):
    name = models.CharField(max_length=120)
    key = models.CharField(max_length=360, unique=True, editable=False)
    logo_slug = models.SlugField(blank=True, editable=False)
    logo_file = models.CharField(max_length=40, blank=True, db_index=True)
    logo_preview = models.CharField(max_length=40, blank=True, db_index=True)
    logo_width = models.PositiveSmallIntegerField(default=0)
    logo_preview_width = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["key"]

    @property
    def logo_assets(self):
        return {name for name in (self.logo_file, self.logo_preview) if name}

    def __str__(self):
        return self.name


class Watch(models.Model):
    class Line(models.TextChoices):
        PREMIUM = "premium", "Premium"
        C = "linha-c", "Linha C"

    class Gender(models.TextChoices):
        MASCULINE = "masc", "Masculino"
        FEMININE = "fem", "Feminino"
        UNISEX = "unisex", "Unissex"

    name = models.CharField(max_length=120)
    model = models.CharField(max_length=120, blank=True)
    # Older watches may have been saved before the brand became required in the portal.
    brand = models.ForeignKey(Brand, null=True, on_delete=models.PROTECT, related_name="watches")
    line = models.CharField(max_length=7, choices=Line.choices)
    details = models.TextField(max_length=2000, blank=True)
    gender = models.CharField(max_length=6, choices=Gender.choices, blank=True)
    published = models.BooleanField(default=False, db_index=True)
    revision = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    @cached_property
    def photos(self):
        return [item for item in self.media.all() if item.kind == WatchMedia.Kind.PHOTO]

    @cached_property
    def videos(self):
        return [item for item in self.media.all() if item.kind == WatchMedia.Kind.VIDEO]

    @cached_property
    def cover_src(self):
        if self.photos:
            return self.photos[0].preview_src
        return next((video.poster_src for video in self.videos if video.poster), "")

    @property
    def gallery(self):
        return {
            "photo": [{"src": photo.preview_src, "srcset": photo.photo_srcset} for photo in self.photos],
            "video": [
                {"src": video.src, "poster": video.poster_src or self.cover_src}
                for video in self.videos
            ],
        }

    def __str__(self):
        return self.name


class WatchMedia(models.Model):
    class Kind(models.TextChoices):
        PHOTO = "photo"
        VIDEO = "video"

    watch = models.ForeignKey(Watch, related_name="media", on_delete=models.CASCADE)
    kind = models.CharField(max_length=5, choices=Kind.choices)
    url = models.URLField(max_length=2048, blank=True)
    file = models.CharField(max_length=40, blank=True, db_index=True)
    poster = models.CharField(max_length=40, blank=True, db_index=True)
    preview = models.CharField(max_length=40, blank=True, db_index=True)
    width = models.PositiveSmallIntegerField(default=0)
    preview_width = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["pk"]

    @property
    def src(self):
        return self.url or settings.MEDIA_URL + self.file

    @property
    def preview_src(self):
        return settings.MEDIA_URL + self.preview if self.preview else self.src

    @property
    def photo_srcset(self):
        if self.preview and not self.url and 0 < self.preview_width < self.width:
            return f"{self.preview_src} {self.preview_width}w, {self.src} {self.width}w"
        return ""

    @property
    def poster_src(self):
        return settings.MEDIA_URL + self.poster if self.poster else ""

    @property
    def stored_assets(self):
        return {name for name in (self.file, self.poster, self.preview) if name}
