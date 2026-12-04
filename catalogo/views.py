import hashlib
import re
from functools import wraps
from io import BytesIO
from urllib.parse import quote, urlsplit

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Q, prefetch_related_objects
from django.db.models.deletion import ProtectedError
from django.http import Http404, HttpResponse, HttpResponseNotFound, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe
from PIL import Image

from .brands import fold_text, logo_for_brand
from .filters import CatalogFilters
from .forms import BrandForm, DeleteWatchForm, StaffLoginForm, WatchForm
from .media import PHOTO_PREVIEW_MAX_EDGE, StaleWatchError, delete_assets, remove_watch, save_brand, save_watch
from .models import Brand, Watch, WatchMedia

MEDIA_PATH = re.compile(r"/media/([0-9a-f]{32}\.(?:webp|mp4))\Z")
WHATSAPP_SELLERS = (
    ("Maycon", "5541988703199"),
    ("Alessandro", "5541999898735"),
    ("Rhayane", "5541991140511"),
    ("Adriana", "5541984140991"),
)
STALE_MESSAGE = "Este cadastro mudou em outra aba. Reabra o item para ver a versão atual."
BRAND_LINE_CHOICES = (
    (Watch.Line.PREMIUM, f"Linha {Watch.Line.PREMIUM.label}"),
    (Watch.Line.C, Watch.Line.C.label),
)


def watch_spec_summary(watch):
    return ", ".join(filter(None, (
        watch.brand.name if watch.brand_id else "",
        watch.get_line_display(),
        watch.model,
        watch.get_gender_display(),
    )))


def watch_contact_text(watch, summary, page_url):
    label = f"{watch.name} ({summary})" if summary else watch.name
    message = f"Olá, estou interessado no relógio {label}.\n{page_url}"
    return quote(message, safe="")


def public_watch_url(watch):
    return settings.APP_ORIGIN.rstrip("/") + reverse("watch_detail", args=[watch.pk])


def public_catalog_brands():
    return Brand.objects.filter(Q(watches__published=True) | ~Q(logo_slug="", logo_file="")).distinct()


def catalog_brand_links(brands, selected=()):
    links = []
    for brand in brands:
        value = fold_text(brand.name)
        links.append({
            **(logo_for_brand(brand) or {}),
            "name": brand.name,
            "value": value,
            "selected": value in selected,
            "url": reverse("catalog_brand", args=[brand.key]),
        })
    return links


def catalog_filter_url(catalog_path, params, anchor="filtros-colecao"):
    query = params.urlencode()
    return f"{catalog_path}{'?' + query if query else ''}#{anchor}"


def catalog_line_links(catalog_path, params, brand_page):
    selected = params.getlist("linha")
    choices = BRAND_LINE_CHOICES if brand_page else (("", "Todas as linhas"), *BRAND_LINE_CHOICES)
    links = []
    for value, label in choices:
        query = params.copy()
        query.setlist("linha", [value] if value else [])
        links.append({
            "value": value,
            "label": label,
            "url": catalog_filter_url(catalog_path, query, anchor="linhas-colecao"),
            "selected": query.getlist("linha") == selected,
        })
    return links


@require_safe
def catalog_brands(request):
    return render(request, "catalogo/catalog.html", {
        "brands_page": True,
        "brand_links": catalog_brand_links(public_catalog_brands()),
        "brand_line_choices": BRAND_LINE_CHOICES,
    })


@require_safe
def catalog(request, brand_key=None):
    public_watches = Watch.objects.filter(published=True).select_related("brand")
    catalog_path = reverse("catalog")
    data = request.GET
    brand = None
    if brand_key is not None:
        brand = get_object_or_404(public_catalog_brands(), key=brand_key)
        public_watches = public_watches.filter(brand=brand)
        catalog_path = reverse("catalog_brand", args=[brand.key])
        data = data.copy()
        data.pop("marca", None)
    published = list(public_watches)
    logo_brands = list(Brand.objects.exclude(logo_slug="", logo_file=""))
    filters = CatalogFilters(data, published, logo_brands)
    watches, counts = filters.matching_watches(published)
    state = {"total": len(watches), "counts": counts}
    fragment = request.GET.get("fragmento")
    if fragment == "filtros":
        return JsonResponse(state)

    params = filters.query_params()
    state["query"] = params.urlencode()
    active_filters = []
    for name, value, label in filters.active_options():
        remaining = params.copy()
        remaining.setlist(name, [selected for selected in params.getlist(name) if selected != value])
        active_filters.append({"label": label, "url": catalog_filter_url(catalog_path, remaining)})
    sorted_only = params.copy()
    for name in params:
        if name != "ordem":
            del sorted_only[name]

    awaiting_line = brand is not None and not params.getlist("linha")
    visible_watches = [] if awaiting_line else watches
    prefetch_related_objects(visible_watches, "media")
    for watch in visible_watches:
        watch.whatsapp_text = watch_contact_text(watch, watch_spec_summary(watch), public_watch_url(watch))
    logos = {item.name: logo_for_brand(item) for item in logo_brands}
    display_brand = filters.display_brand
    line_links = []
    if brand or display_brand or filters.cleaned_data["marca"]:
        line_links = catalog_line_links(catalog_path, params, bool(brand))
    context = {
        "watches": visible_watches,
        "has_published": bool(published),
        "filters": filters,
        "catalog_path": catalog_path,
        "catalog_brand": brand,
        "brand_logo": logos.get(display_brand) if not brand else None,
        "awaiting_line": awaiting_line,
        "line_links": line_links,
        "filter_state": state,
        "active_filters": active_filters,
        "clear_url": catalog_filter_url(catalog_path, sorted_only),
    }
    if fragment == "1":
        return render(request, "catalogo/catalog_fragment.html", context)

    context["whatsapp_sellers"] = WHATSAPP_SELLERS
    brands = public_catalog_brands().exclude(pk=brand.pk) if brand else logo_brands
    context["brand_links"] = catalog_brand_links(brands, filters.cleaned_data["marca"])
    context["brand_line_choices"] = BRAND_LINE_CHOICES
    context["filter_groups"] = [
        {
            "name": name,
            "label": filters.fields[name].label,
            "selected": bool(filters.cleaned_data[name]),
            "options": [
                {
                    "value": value, "label": label, "count": counts[name][value],
                    "selected": value in filters.cleaned_data[name],
                }
                for value, label in choices.items()
            ],
        }
        for name, choices in filters.choices.items()
        if not brand or name != "marca"
    ]
    return render(request, "catalogo/catalog.html", context)


@require_safe
def watch_detail(request, pk):
    watch = get_object_or_404(Watch.objects.select_related("brand").prefetch_related("media"), pk=pk, published=True)
    summary = watch_spec_summary(watch)
    page_url = public_watch_url(watch)
    cover_url = watch.cover_src
    if MEDIA_PATH.fullmatch(cover_url):
        cover_url = f"{settings.APP_ORIGIN.rstrip('/')}{reverse('watch_cover', args=[pk])}?v={watch.revision}"
    return render(request, "catalogo/watch_detail.html", {
        "watch": watch,
        "summary": summary,
        "page_url": page_url,
        "cover_url": cover_url,
        "whatsapp_text": watch_contact_text(watch, summary, page_url),
        "whatsapp_sellers": WHATSAPP_SELLERS,
    })


@require_safe
@never_cache
def watch_cover(request, pk):
    watch = get_object_or_404(Watch.objects.prefetch_related("media"), pk=pk, published=True)
    match = MEDIA_PATH.fullmatch(watch.cover_src)
    if not match or not match[1].endswith(".webp"):
        raise Http404

    preview = BytesIO()
    try:
        with default_storage.open(match[1], "rb") as source, Image.open(source, formats=("WEBP",)) as photo:
            photo.thumbnail((PHOTO_PREVIEW_MAX_EDGE, PHOTO_PREVIEW_MAX_EDGE), Image.Resampling.LANCZOS)
            photo.convert("RGB").save(preview, "JPEG", quality=85, optimize=True)
    except (OSError, Image.DecompressionBombError) as error:
        raise Http404 from error
    return HttpResponse(preview.getvalue(), content_type="image/jpeg")


@require_safe
def favicon(request):
    return redirect(static("catalogo/favicon.ico"))


@require_safe
def health(request):
    Watch.objects.exists()
    return HttpResponse("ok", content_type="text/plain")


@require_safe
@never_cache
def authorize_media(request):
    original_path = urlsplit(request.headers.get("X-Forwarded-Uri", "")).path
    match = MEDIA_PATH.fullmatch(original_path)
    if not match or request.headers.get("X-Forwarded-Method") not in {"GET", "HEAD"}:
        return HttpResponseNotFound()

    name = match.group(1)
    items = WatchMedia.objects.filter(Q(file=name) | Q(poster=name) | Q(preview=name))
    user = request.user
    if not (user.is_active and user.is_staff):
        items = items.filter(watch__published=True)
    if items.exists():
        return HttpResponse(status=204)
    if name.endswith(".webp") and Brand.objects.filter(Q(logo_file=name) | Q(logo_preview=name)).exists():
        return HttpResponse(status=204)
    return HttpResponseNotFound()


class AdminPasswordChange(PasswordChangeView):
    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Senha atualizada.")
        return response


def staff_page(view):
    @login_required
    @never_cache
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_active and request.user.is_staff):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


class AdminSignIn(LoginView):
    template_name = "catalogo/login.html"
    authentication_form = StaffLoginForm
    redirect_authenticated_user = True
    window = 900
    max_failures = 12

    def post(self, request, *args, **kwargs):
        # The app is reachable only through Caddy, which sets the verified client IP.
        address = request.headers.get("X-Catalog-Client-IP", request.META.get("REMOTE_ADDR", ""))
        self.attempt_key = "login:" + hashlib.sha256(address.encode()).hexdigest()
        if cache.get(self.attempt_key, 0) >= self.max_failures:
            form = self.get_form()
            form.add_error(None, "Muitas tentativas. Aguarde 15 minutos e tente novamente.")
            return self.render_to_response(self.get_context_data(form=form), status=429)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        cache.delete(self.attempt_key)
        return super().form_valid(form)

    def form_invalid(self, form):
        if not cache.add(self.attempt_key, 1, self.window):
            try:
                cache.incr(self.attempt_key)
            except ValueError:
                cache.add(self.attempt_key, 1, self.window)
        return super().form_invalid(form)


@staff_page
def admin_index(request):
    watches = Watch.objects.prefetch_related("media")
    return render(request, "catalogo/admin_index.html", {"watches": watches})


@staff_page
@require_safe
def admin_brands(request):
    brands = [(brand, logo_for_brand(brand)) for brand in Brand.objects.all()]
    return render(request, "catalogo/admin_brands.html", {"brands": brands})


@staff_page
@require_http_methods(["GET", "HEAD", "POST"])
def edit_brand(request, pk=None):
    brand = get_object_or_404(Brand, pk=pk) if pk is not None else None
    if request.method == "POST":
        form = BrandForm(request.POST, request.FILES)
        if form.is_valid() and (saved := save_brand(form, pk)):
            action = "atualizada" if brand else "cadastrada"
            messages.success(request, f'“{saved.name}” foi {action}.')
            return redirect("admin_brands")
    else:
        form = BrandForm(initial={"name": brand.name} if brand else None)
    return render(request, "catalogo/edit_brand.html", {
        "form": form, "brand": brand, "current_logo": logo_for_brand(brand) if brand else None,
    })


@staff_page
@require_http_methods(["GET", "HEAD", "POST"])
def delete_brand(request, pk):
    if request.method == "POST":
        try:
            with transaction.atomic():
                brand = get_object_or_404(Brand, pk=pk)
                if request.POST.get("brand_name") != brand.name:
                    return render(request, "catalogo/delete_brand.html", {
                        "brand": brand, "in_use": brand.watches.exists(), "changed": True,
                    }, status=409)
                assets = brand.logo_assets
                brand.delete()
                transaction.on_commit(lambda: delete_assets(assets))
        except ProtectedError:
            return render(request, "catalogo/delete_brand.html", {"brand": brand, "in_use": True}, status=409)
        messages.success(request, f'“{brand.name}” foi excluída.')
        return redirect("admin_brands")
    brand = get_object_or_404(Brand, pk=pk)
    return render(request, "catalogo/delete_brand.html", {"brand": brand, "in_use": brand.watches.exists()})


@staff_page
def edit_watch(request, pk=None):
    watch = get_object_or_404(Watch.objects.prefetch_related("media"), pk=pk) if pk is not None else None
    status = 200
    if request.method == "POST":
        form = WatchForm(request.POST, request.FILES, watch=watch)
        if form.is_valid():
            try:
                saved = save_watch(form)
            except StaleWatchError:
                form.add_error(None, STALE_MESSAGE)
                status = 409
            else:
                if saved:
                    messages.success(request, f'“{saved.name}” foi salvo.')
                    return redirect("admin_index")
    else:
        form = WatchForm(watch=watch)

    return render(request, "catalogo/edit_watch.html", {"watch": watch, "form": form}, status=status)


@staff_page
def delete_watch(request, pk):
    watch = get_object_or_404(Watch, pk=pk)
    form = DeleteWatchForm(initial={"revision": watch.revision})
    if request.method == "POST":
        submitted = DeleteWatchForm(request.POST)
        if not submitted.is_valid():
            return HttpResponse(status=400)
        try:
            remove_watch(pk, submitted.cleaned_data["revision"])
        except StaleWatchError:
            messages.error(request, STALE_MESSAGE)
            return redirect("admin_index")
        messages.success(request, f'“{watch.name}” foi excluído.')
        return redirect("admin_index")

    return render(request, "catalogo/delete_watch.html", {"watch": watch, "form": form})
