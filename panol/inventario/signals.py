# inventario/signals.py
from django.contrib.auth.models import Group, Permission
from django.db.models.signals import post_migrate
from django.dispatch import receiver
from django.apps import apps

@receiver(post_migrate)
def crear_grupos(sender, **kwargs):
    """
    Crea/actualiza los grupos:
    - admin_panol: todos los permisos sobre inventario
    - profesor_lectura: solo permisos de lectura (view_*)
    """
    if sender.name != 'inventario':
        return

    # Obtén todos los modelos de la app inventario
    app_config = apps.get_app_config('inventario')
    content_types = []
    from django.contrib.contenttypes.models import ContentType
    for model in app_config.get_models():
        content_types.append(ContentType.objects.get_for_model(model))

    # Grupo admin_panol
    admin_group, _ = Group.objects.get_or_create(name='admin_panol')
    # Grupo profesor_lectura
    prof_group, _ = Group.objects.get_or_create(name='profesor_lectura')

    # Permisos asociados a esos modelos
    for ct in content_types:
        perms = Permission.objects.filter(content_type=ct)

        # Admin pañol: todos los permisos de la app
        admin_group.permissions.add(*perms)

        # Profesor: solo permisos de lectura (view_)
        view_perms = perms.filter(codename__startswith='view_')
        prof_group.permissions.add(*view_perms)
