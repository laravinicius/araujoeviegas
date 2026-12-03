from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm

from .brands import brand_key, fold_text
from .models import Brand, Watch

PHOTO_LIMIT = 15_000_000
PHOTO_ACCEPT = "image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
PHOTO_BATCH_LIMIT = 8
VIDEO_LIMIT = 100_000_000
TOTAL_UPLOAD_LIMIT = 125_000_000


class StaffLoginForm(AuthenticationForm):
    username = forms.CharField(label="Usuário", max_length=150, widget=forms.TextInput(
        attrs={"autocomplete": "username", "autocapitalize": "none", "autofocus": True},
    ))

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise self.get_invalid_login_error()


class BrandForm(forms.Form):
    name = forms.CharField(label="Nome da marca", max_length=120)
    logo = forms.FileField(
        label="Logotipo", required=False, widget=forms.FileInput(attrs={"accept": PHOTO_ACCEPT}),
        help_text=f"JPG, PNG ou WebP de até {PHOTO_LIMIT // 1_000_000} MB. O logotipo aparece na vitrine.",
    )

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if not brand_key(fold_text(name)):
            raise forms.ValidationError("Informe um nome com pelo menos uma letra ou um número.")
        return name

    def clean_logo(self):
        upload = self.cleaned_data["logo"]
        if upload and upload.size > PHOTO_LIMIT:
            raise forms.ValidationError(f"O logotipo pode ter até {PHOTO_LIMIT // 1_000_000} MB.")
        return upload


class MediaFileInput(forms.FileInput):
    allow_multiple_selected = True


class MediaFilesField(forms.FileField):
    def __init__(self, *, max_files, max_size, accept, help_id, **kwargs):
        self.max_files = max_files
        self.max_size = max_size
        super().__init__(widget=MediaFileInput(attrs={
            "accept": accept,
            "aria-describedby": help_id,
            "data-limit": max_files,
            "data-max-size": max_size,
        }), **kwargs)

    def clean(self, value, initial=None):
        uploads = value or []
        if len(uploads) > self.max_files:
            raise forms.ValidationError(f"Selecione até {self.max_files} arquivos neste campo por envio.")
        files = []
        for upload in uploads:
            file = super().clean(upload, initial)
            if file.size > self.max_size:
                limit = self.max_size // 1_000_000
                raise forms.ValidationError(f"“{file.name}” excede o limite de {limit} MB por arquivo.")
            files.append(file)
        return files


class WatchForm(forms.Form):
    max_upload_files = settings.DATA_UPLOAD_MAX_NUMBER_FILES
    max_upload_bytes = TOTAL_UPLOAD_LIMIT

    name = forms.CharField(label="Nome de exibição", max_length=120)
    brand = forms.ModelChoiceField(
        label="Marca", queryset=Brand.objects.all(), empty_label="Selecione uma marca",
        error_messages={
            "required": "Selecione uma marca.",
            "invalid_choice": "Selecione uma das marcas cadastradas.",
        },
    )
    line = forms.ChoiceField(
        label="Linha", choices=[("", "Selecione uma linha"), *Watch.Line.choices],
        error_messages={
            "required": "Selecione uma linha.",
            "invalid_choice": "Selecione Premium ou Linha C.",
        },
    )
    model = forms.CharField(label="Modelo", max_length=120, required=False)
    gender = forms.ChoiceField(
        label="Gênero", required=False, widget=forms.RadioSelect,
        choices=[("", "Sem informar"), *Watch.Gender.choices], initial="",
    )
    details = forms.CharField(
        label="Detalhes", max_length=2000, required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
    )
    photo = MediaFilesField(
        label="Enviar fotos", required=False, max_files=PHOTO_BATCH_LIMIT, max_size=PHOTO_LIMIT,
        accept=PHOTO_ACCEPT, help_id="photo-help",
    )
    video = MediaFilesField(
        label="Enviar vídeos", required=False, max_files=max_upload_files, max_size=VIDEO_LIMIT,
        accept="video/mp4,.mp4", help_id="video-help",
    )
    remove_photo = forms.MultipleChoiceField(required=False)
    remove_video = forms.MultipleChoiceField(required=False)
    published = forms.BooleanField(label="Exibir na coleção pública", required=False)
    revision = forms.IntegerField(required=False, min_value=0, widget=forms.HiddenInput)

    def __init__(self, *args, watch=None, **kwargs):
        self.watch = watch
        if watch:
            kwargs["initial"] = {
                "name": watch.name,
                "brand": watch.brand_id,
                "line": watch.line,
                "model": watch.model,
                "details": watch.details,
                "gender": watch.gender,
                "published": watch.published,
                "revision": watch.revision,
            }
        super().__init__(*args, **kwargs)
        if watch:
            self.fields["remove_photo"].choices = [(photo.pk, photo.pk) for photo in watch.photos]
            self.fields["remove_video"].choices = [(video.pk, video.pk) for video in watch.videos]

    def clean(self):
        cleaned = super().clean()
        if any(self.data.get(self.add_prefix(field)) for field in ("photo_url", "video_url", "photo", "video")):
            self.add_error(None, "Envie arquivos de foto ou vídeo do seu dispositivo.")
        if self.errors:
            return cleaned

        uploads = cleaned["photo"] + cleaned["video"]
        if len(uploads) > self.max_upload_files:
            raise forms.ValidationError(f"Envie até {self.max_upload_files} arquivos no total por envio.")
        if sum(file.size for file in uploads) > self.max_upload_bytes:
            raise forms.ValidationError("O total dos arquivos pode ter até 125 MB por envio.")

        removed_ids = set(cleaned["remove_photo"] + cleaned["remove_video"])
        existing_media = self.watch and any(
            (item.file or item.url) and str(item.pk) not in removed_ids for item in self.watch.media.all()
        )
        if not uploads and not existing_media:
            raise forms.ValidationError("Adicione uma foto ou um vídeo.")
        if self.watch and cleaned.get("revision") is None:
            self.add_error("revision", "Reabra o cadastro para editar a versão atual.")
        return cleaned


class DeleteWatchForm(forms.Form):
    revision = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
