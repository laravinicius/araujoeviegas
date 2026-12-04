from io import BytesIO
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from urllib.parse import quote

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.templatetags.static import static
from django.test import TestCase
from django.urls import reverse
from django.utils.datastructures import MultiValueDict
from PIL import Image

from .forms import WatchForm
from .media import save_watch
from .models import Brand, Watch, WatchMedia


class CatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.brand = Brand.objects.get(name="Seiko")

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.media = Path(temporary.name)
        configuration = self.settings(MEDIA_ROOT=self.media)
        configuration.enable()
        self.addCleanup(configuration.disable)
        self.staff = User.objects.create_user("revisor", password="teste-6379-conta", is_staff=True)

    def photo(self, color="white"):
        buffer = BytesIO()
        Image.new("RGB", (60, 60), color).save(buffer, "JPEG")
        return SimpleUploadedFile("relogio.jpg", buffer.getvalue(), content_type="image/jpeg")

    def media_status(self, filename):
        return self.client.get(reverse("authorize_media"), headers={
            "X-Forwarded-Uri": "/media/" + filename,
            "X-Forwarded-Method": "GET",
        }).status_code

    def test_shared_watch_page_uses_first_photo_and_requires_publication(self):
        watch = Watch.objects.create(name="Clássico", brand=self.brand, published=True)
        page = reverse("watch_detail", args=[watch.pk])
        cover = reverse("watch_cover", args=[watch.pk])
        origin = "https://catalogo.example"
        for color, file_id in (("red", "a"), ("blue", "b")):
            filename = f"{file_id * 32}.webp"
            Image.new("RGB", (800, 400), color).save(self.media / filename, "WEBP")
            WatchMedia.objects.create(watch=watch, kind=WatchMedia.Kind.PHOTO, file=filename)

        with self.settings(APP_ORIGIN=origin):
            response = self.client.get(page)
        self.assertContains(response, f'property="og:url" content="{origin}{page}"')
        self.assertContains(response, f'property="og:image" content="{origin}{cover}?v=0"')
        response = self.client.get(cover)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "image/jpeg")
        with Image.open(BytesIO(response.content)) as preview:
            self.assertEqual(preview.size, (640, 320))
            red, green, blue = preview.getpixel((0, 0))
            self.assertGreater(red, max(green, blue))

        watch.published = False
        watch.save(update_fields=["published"])
        self.assertEqual(self.client.get(page).status_code, 404)
        self.assertEqual(self.client.get(cover).status_code, 404)

    def test_auth_and_photo_lifecycle(self):
        admin_url = reverse("admin_index")
        home = self.client.get(reverse("catalog"))
        self.assertContains(home, "Nenhum relógio cadastrado.")
        self.assertContains(home, f'<a class="public-admin-link" href="{admin_url}" aria-label="Acesso administrativo">')
        self.assertContains(home, f'href="{admin_url}"', count=1)
        self.assertRedirects(self.client.get(admin_url), "/admin/entrar/?next=/admin/")
        self.assertRedirects(self.client.post(reverse("admin_login"), {
            "username": "revisor", "password": "teste-6379-conta",
        }), reverse("admin_index"))

        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(reverse("admin_add"), {
                "name": "Primeiro relógio", "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "photo": self.photo(),
            }), reverse("admin_index"))
        watch = Watch.objects.get()
        old_photo = watch.photos[0].file
        self.assertTrue((self.media / old_photo).is_file())
        self.assertEqual(self.media_status(old_photo), 204)
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("catalog")), watch.name)
        self.assertEqual(self.media_status(old_photo), 404)

        self.client.force_login(self.staff)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(reverse("admin_edit", args=[watch.pk]), {
                "name": "Peça publicada", "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "published": "on", "revision": watch.revision,
                "photo": self.photo("gray"), "remove_photo": [watch.photos[0].pk],
            }), reverse("admin_index"))
        watch = Watch.objects.get(pk=watch.pk)
        new_photo = watch.photos[0].file
        self.assertFalse((self.media / old_photo).exists())
        self.client.logout()
        self.assertContains(self.client.get(reverse("catalog")), watch.name)
        self.assertEqual(self.media_status(new_photo), 204)

        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("admin_delete", args=[watch.pk])).status_code, 200)
        self.assertTrue(Watch.objects.exists())
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(reverse("admin_delete", args=[watch.pk]), {
                "revision": watch.revision,
            }), reverse("admin_index"))
        self.assertFalse(Watch.objects.exists())
        self.assertFalse((self.media / new_photo).exists())

    def test_invalid_upload_and_stale_edit_leave_existing_data_intact(self):
        self.client.force_login(self.staff)
        response = self.client.post(reverse("admin_add"), {
            "name": "Falso", "brand": self.brand.pk, "line": Watch.Line.PREMIUM,
            "photo": SimpleUploadedFile("enganoso.jpg", b"<html>teste</html>", content_type="image/jpeg"),
        })
        self.assertContains(response, "Envie uma imagem JPG, PNG ou WebP válida.")
        self.assertFalse(Watch.objects.exists())
        self.assertEqual(list(self.media.iterdir()), [])

        self.client.post(reverse("admin_add"), {"name": "Original", "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "photo": self.photo()})
        watch = Watch.objects.get()
        response = self.client.post(reverse("admin_edit", args=[watch.pk]), {
            "name": "Alteração desatualizada", "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "revision": 0, "photo": self.photo("blue"),
        })
        self.assertContains(response, "Este cadastro mudou em outra aba.", status_code=409)
        watch.refresh_from_db()
        self.assertEqual(watch.name, "Original")
        self.assertEqual(list(self.media.iterdir()), [self.media / watch.photos[0].file])

    def test_staff_can_change_password_from_management_tab(self):
        password_url = reverse("admin_password")
        self.assertRedirects(self.client.get(password_url), f"/admin/entrar/?next={password_url}")
        self.client.force_login(self.staff)
        password_tab = f'<a href="{password_url}" aria-current="page">Alterar senha</a>'
        page = self.client.get(password_url)
        self.assertContains(page, password_tab, html=True)
        self.assertContains(page, f'href="{password_url}"', count=1)

        new_password = "Caixa-azul-9472-selo"
        form = {"new_password1": new_password, "new_password2": new_password}
        invalid = self.client.post(password_url, {**form, "old_password": "incorreta"})
        self.assertIn("old_password", invalid.context["form"].errors)
        self.assertContains(invalid, password_tab, html=True)

        saved = self.client.post(password_url, {**form, "old_password": "teste-6379-conta"}, follow=True)
        self.assertRedirects(saved, reverse("admin_index"))
        self.assertContains(saved, "Senha atualizada.")
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(new_password))

    def test_staff_can_register_brands_without_creating_duplicates(self):
        brand_url = reverse("admin_brands")
        add_brand_url = reverse("admin_add_brand")
        self.assertRedirects(self.client.get(brand_url), f"/admin/entrar/?next={brand_url}")
        self.assertRedirects(self.client.get(add_brand_url), f"/admin/entrar/?next={add_brand_url}")
        self.client.force_login(User.objects.create_user("visitante"))
        self.assertEqual(self.client.post(add_brand_url, {"name": "Outra marca"}).status_code, 403)
        for view in ("admin_edit_brand", "admin_delete_brand"):
            self.assertEqual(self.client.get(reverse(view, args=[self.brand.pk])).status_code, 403)
        self.assertFalse(Brand.objects.filter(name="Outra marca").exists())

        self.client.force_login(self.staff)
        watch_url = reverse("admin_index")
        password_url = reverse("admin_password")
        watches = self.client.get(watch_url)
        self.assertContains(watches, f"""
            <nav class="admin-tabs" aria-label="Gerenciamento">
                <a href="{watch_url}" aria-current="page">Relógios</a>
                <a href="{brand_url}">Marcas</a>
                <a href="{password_url}">Alterar senha</a>
            </nav>
        """, html=True)
        self.assertContains(watches, f'href="{brand_url}"', count=1)
        brands = self.client.get(brand_url)
        self.assertContains(brands, f'<a class="button primary" href="{add_brand_url}">Nova marca</a>', html=True)
        seiko_logo = static("catalogo/marcas/seiko.webp")
        self.assertContains(brands, f"""
            <img class="admin-brand-logo admin-brand-logo-on-dark" src="{seiko_logo}"
                 alt="" width="88" height="56" loading="lazy" decoding="async">
        """, html=True)
        self.assertNotContains(brands, 'enctype="multipart/form-data"')
        self.assertContains(self.client.get(add_brand_url), '<h1>Nova marca</h1>', html=True)
        registered = self.client.post(add_brand_url, {"name": "  Fabricante   Época  "}, follow=True)
        self.assertRedirects(registered, brand_url)
        self.assertContains(registered, f'<a href="{brand_url}" aria-current="page">Marcas</a>', html=True)
        self.assertContains(registered, "“Fabricante Época” foi cadastrada.")
        self.assertContains(registered, """
            <div class="admin-brand-identity">
                <strong class="brand-directory-name">Fabricante Época</strong>
            </div>
        """, html=True)
        duplicate = self.client.post(add_brand_url, {"name": "fabricante-epoca"})
        self.assertContains(duplicate, '<h1>Nova marca</h1>', html=True)
        self.assertContains(duplicate, "“Fabricante Época” já está cadastrada.")
        self.assertEqual(Brand.objects.filter(key="fabricanteepoca").count(), 1)

    def test_uploaded_logo_is_optimized_published_replaced_and_deleted(self):
        self.client.force_login(self.staff)
        brand_url = reverse("admin_brands")
        add_brand_url = reverse("admin_add_brand")
        self.assertContains(self.client.get(add_brand_url), 'enctype="multipart/form-data"')
        png = BytesIO()
        Image.new("RGBA", (1800, 900), (40, 50, 60, 96)).save(png, "PNG")
        self.assertRedirects(self.client.post(add_brand_url, {
            "name": "Marca Aurora", "logo": SimpleUploadedFile("marca.png", png.getvalue(), content_type="image/png"),
        }), brand_url)
        brand = Brand.objects.get(name="Marca Aurora")
        self.assertContains(self.client.get(brand_url), f'src="/media/{brand.logo_preview}"')
        originals = brand.logo_assets
        self.assertEqual(len(originals), 2)
        for filename, dimensions in ((brand.logo_file, (1440, 720)), (brand.logo_preview, (640, 320))):
            with Image.open(self.media / filename) as image:
                self.assertEqual((image.format, image.size, image.mode), ("WEBP", dimensions, "RGBA"))
                self.assertEqual(image.getpixel((0, 0))[3], 96)

        edit_url = reverse("admin_edit_brand", args=[brand.pk])
        self.assertContains(self.client.get(edit_url), 'alt="Logotipo atual de Marca Aurora"')
        self.assertRedirects(self.client.post(edit_url, {"name": brand.name}), brand_url)
        brand.refresh_from_db()
        self.assertEqual(brand.logo_assets, originals)
        self.client.logout()
        catalog_url = reverse("catalog")
        gallery = self.client.get(catalog_url, {"marca": "Marca Aurora"})
        self.assertContains(gallery, 'alt="Marca Aurora"', count=2)
        self.assertContains(gallery, f'srcset="/media/{brand.logo_preview} 640w, /media/{brand.logo_file} 1440w"')
        fragment = self.client.get(catalog_url, {"q": "Marca Aurora", "fragmento": 1})
        self.assertContains(fragment, f'src="/media/{brand.logo_file}"')
        for filename in originals:
            self.assertEqual(self.media_status(filename), 204)

        self.client.force_login(self.staff)
        jpeg = BytesIO()
        orientation = Image.Exif()
        orientation[274] = 6
        Image.new("RGB", (240, 160), "navy").save(jpeg, "JPEG", exif=orientation)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(edit_url, {
                "name": brand.name, "logo": SimpleUploadedFile("logo.jpg", jpeg.getvalue(), content_type="image/jpeg"),
            }), brand_url)
        brand.refresh_from_db()
        self.assertEqual(brand.logo_preview, "")
        with Image.open(self.media / brand.logo_file) as updated:
            self.assertEqual((updated.format, updated.size), ("WEBP", (160, 240)))
            self.assertNotIn(274, updated.getexif())
        self.assertFalse(any((self.media / name).exists() for name in originals))
        self.assertTrue(all(self.media_status(name) == 404 for name in originals))
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("admin_delete_brand", args=[brand.pk]), {"brand_name": brand.name})
            self.assertRedirects(response, brand_url)
        self.assertEqual(list(self.media.iterdir()), [])
        self.assertEqual(self.media_status(brand.logo_file), 404)
        self.assertNotIn("marca aurora", self.client.get(catalog_url, {"fragmento": "filtros"}).json()["counts"]["marca"])

    def test_invalid_logo_preserves_existing_brand_and_assets(self):
        self.client.force_login(self.staff)
        invalid = self.client.post(reverse("admin_add_brand"), {
            "name": "Outra marca", "logo": SimpleUploadedFile("imagem.png", b"nao e imagem", content_type="image/png"),
        })
        self.assertContains(invalid, "Envie uma imagem JPG, PNG ou WebP válida.")
        self.assertFalse(Brand.objects.filter(name="Outra marca").exists())

        edit_url = reverse("admin_edit_brand", args=[self.brand.pk])
        too_large = self.client.post(edit_url, {
            "name": "Outro nome", "logo": SimpleUploadedFile("logo.png", b"x" * 15_000_001, content_type="image/png"),
        })
        self.assertContains(too_large, "O logotipo pode ter até 15 MB.")
        self.assertContains(too_large, static("catalogo/marcas/seiko.webp"))
        self.brand.refresh_from_db()
        self.assertEqual(self.brand.name, "Seiko")
        self.assertEqual(self.brand.logo_assets, set())
        self.assertEqual(list(self.media.iterdir()), [])

    def test_renaming_brand_updates_public_catalog_and_preserves_watch_and_logo(self):
        watch = Watch.objects.create(name="Cronógrafo", brand=self.brand, published=True)
        self.client.force_login(self.staff)
        edit_url = reverse("admin_edit_brand", args=[self.brand.pk])
        self.assertContains(self.client.get(edit_url), 'value="Seiko"')
        duplicate = self.client.post(edit_url, {"name": "  CÁSIO  "})
        self.assertContains(duplicate, "“Casio” já está cadastrada.")
        self.brand.refresh_from_db()
        self.assertEqual(self.brand.name, "Seiko")

        self.assertRedirects(self.client.post(edit_url, {"name": "Estúdio Aurora"}), reverse("admin_brands"))
        self.brand.refresh_from_db()
        watch.refresh_from_db()
        self.assertEqual(watch.brand, self.brand)
        self.assertEqual(self.brand.key, "estudioaurora")
        self.assertEqual(self.brand.logo_slug, "seiko")
        add = self.client.get(reverse("admin_add"))
        self.assertContains(add, f'<option value="{self.brand.pk}">Estúdio Aurora</option>', html=True)

        catalog_url = reverse("catalog")
        renamed = self.client.get(catalog_url, {"marca": "Estúdio Aurora"})
        self.assertEqual(renamed.context["watches"], [watch])
        self.assertContains(renamed, 'data-brand-value="estudio aurora" data-brand-slug="seiko" data-selected')
        self.assertContains(renamed, 'alt="Estúdio Aurora"')
        old_filter = self.client.get(catalog_url, {"marca": "Seiko", "fragmento": "filtros"}).json()
        self.assertNotIn("seiko", old_filter["counts"]["marca"])

    def test_delete_unused_brand_removes_it_from_the_public_catalog(self):
        brand = Brand.objects.get(name="Edifice")
        url = reverse("admin_delete_brand", args=[brand.pk])
        self.client.force_login(self.staff)

        self.assertContains(self.client.get(url), "A exclusão é definitiva.")
        self.assertTrue(Brand.objects.filter(pk=brand.pk).exists())
        stale = self.client.post(url, {"brand_name": "Nome anterior"})
        self.assertContains(stale, "O nome da marca mudou.", status_code=409)
        self.assertTrue(Brand.objects.filter(pk=brand.pk).exists())

        self.assertRedirects(self.client.post(url, {"brand_name": brand.name}), reverse("admin_brands"))
        self.assertFalse(Brand.objects.filter(pk=brand.pk).exists())
        self.assertNotContains(self.client.get(reverse("admin_add")), "Edifice")
        catalog = self.client.get(reverse("catalog"), {"q": "Edifice", "marca": "Edifice"})
        self.assertNotIn("edifice", catalog.context["filters"].choices["marca"])
        self.assertNotContains(catalog, 'data-brand-slug="edifice"')
        self.assertNotContains(catalog, 'data-brand-logo="edifice"')

    def test_brand_with_linked_watch_cannot_be_deleted(self):
        watch = Watch.objects.create(name="Rascunho", brand=self.brand)
        url = reverse("admin_delete_brand", args=[self.brand.pk])
        self.client.force_login(self.staff)
        form = self.client.get(url)
        self.assertContains(form, "ainda está vinculada a relógios")
        self.assertNotContains(form, 'name="brand_name"')
        blocked = self.client.post(url, {"brand_name": self.brand.name})
        self.assertContains(blocked, "ainda está vinculada a relógios", status_code=409)
        watch.refresh_from_db()
        self.assertEqual(watch.brand, self.brand)

    def test_watch_save_handles_brand_deleted_after_validation(self):
        brand = Brand.objects.get(name="Edifice")
        form = WatchForm(
            {"name": "Cronógrafo", "brand": brand.pk, "line": Watch.Line.PREMIUM},
            MultiValueDict({"photo": [self.photo()]}),
        )
        self.assertTrue(form.is_valid(), form.errors)
        brand.delete()
        self.assertIsNone(save_watch(form))
        self.assertIn("brand", form.errors)
        self.assertFalse(Watch.objects.exists())
        self.assertEqual(list(self.media.iterdir()), [])

    def test_watch_metadata_is_saved_validated_and_editable(self):
        self.client.force_login(self.staff)
        add_brand_url = reverse("admin_add_brand")
        self.client.post(add_brand_url, {"name": "Fabricante Época"})
        brand = Brand.objects.get(name="Fabricante Época")
        add_url = reverse("admin_add")
        add_form = self.client.get(add_url)
        self.assertContains(add_form, f'<a class="brand-registration-link" href="{add_brand_url}">Cadastrar uma marca</a>', html=True)
        self.assertContains(add_form, '<select name="brand" required id="id_brand">')
        self.assertContains(add_form, '<select name="line" required id="id_line">')
        self.assertContains(add_form, f'<option value="{brand.pk}">{brand.name}</option>', html=True)
        self.assertContains(add_form, 'Jacob &amp; Co.')
        metadata = {
            "name": "Edição Índigo",
            "brand": brand.pk,
            "model": "Série 42",
            "details": "Aço escovado.\nMostrador <azul>.",
            "gender": "unisex",
            "published": "on",
        }
        for invalid_brand in ("", "Marca de texto livre", 999999):
            with self.subTest(brand=invalid_brand):
                invalid = self.client.post(add_url, {
                    **metadata, "brand": invalid_brand, "line": Watch.Line.PREMIUM, "photo": self.photo(),
                })
                self.assertIn("brand", invalid.context["form"].errors)
                self.assertFalse(Watch.objects.exists())
        for invalid_fields in ({}, {"line": "outra"}):
            with self.subTest(line=invalid_fields):
                invalid = self.client.post(add_url, {**metadata, **invalid_fields, "photo": self.photo()})
                self.assertIn("line", invalid.context["form"].errors)
                self.assertFalse(Watch.objects.exists())
        metadata["line"] = Watch.Line.PREMIUM
        self.assertRedirects(self.client.post(add_url, {
            **metadata, "photo": self.photo(),
        }), reverse("admin_index"))
        watch = Watch.objects.get()
        self.assertEqual((watch.name, watch.brand_id, watch.model, watch.details, watch.gender), (
            metadata["name"], metadata["brand"], metadata["model"], metadata["details"], metadata["gender"],
        ))
        self.assertEqual(watch.line, Watch.Line.PREMIUM)
        edit_url = reverse("admin_edit", args=[watch.pk])
        edit = self.client.get(edit_url)
        self.assertEqual(edit.context["form"].initial["details"], metadata["details"])
        self.assertContains(edit, f'<option value="{brand.pk}" selected>{brand.name}</option>', html=True)
        self.assertContains(edit, '<option value="premium" selected>Premium</option>', html=True)
        catalog = self.client.get(reverse("catalog"))
        self.assertContains(catalog, "Fabricante Época")
        self.assertContains(catalog, "Série 42")
        self.assertContains(catalog, "Unissex")
        self.assertContains(catalog, "Mostrador &lt;azul&gt;.")
        self.assertContains(catalog, """
            <dl class="watch-specs">
              <div><dt>Marca</dt><dd>Fabricante Época</dd></div>
              <div><dt>Linha</dt><dd>Premium</dd></div>
              <div><dt>Modelo</dt><dd>Série 42</dd></div>
              <div><dt>Gênero</dt><dd>Unissex</dd></div>
            </dl>
        """, html=True)

        invalid = self.client.post(edit_url, {**metadata, "gender": "outro", "revision": watch.revision})
        self.assertIn("gender", invalid.context["form"].errors)
        watch.refresh_from_db()
        self.assertEqual(watch.gender, "unisex")
        self.assertRedirects(self.client.post(edit_url, {
            "name": watch.name, "brand": self.brand.pk, "line": Watch.Line.C,
            "revision": watch.revision, "gender": "", "published": "on",
        }), reverse("admin_index"))
        watch.refresh_from_db()
        self.assertEqual(watch.line, Watch.Line.C)
        self.assertEqual((watch.brand, watch.model, watch.details, watch.gender), (self.brand, "", "", ""))
        self.assertEqual(len(watch.photos), 1)

    def test_legacy_linked_media_can_be_kept_or_removed(self):
        photos = ["https://media.example.com/preview?file=relogio&size=720", "https://media.example.com/lado.webp"]
        videos = ["https://media.example.com/relogio.mp4", "https://media.example.com/relogio-2.mp4"]
        watch = Watch.objects.create(name="Relógio com mídias antigas")
        for url in photos:
            watch.media.create(kind=WatchMedia.Kind.PHOTO, url=url)
        old_video, _ = [watch.media.create(kind=WatchMedia.Kind.VIDEO, url=url) for url in videos]
        edit_url = reverse("admin_edit", args=[watch.pk])

        self.client.force_login(self.staff)
        edit = self.client.get(edit_url)
        self.assertContains(edit, 'src="https://media.example.com/preview?file=relogio&amp;size=720"')
        self.assertContains(edit, f'src="{videos[1]}"')
        self.assertNotContains(edit, 'name="photo_url"')
        self.assertNotContains(edit, 'name="video_url"')
        self.assertNotContains(self.client.get(reverse("catalog")), watch.name)

        missing_brand = self.client.post(edit_url, {"name": watch.name, "revision": watch.revision})
        self.assertContains(missing_brand, "Selecione uma marca.")
        watch.refresh_from_db()
        self.assertIsNone(watch.brand)
        self.assertRedirects(self.client.post(edit_url, {
            "name": watch.name, "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "published": "on", "revision": watch.revision,
            "remove_video": [old_video.pk],
        }), reverse("admin_index"))
        self.client.logout()
        catalog = self.client.get(reverse("catalog"))
        self.assertContains(catalog, 'src="https://media.example.com/preview?file=relogio&amp;size=720"')
        self.assertContains(catalog, photos[1])
        self.assertContains(catalog, videos[1])
        self.assertNotContains(catalog, videos[0])
        self.assertContains(catalog, f'aria-controls="watch-gallery-{watch.pk}"', count=2)
        self.assertContains(catalog, f'aria-controls="watch-gallery-{watch.pk}-dialog"', count=2)

    def test_multiple_uploaded_photos_can_be_removed_individually(self):
        self.client.force_login(self.staff)
        self.assertRedirects(self.client.post(reverse("admin_add"), {
            "name": "Relógio", "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "photo": [self.photo(), self.photo("gray")],
        }), reverse("admin_index"))
        watch = Watch.objects.get()
        edit_url = reverse("admin_edit", args=[watch.pk])
        first, second = watch.photos
        self.assertTrue((self.media / first.file).is_file())
        self.assertTrue((self.media / second.file).is_file())

        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(edit_url, {
                "name": watch.name, "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "revision": watch.revision, "remove_photo": [first.pk],
            }), reverse("admin_index"))
        self.assertEqual(list(watch.media.all()), [second])
        self.assertFalse((self.media / first.file).exists())
        self.assertTrue((self.media / second.file).is_file())

    def test_upload_prepares_responsive_webp_photos(self):
        jpeg = BytesIO()
        orientation = Image.Exif()
        orientation[274] = 6
        Image.new("RGB", (2400, 1600), "navy").save(jpeg, "JPEG", exif=orientation)
        png = BytesIO()
        Image.new("RGBA", (300, 200), (26, 48, 70, 96)).save(png, "PNG")

        self.client.force_login(self.staff)
        self.assertRedirects(self.client.post(reverse("admin_add"), {
            "name": "Fotos otimizadas", "brand": self.brand.pk, "line": Watch.Line.PREMIUM,
            "photo": [
                SimpleUploadedFile("vertical.jpg", jpeg.getvalue(), content_type="image/jpeg"),
                SimpleUploadedFile("transparente.png", png.getvalue(), content_type="image/png"),
            ],
        }), reverse("admin_index"))

        watch = Watch.objects.get()
        large, small = watch.photos
        self.assertEqual(watch.cover_src, large.preview_src)
        with Image.open(self.media / large.file) as image:
            self.assertEqual((image.format, image.size), ("WEBP", (960, 1440)))
            self.assertNotIn(274, image.getexif())
        with Image.open(self.media / large.preview) as image:
            self.assertEqual((image.format, image.size), ("WEBP", (large.preview_width, 640)))
        with Image.open(self.media / small.file) as image:
            self.assertEqual(image.size, (300, 200))
            self.assertEqual(image.getpixel((0, 0))[3], 96)
        self.assertEqual(small.preview, "")
        self.assertEqual(small.preview_src, small.src)

        for asset in large.stored_assets:
            self.assertEqual(self.media_status(asset), 204)
        self.client.logout()
        for asset in large.stored_assets:
            self.assertEqual(self.media_status(asset), 404)

        self.client.force_login(self.staff)
        edit_url = reverse("admin_edit", args=[watch.pk])
        self.assertRedirects(self.client.post(edit_url, {
            "name": watch.name, "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "revision": watch.revision, "published": "on",
        }), reverse("admin_index"))
        self.client.logout()
        self.assertEqual(self.media_status(large.preview), 204)
        self.assertContains(
            self.client.get(reverse("catalog")),
            f'srcset="{large.preview_src} {large.preview_width}w, {large.src} 960w"',
        )

        self.client.force_login(self.staff)
        watch.refresh_from_db()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(edit_url, {
                "name": watch.name, "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "revision": watch.revision, "remove_photo": [large.pk],
            }), reverse("admin_index"))
        self.assertFalse(any((self.media / asset).exists() for asset in large.stored_assets))
        self.assertTrue((self.media / small.file).exists())

    def test_rejects_link_submissions_and_removing_the_last_media(self):
        self.client.force_login(self.staff)
        for field in ("photo_url", "video_url", "photo", "video"):
            with self.subTest(field=field):
                uploads = {"photo": self.photo()} if field != "photo" else {}
                response = self.client.post(reverse("admin_add"), {
                    "name": "Relógio", "brand": self.brand.pk, "line": Watch.Line.PREMIUM, **uploads, field: "https://media.example.com/relogio.webp",
                })
                self.assertContains(response, "Envie arquivos de foto ou vídeo do seu dispositivo.")
                self.assertFalse(Watch.objects.exists())
                self.assertEqual(list(self.media.iterdir()), [])

        watch = Watch.objects.create(name="Relógio")
        item = watch.media.create(kind=WatchMedia.Kind.PHOTO, url="https://media.example.com/photo.png")
        response = self.client.post(reverse("admin_edit", args=[watch.pk]), {
            "name": watch.name, "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "revision": watch.revision, "remove_photo": [item.pk],
        })
        self.assertContains(response, "Adicione uma foto ou um vídeo.")
        self.assertEqual(list(watch.media.all()), [item])

    def test_multiple_uploaded_videos_have_posters_and_can_be_removed_individually(self):
        with TemporaryDirectory() as directory:
            video = Path(directory) / "sample.mp4"
            run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=gold:s=160x120:d=1",
                "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p", str(video),
            ], check=True)
            video_data = video.read_bytes()

        def upload(name):
            return SimpleUploadedFile(name, video_data, content_type="video/mp4")

        self.client.force_login(self.staff)
        invalid = SimpleUploadedFile("invalido.mp4", b"conteudo invalido", content_type="video/mp4")
        response = self.client.post(reverse("admin_add"), {
            "name": "Lote inválido", "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "video": [upload("valido.mp4"), invalid],
        })
        self.assertContains(response, "invalido.mp4")
        self.assertFalse(Watch.objects.exists())
        self.assertEqual(list(self.media.iterdir()), [])

        response = self.client.post(reverse("admin_add"), {
            "name": "Relógio em vídeo", "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "published": "on",
            "video": [upload("frente.mp4"), upload("lado.mp4")],
        })
        self.assertRedirects(response, reverse("admin_index"))
        watch = Watch.objects.get()
        first, second = watch.videos
        self.assertEqual(watch.cover_src, first.poster_src)
        self.assertNotEqual(first.file, second.file)
        for item in (first, second):
            self.assertTrue((self.media / item.file).is_file())
            with Image.open(self.media / item.poster) as poster:
                self.assertEqual(poster.format, "WEBP")

        self.client.logout()
        self.assertContains(self.client.get(reverse("catalog")), watch.name)
        self.assertEqual(self.media_status(first.file), 204)

        self.client.force_login(self.staff)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(reverse("admin_edit", args=[watch.pk]), {
                "name": watch.name, "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "published": "on", "revision": watch.revision,
                "remove_video": [first.pk],
            }), reverse("admin_index"))
        self.assertEqual(watch.media.get(), second)
        self.assertFalse((self.media / first.file).exists())
        self.assertFalse((self.media / first.poster).exists())

        self.client.logout()
        catalog = self.client.get(reverse("catalog"))
        self.assertContains(catalog, f'<video src="{second.src}" poster="{second.poster_src}" muted playsinline preload="none" aria-label="{watch.name} — vídeo 1"></video>', html=True)
        self.assertContains(catalog, 'class="watch-player-button"', count=2)
        self.assertNotContains(catalog, 'class="watch-arrow"')

        self.client.force_login(self.staff)
        watch.refresh_from_db()
        self.assertRedirects(self.client.post(reverse("admin_edit", args=[watch.pk]), {
            "name": watch.name, "brand": self.brand.pk, "line": Watch.Line.PREMIUM, "published": "on", "revision": watch.revision, "video": upload("detalhe.mp4"),
        }), reverse("admin_index"))
        self.assertEqual(watch.media.count(), 2)
        self.assertTrue(watch.media.filter(pk=second.pk).exists())


class CatalogFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.orbita = Brand.objects.create(name="Órbita", key="orbita")
        cls.seiko = Brand.objects.get(name="Seiko")
        cls.casio = Brand.objects.get(name="Casio")
        private_brand = Brand.objects.create(name="Confidencial", key="confidencial")
        cls.sport = Watch.objects.create(
            name="Edição Atlântico", brand=cls.orbita, line=Watch.Line.PREMIUM, model="Série 42",
            details="Caixa de aço escovado.", gender=Watch.Gender.UNISEX, published=True,
        )
        cls.classic = Watch.objects.create(
            name="Clássico", brand=cls.orbita, line=Watch.Line.C, model="Série 40",
            details="Pulseira em couro.", gender=Watch.Gender.FEMININE, published=True,
        )
        cls.legacy = Watch.objects.create(name="Relógio antigo", published=True)
        cls.private = Watch.objects.create(name="Rascunho", brand=private_brand, model="Protótipo")

    def test_brands_page_highlights_public_brands_and_links_to_the_full_catalog(self):
        brands = self.client.get(reverse("catalog_brands"))
        self.assertContains(brands, 'class="brand-grid"')
        self.assertContains(brands, 'data-brand-line=', count=25)
        self.assertContains(brands, f'href="{reverse("catalog_brand", args=[self.orbita.key])}"')
        self.assertContains(brands, 'data-brand-line="Órbita"')
        self.assertContains(brands, 'data-brand-line="Seiko"')
        self.assertNotContains(brands, self.private.brand.name)
        self.assertNotContains(brands, self.sport.name)
        self.assertNotContains(brands, "data-catalog-filters")
        self.assertContains(brands, f'href="{reverse("catalog")}">Ver catálogo completo')
        self.assertContains(brands, 'data-brand-line-value="premium"')
        self.assertContains(brands, 'data-brand-line-value="linha-c"')

    def test_previously_shared_catalog_urls_preserve_filters_and_fragments(self):
        legacy_url = reverse("catalog_legacy")
        response = self.client.get(legacy_url, {"marca": ["orbita", "casio"], "linha": "premium"}, follow=True)
        self.assertEqual(response.redirect_chain, [(f'{reverse("catalog")}?marca=orbita&marca=casio&linha=premium', 302)])
        self.assertEqual(response.context["watches"], [self.sport])

        legacy_fragment = self.client.get(legacy_url, {"linha": "premium", "fragmento": "1"}, follow=True)
        self.assertEqual(legacy_fragment.context["watches"], [self.sport])

    def test_search_and_each_filter(self):
        for query in (
            {"q": "  EDICAO   SERIE ACO unisex "},
            {"q": "atlântico ÓRBITA UNISSEX"},
            {"q": "aço escovado"},
            {"nome": "ATLAN"},
            {"detalhes": "aço escovado"},
            {"modelo": "SÉRIE 42"},
            {"genero": "unisex"},
            {"linha": " PREMIUM "},
        ):
            with self.subTest(query=query):
                response = self.client.get(reverse("catalog"), query)
                self.assertEqual(response.context["watches"], [self.sport])

        response = self.client.get(reverse("catalog"), {"marca": "ÓRBITA"})
        self.assertEqual(response.context["watches"], [self.classic, self.sport])
        self.assertEqual(sum(value == "orbita" for value, _ in response.context["filters"].fields["marca"].choices), 1)
        self.assertContains(response, '<input type="checkbox" name="marca" value="orbita" checked>', html=True)
        self.assertContains(response, '<input type="checkbox" name="modelo" value="serie 42">', html=True)
        self.assertNotContains(response, 'name="nome"')
        self.assertNotContains(response, 'name="detalhes"')

    def test_catalog_line_choices_appear_with_a_brand_filter_and_combine_with_other_filters(self):
        url = reverse("catalog")
        home = self.client.get(url)
        self.assertEqual(home.context["watches"], [self.legacy, self.classic, self.sport])
        self.assertContains(home, 'href="#colecao">Ver coleção completa')
        self.assertContains(home, f'href="{reverse("catalog_brands")}">Ver marcas')
        self.assertContains(home, '<h2 id="collection-title">Coleção completa</h2>', html=True)
        self.assertFalse(home.context["line_links"])
        self.assertContains(home, '<input type="checkbox" name="linha" value="premium">', html=True)

        for fragment in ({}, {"fragmento": "1"}):
            filtered = self.client.get(url, {"marca": "orbita", "linha": "linha-c", **fragment})
            self.assertEqual(filtered.context["watches"], [self.classic])
            self.assertContains(filtered, 'href="/?marca=orbita&amp;linha=premium#linhas-colecao"')
            self.assertContains(filtered, 'data-line-value="linha-c" aria-current="true"')

        preview = self.client.get(url, {
            "marca": "orbita", "linha": "linha-c", "genero": "unisex", "fragmento": "filtros",
        }).json()
        self.assertEqual(preview["total"], 0)
        self.assertEqual(preview["counts"]["linha"], {"premium": 1, "linha-c": 0})

    def test_brand_page_requires_a_line_and_stays_scoped_when_switching_lines(self):
        Watch.objects.create(name="Outro Premium", brand=self.seiko, line=Watch.Line.PREMIUM, published=True)
        url = reverse("catalog_brand", args=[self.orbita.key])
        landing = self.client.get(url)
        self.assertContains(landing, "Escolha uma linha")
        self.assertContains(landing, "Linha Premium")
        self.assertContains(landing, "Linha C")
        self.assertNotContains(landing, 'name="marca"')
        self.assertEqual(landing.context["watches"], [])
        self.assertContains(landing, "Trocar marca")
        self.assertContains(landing, 'data-brand-line="Seiko"')
        self.assertNotContains(landing, 'data-brand-line="Órbita"')

        premium = self.client.get(url, {"linha": "premium", "marca": "seiko", "fragmento": "1"})
        self.assertEqual(premium.context["watches"], [self.sport])
        self.assertEqual(premium.context["filter_state"]["query"], "linha=premium")
        self.assertNotContains(premium, "Escolha uma linha")
        self.assertContains(premium, f'href="{url}?linha=linha-c#linhas-colecao"')
        line_c = self.client.get(url, {"linha": "linha-c"})
        self.assertEqual(line_c.context["watches"], [self.classic])
        self.assertFalse(line_c.context["awaiting_line"])
        self.assertEqual(self.client.get(reverse("catalog_brand", args=[self.private.brand.key])).status_code, 404)

    def test_pre_registered_brands_are_selectable_and_merge_with_published_brands(self):
        url = reverse("catalog")
        seiko = Watch.objects.create(name="Cronógrafo", brand=self.seiko, published=True)
        response = self.client.get(url, {"marca": " SEIKO "})
        self.assertEqual(response.context["watches"], [seiko])
        choices = dict(response.context["filters"].fields["marca"].choices)
        self.assertEqual(choices["seiko"], "Seiko")
        self.assertEqual(choices["orbita"], "Órbita")
        self.assertNotIn("confidencial", choices)

        response = self.client.get(url, {"marca": "G-SHOCK", "modelo": "serie 42", "fragmento": "1"})
        self.assertEqual(response.context["watches"], [])
        self.assertContains(response, "Nenhum relógio corresponde à busca.")

        Watch.objects.update(published=False)
        response = self.client.get(url, {"marca": "edifice"})
        form = response.context["filters"]
        choices = dict(form.fields["marca"].choices)
        self.assertEqual(len(choices), 24)
        self.assertEqual(list(choices), sorted(choices))
        self.assertEqual(choices["casio"], "Casio")
        self.assertEqual(choices["edifice"], "Edifice")
        self.assertEqual(choices["g-shock"], "G-SHOCK")
        self.assertEqual(choices["iwc schaffhausen"], "IWC Schaffhausen")
        self.assertEqual(form.cleaned_data["marca"], ["edifice"])
        self.assertEqual(response.context["watches"], [])
        self.assertContains(response, "Nenhum relógio cadastrado.")
        self.assertContains(response, static("catalogo/marcas/edifice.webp"))

    def test_selected_brand_logo_appears_in_page_and_fragment_even_without_matches(self):
        url = reverse("catalog")
        for params in ({}, {"fragmento": "1"}):
            response = self.client.get(url, {"marca": " CASIO ", **params})
            self.assertEqual(response.context["watches"], [])
            self.assertContains(response, 'data-brand-logo="casio"')
            self.assertContains(response, static("catalogo/marcas/casio.webp"))
            self.assertContains(response, 'alt="Casio"')

        seiko = self.client.get(url, {"marca": "Seiko", "fragmento": "1"})
        self.assertContains(seiko, 'class="collection-brand-logo collection-brand-logo-on-dark"')
        self.assertContains(seiko, static("catalogo/marcas/seiko.webp"))
        for params in ({}, {"marca": "Órbita"}, {"marca": "marca inexistente"}):
            response = self.client.get(url, params)
            self.assertContains(response, 'data-brand-logo="" hidden')
            self.assertNotContains(response, 'class="collection-brand-logo')

    def test_typed_brand_shows_logo_and_corrects_typo_without_losing_model_terms(self):
        atlas = Watch.objects.create(name="Atlas", brand=self.seiko, model="Atlas GMT", published=True)
        abissal = Watch.objects.create(name="Abissal", brand=self.seiko, model="300", published=True)
        Watch.objects.create(name="Outro Atlas", brand=self.casio, model="Atlas GMT", published=True)
        url = reverse("catalog")

        for query in ("Seiko Atlas GMT", "Sieko Atlas GMT", "Atlas GMT Sieko", "SEÍKO-Atlas GMT"):
            for fragment in ({}, {"fragmento": "1"}):
                with self.subTest(query=query, fragment=fragment):
                    response = self.client.get(url, {"q": query, **fragment})
                    self.assertEqual(response.context["watches"], [atlas])
                    self.assertContains(response, 'data-brand-logo="seiko"')
                    self.assertContains(response, 'class="collection-brand-logo collection-brand-logo-on-dark"')
                    self.assertEqual(response.context["filters"].query_params()["q"], query)
                    self.assertEqual(response.context["filters"].cleaned_data["marca"], [])

        for query in ("Seiko", "Seikoo", "Seik", "Seiqo"):
            with self.subTest(query=query):
                response = self.client.get(url, {"q": query, "fragmento": "1"})
                self.assertEqual(response.context["watches"], [abissal, atlas])
                self.assertContains(response, 'data-brand-logo="seiko"')

        literal = Watch.objects.create(name="Guia de modelos Seiko", published=True)
        response = self.client.get(url, {"q": "Seiko", "fragmento": "1"})
        self.assertEqual(response.context["watches"], [literal, abissal, atlas])

    def test_brand_name_variants_and_absent_or_ambiguous_logos(self):
        shock = Watch.objects.create(name="Esportivo", brand=Brand.objects.get(name="G-SHOCK"), model="Digital", published=True)
        iwc = Watch.objects.create(name="Serra", brand=Brand.objects.get(name="IWC Schaffhausen"), model="Serra 38", published=True)
        url = reverse("catalog")
        for query, watch, slug in (
            ("G Shock Digital", shock, "g-shock"),
            ("IWC Serra 38", iwc, "iwc-schaffhausen"),
            ("IWC Schafhausn Serra 38", iwc, "iwc-schaffhausen"),
        ):
            with self.subTest(query=query):
                response = self.client.get(url, {"q": query, "fragmento": "1"})
                self.assertEqual(response.context["watches"], [watch])
                self.assertContains(response, f'data-brand-logo="{slug}"')

        empty = self.client.get(url, {"q": "Cazio", "fragmento": "1"})
        self.assertEqual(empty.context["watches"], [])
        self.assertContains(empty, 'data-brand-logo="casio"')

        for query in ("Ca", "aço escovado", "Órbita", "Casio Seiko", "Cazio Sieko"):
            with self.subTest(query=query):
                response = self.client.get(url, {"q": query, "fragmento": "1"})
                self.assertContains(response, 'data-brand-logo="" hidden')

        custom = Watch.objects.create(name="Modelo próprio", brand=Brand.objects.create(name="Seikoo", key="seikoo"), published=True)
        response = self.client.get(url, {"q": "Seikoo", "fragmento": "1"})
        self.assertEqual(response.context["watches"], [custom])
        self.assertContains(response, 'data-brand-logo="" hidden')

    def test_brand_filter_takes_logo_priority_and_preview_counts_corrected_search(self):
        seiko = Watch.objects.create(name="Atlas", brand=self.seiko, model="Atlas GMT", published=True)
        url = reverse("catalog")
        query = {"q": "Sieko GMT"}
        response = self.client.get(url, {**query, "marca": "Casio", "fragmento": "1"})
        self.assertEqual(response.context["watches"], [])
        self.assertContains(response, 'data-brand-logo="casio"')

        params = {**query, "marca": ["Casio", "Seiko"]}
        response = self.client.get(url, {**params, "fragmento": "1"})
        self.assertEqual(response.context["watches"], [seiko])
        self.assertContains(response, 'data-brand-logo="" hidden')

        preview = self.client.get(url, {**params, "fragmento": "filtros"}).json()
        self.assertEqual(preview["total"], 1)
        self.assertEqual(preview["counts"]["marca"]["seiko"], 1)
        self.assertEqual(preview["counts"]["modelo"]["atlas gmt"], 1)

    def test_combined_filters_share_fragment_and_hide_unpublished_choices(self):
        url = reverse("catalog")
        query = {"q": "serie", "marca": "orbita", "detalhes": "couro", "genero": "fem"}
        full = self.client.get(url, query)
        partial = self.client.get(url, {**query, "fragmento": "1"})
        self.assertEqual(full.context["watches"], [self.classic])
        self.assertEqual(partial.context["watches"], [self.classic])
        self.assertTemplateUsed(partial, "catalogo/catalog_results.html")
        self.assertNotContains(partial, "<form")
        self.assertContains(full, '<input type="hidden" name="detalhes" value="couro" id="id_detalhes">', html=True)
        self.assertNotContains(full, self.private.brand.name)
        self.assertNotContains(full, self.private.model)

        empty = self.client.get(url, {"q": "Rascunho"})
        self.assertEqual(empty.context["watches"], [])
        self.assertContains(empty, "Nenhum relógio corresponde à busca.")
        self.assertEqual(self.client.get(url).context["watches"], [self.legacy, self.classic, self.sport])

    def test_brand_bar_links_include_empty_brands_but_only_registered_logos(self):
        url = reverse("catalog")
        response = self.client.get(url, {"marca": ["Casio", "Seiko", "órbita"]})
        self.assertContains(response, 'data-brand-value=', count=24)
        self.assertContains(response, 'href="/marcas/iwcschaffhausen/"')
        self.assertContains(response, 'data-brand-value="casio" data-brand-slug="casio" data-selected')
        self.assertContains(response, 'data-brand-value="seiko" data-brand-slug="seiko" data-selected')
        self.assertNotContains(response, 'data-brand-value="orbita"')
        self.assertContains(response, 'data-brand-logo="" hidden')

    def test_multiple_choices_match_within_each_group_and_preview_reflects_other_groups(self):
        seiko = Watch.objects.create(
            name="Cronógrafo", brand=self.seiko, model="Série 42", gender=Watch.Gender.FEMININE, published=True,
        )
        url = reverse("catalog")
        query = {
            "q": "série", "marca": ["ÓRBITA", "SEIKO", "orbita", "desconhecida"],
            "modelo": ["Série 42", "Série 40"], "genero": "fem", "ordem": "nome-asc",
        }
        response = self.client.get(url, query)
        self.assertEqual(response.context["watches"], [self.classic, seiko])
        self.assertEqual(response.context["filters"].cleaned_data["marca"], ["orbita", "seiko"])
        self.assertContains(response, 'href="/?q=s%C3%A9rie&amp;ordem=nome-asc&amp;marca=seiko&amp;modelo=serie+40&amp;modelo=serie+42&amp;genero=fem#filtros-colecao"')
        self.assertContains(response, 'href="/?ordem=nome-asc#filtros-colecao" data-clear-search')

        preview = self.client.get(url, {**query, "fragmento": "filtros"}).json()
        self.assertEqual(preview["total"], 2)
        self.assertEqual(preview["counts"]["genero"], {"masc": 0, "fem": 2, "unisex": 1})
        self.assertEqual(preview["counts"]["modelo"], {"serie 40": 1, "serie 42": 1})
        self.assertEqual(preview["counts"]["marca"]["seiko"], 1)
        self.assertEqual(preview["counts"]["marca"]["casio"], 0)
        self.assertEqual(
            self.client.get(url, {**query, "ordem": "nome-desc"}).context["watches"], [seiko, self.classic],
        )

    def test_filtered_fragment_keeps_gallery_and_metadata_for_the_popup(self):
        WatchMedia.objects.create(watch=self.sport, kind=WatchMedia.Kind.PHOTO, file="capa.webp")
        WatchMedia.objects.create(watch=self.sport, kind=WatchMedia.Kind.VIDEO, file="galeria.mp4")
        url = reverse("catalog")
        query = {"detalhes": "aco", "marca": "orbita"}
        fragment = self.client.get(url, {**query, "fragmento": "1"})

        self.assertContains(self.client.get(url, query), "data-watch-dialog")
        self.assertNotContains(fragment, "data-watch-dialog")
        self.assertContains(fragment, 'aria-haspopup="dialog"', count=3)
        self.assertContains(fragment, '<template data-watch-details>', count=1)
        self.assertContains(fragment, f'id="watch-gallery-{self.sport.pk}-dialog"', count=1)
        self.assertContains(fragment, 'src="/media/capa.webp"', count=2)
        self.assertContains(fragment, 'src="/media/galeria.mp4"', count=2)
        self.assertContains(fragment, "Caixa de aço escovado.")
        self.assertNotContains(fragment, "Pulseira em couro.")

    def test_whatsapp_seller_choices_and_watch_messages(self):
        path = reverse("watch_detail", args=[self.sport.pk])
        origin = "https://catalogo.example"
        message = f"Olá, estou interessado no relógio Edição Atlântico (Órbita, Premium, Série 42, Unissex).\n{origin}{path}"
        sellers = (
            ("Maycon", "5541988703199"),
            ("Alessandro", "5541999898735"),
            ("Rhayane", "5541991140511"),
            ("Adriana", "5541984140991"),
        )
        with self.settings(APP_ORIGIN=origin):
            catalog = self.client.get(reverse("catalog"))
            fragment = self.client.get(reverse("catalog"), {"linha": "premium", "fragmento": "1"})
            legacy_path = reverse("watch_detail", args=[self.legacy.pk])
            legacy_message = f"Olá, estou interessado no relógio Relógio antigo.\n{origin}{legacy_path}"
            detail = self.client.get(legacy_path)

        for response in (catalog, fragment):
            self.assertContains(response, f'href="{path}#vendedores"', count=2)
            self.assertContains(response, f'data-watch-contact="{quote(message, safe="")}"', count=2)
        self.assertContains(catalog, 'id="seletor-vendedor"', count=1)
        self.assertNotContains(fragment, 'id="seletor-vendedor"')
        self.assertContains(detail, f'href="{legacy_path}#vendedores"')
        for name, number in sellers:
            link = f"https://wa.me/{number}"
            self.assertContains(catalog, f'href="{link}"', count=1)
            self.assertContains(catalog, f'aria-label="Falar com {name} no WhatsApp"', count=1)
            self.assertContains(detail, f'href="{link}?text={quote(legacy_message, safe="")}"', count=1)
