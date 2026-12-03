import json
import logging
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files import File
from django.core.files.storage import default_storage
from django.db import transaction
from django.shortcuts import get_object_or_404
from PIL import Image, ImageOps

from .brands import brand_key, fold_text
from .models import Brand, Watch, WatchMedia

logger = logging.getLogger(__name__)
FORMATS = ("JPEG", "PNG", "WEBP")
PHOTO_MAX_EDGE = 1440
PHOTO_PREVIEW_MAX_EDGE = 640


class StaleWatchError(Exception):
    pass


def prepare_photo(upload, destination, preview):
    try:
        with Image.open(upload, formats=FORMATS) as source:
            if source.width * source.height > 25_000_000:
                raise ValidationError("Use uma foto de até 25 megapixels.")
            if getattr(source, "is_animated", False):
                raise ValidationError("Envie uma foto estática.")
            ImageOps.exif_transpose(source, in_place=True)
            mode = "RGBA" if source.has_transparency_data else "RGB"
            photo = source if source.mode == mode else source.convert(mode)
            photo.thumbnail((PHOTO_MAX_EDGE, PHOTO_MAX_EDGE), Image.Resampling.LANCZOS)
            photo.save(destination, "WEBP", quality=82)
            width = photo.width

            preview_width = 0
            if max(photo.size) > PHOTO_PREVIEW_MAX_EDGE:
                photo.thumbnail((PHOTO_PREVIEW_MAX_EDGE, PHOTO_PREVIEW_MAX_EDGE), Image.Resampling.LANCZOS)
                photo.save(preview, "WEBP", quality=78)
                preview_width = photo.width
            return width, preview_width
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise ValidationError("Envie uma imagem JPG, PNG ou WebP válida.") from error


def run_media_tool(command):
    return subprocess.run(
        command, check=True, capture_output=True, timeout=45, stdin=subprocess.DEVNULL,
    ).stdout


def prepare_video(upload, workdir):
    source = workdir / "input.mp4"
    video = workdir / "video.mp4"
    poster = workdir / "poster.webp"
    if Path(upload.name).suffix.lower() != ".mp4":
        raise ValidationError("Selecione um arquivo MP4.")

    with source.open("wb") as file:
        for chunk in upload.chunks():
            file.write(chunk)

    try:
        info = json.loads(run_media_tool([
            "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-f", "mov",
            "-show_entries", "format=duration:stream=codec_type,codec_name,width,height:stream_disposition=attached_pic",
            "-of", "json", str(source),
        ]))
        streams = info.get("streams", [])
        motion = [item for item in streams if item["codec_type"] == "video" and not item.get("disposition", {}).get("attached_pic")]
        audio = [item for item in streams if item["codec_type"] == "audio"]
        duration = float(info["format"]["duration"])
        if (
            not motion or motion[0]["codec_name"] != "h264"
            or (audio and audio[0]["codec_name"] != "aac")
            or max(motion[0]["width"], motion[0]["height"]) > 4096
            or not 0 < duration < float("inf")
        ):
            raise ValueError("Unsupported video stream")

        run_media_tool([
            "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-f", "mov",
            "-i", str(source), "-map", "0:V:0", "-map", "0:a:0?", "-c", "copy",
            "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart", str(video),
        ])
        frame_time = str(min(duration * 0.1, 1))
        run_media_tool([
            "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-threads", "2",
            "-ss", frame_time, "-i", str(video), "-frames:v", "1", "-an", "-filter_threads", "1",
            "-vf", "scale=1280:1280:force_original_aspect_ratio=decrease", "-c:v", "libwebp",
            "-q:v", "85", str(poster),
        ])
        if not poster.is_file():
            raise ValueError("Missing video frame")
    except (subprocess.SubprocessError, KeyError, ValueError) as error:
        raise ValidationError("Use um MP4 válido com vídeo H.264, até 4K, e áudio AAC se houver som.") from error

    return video, poster


def delete_assets(names):
    for name in names:
        try:
            default_storage.delete(name)
        except OSError:
            logger.exception("Falha ao remover uma mídia substituída.")


def store_asset(source, stored):
    with source.open("rb") as file:
        name = default_storage.save(uuid4().hex + source.suffix, File(file))
    stored.add(name)
    return name


def save_brand(form, pk=None):
    name = form.cleaned_data["name"]
    key = brand_key(fold_text(name))
    upload = form.cleaned_data["logo"]
    stored = set()
    with TemporaryDirectory() as directory:
        if upload:
            logo = Path(directory) / "logo.webp"
            preview = Path(directory) / "logo-preview.webp"
            try:
                width, preview_width = prepare_photo(upload, logo, preview)
            except ValidationError as error:
                form.add_error("logo", error)
                return None

        try:
            with transaction.atomic():
                brand = get_object_or_404(Brand, pk=pk) if pk is not None else Brand()
                duplicate = Brand.objects.filter(key=key).exclude(pk=brand.pk).first()
                if duplicate:
                    form.add_error("name", f'“{duplicate.name}” já está cadastrada.')
                    return None

                brand.name = name
                brand.key = key
                if upload:
                    replaced = brand.logo_assets
                    brand.logo_file = store_asset(logo, stored)
                    brand.logo_preview = store_asset(preview, stored) if preview_width else ""
                    brand.logo_width = width
                    brand.logo_preview_width = preview_width
                    transaction.on_commit(lambda: delete_assets(replaced))
                brand.save()
        except Exception:
            delete_assets(stored)
            raise
    return brand


def save_watch(form):
    cleaned = form.cleaned_data
    with TemporaryDirectory() as directory:
        workdir = Path(directory)
        photos = []
        for index, upload in enumerate(cleaned["photo"]):
            photo = workdir / f"photo-{index}.webp"
            preview = workdir / f"photo-{index}-preview.webp"
            try:
                width, preview_width = prepare_photo(upload, photo, preview)
            except ValidationError as error:
                form.add_error("photo", f"“{upload.name}” — {error.messages[0]}")
            else:
                photos.append((photo, preview, width, preview_width))
        videos = []
        for index, upload in enumerate(cleaned["video"]):
            video_dir = workdir / f"video-{index}"
            video_dir.mkdir()
            try:
                videos.append(prepare_video(upload, video_dir))
            except ValidationError as error:
                form.add_error("video", f"“{upload.name}” — {error.messages[0]}")
        if form.errors:
            return None

        stored = set()
        try:
            with transaction.atomic():
                watch = get_object_or_404(Watch, pk=form.watch.pk) if form.watch else Watch()
                if form.watch and cleaned["revision"] != watch.revision:
                    raise StaleWatchError
                if not Brand.objects.filter(pk=cleaned["brand"].pk).exists():
                    form.add_error("brand", "A marca selecionada foi excluída. Selecione outra marca.")
                    return None
                existing = list(watch.media.all()) if form.watch else []
                watch.name = cleaned["name"]
                watch.brand = cleaned["brand"]
                watch.line = cleaned["line"]
                watch.model = cleaned["model"]
                watch.details = cleaned["details"]
                watch.gender = cleaned["gender"]
                watch.published = cleaned["published"]
                watch.revision += 1
                watch.save()

                additions = [
                    WatchMedia(
                        watch=watch, kind=WatchMedia.Kind.PHOTO, file=store_asset(photo, stored),
                        preview=store_asset(preview, stored) if preview_width else "",
                        width=width, preview_width=preview_width,
                    )
                    for photo, preview, width, preview_width in photos
                ]
                additions.extend(
                    WatchMedia(
                        watch=watch, kind=WatchMedia.Kind.VIDEO,
                        file=store_asset(video, stored), poster=store_asset(poster, stored),
                    )
                    for video, poster in videos
                )

                removed_ids = set(cleaned["remove_photo"] + cleaned["remove_video"])
                removed = [item for item in existing if str(item.pk) in removed_ids]
                watch.media.filter(pk__in=[item.pk for item in removed]).delete()
                WatchMedia.objects.bulk_create(additions)
                replaced = {name for item in removed for name in item.stored_assets}
                transaction.on_commit(lambda: delete_assets(replaced))
        except Exception:
            delete_assets(stored)
            raise
    return watch


def remove_watch(watch_id, revision):
    with transaction.atomic():
        watch = get_object_or_404(Watch, pk=watch_id)
        if watch.revision != revision:
            raise StaleWatchError
        assets = {name for item in watch.media.all() for name in item.stored_assets}
        watch.delete()
        transaction.on_commit(lambda: delete_assets(assets))
