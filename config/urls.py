from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from django.views.decorators.http import require_safe
from django.views.generic.base import RedirectView

from catalogo import views

urlpatterns = [
    path("", views.catalog, name="catalog"),
    path(
        "catalogo/",
        require_safe(RedirectView.as_view(pattern_name="catalog", query_string=True)),
        name="catalog_legacy",
    ),
    path("marcas/", views.catalog_brands, name="catalog_brands"),
    path("marcas/<str:brand_key>/", views.catalog, name="catalog_brand"),
    path("relogios/<int:pk>/", views.watch_detail, name="watch_detail"),
    path("relogios/<int:pk>/foto.jpg", views.watch_cover, name="watch_cover"),
    path("favicon.ico", views.favicon, name="favicon"),
    path("health/", views.health, name="health"),
    path("_media-auth", views.authorize_media, name="authorize_media"),
    path("admin/", views.admin_index, name="admin_index"),
    path("admin/entrar/", views.AdminSignIn.as_view(), name="admin_login"),
    path("admin/sair/", auth_views.LogoutView.as_view(), name="admin_logout"),
    path("admin/senha/", views.staff_page(views.AdminPasswordChange.as_view(
        template_name="catalogo/password.html", success_url=reverse_lazy("admin_index"),
    )), name="admin_password"),
    path("admin/marcas/", views.admin_brands, name="admin_brands"),
    path("admin/marcas/nova/", views.edit_brand, name="admin_add_brand"),
    path("admin/marcas/<int:pk>/editar/", views.edit_brand, name="admin_edit_brand"),
    path("admin/marcas/<int:pk>/excluir/", views.delete_brand, name="admin_delete_brand"),
    path("admin/relogios/novo/", views.edit_watch, name="admin_add"),
    path("admin/relogios/<int:pk>/editar/", views.edit_watch, name="admin_edit"),
    path("admin/relogios/<int:pk>/excluir/", views.delete_watch, name="admin_delete"),
]
