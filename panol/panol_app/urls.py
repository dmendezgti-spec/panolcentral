from django.contrib import admin
from django.urls import path
from django.contrib.auth import views as auth_views

from inventario import views

urlpatterns = [
    path("admin/", admin.site.urls),

    # Home (aquí entra admin)
    path("", views.panol_home, name="panol_home"),

    # Carga masiva
    path("carga-masiva/", views.carga_masiva, name="carga_masiva"),

    # Reportes
    path("reporte-cursos/", views.reporte_cursos, name="reporte_cursos"),
    path("reporte-profesores/", views.reporte_profesores, name="reporte_profesores"),
    path("reporte-alumno/<int:usuario_id>/pdf/", views.reporte_alumno_pdf, name="reporte_alumno_pdf"),

    # Dashboard
    path("dashboard/", views.dashboard, name="dashboard"),
    path("dashboard/solicitudes/", views.dashboard_solicitudes, name="dashboard_solicitudes"),

    # API Autocomplete
    path("api/items/", views.buscar_items_api, name="buscar_items_api"),

    # Portal profesores (solo lectura)
    path("portal-profesores/", views.portal_profesor_items, name="portal_profesor_items"),

    # Crear profesor (solo admin)
    path("profesores/crear/", views.crear_profesor, name="crear_profesor"),

    # Login / logout
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
]
