def es_admin_panol(user):
    """
    True si el usuario es superusuario, staff o está en el grupo 'admin_panol'
    """
    if not user.is_authenticated:
        return False
    return (
        user.is_superuser
        or user.is_staff
        or user.groups.filter(name='admin_panol').exists()
    )


def es_profesor_lectura(user):
    """
    True si el usuario pertenece al grupo 'profesor_lectura'
    """
    return user.is_authenticated and user.groups.filter(name='profesor_lectura').exists()


def puede_ver_portal_profesores(user):
    """
    Pueden ver el portal:
      - profes del grupo 'profesor_lectura'
      - admins de pañol (staff/superuser/'admin_panol')
    """
    return es_profesor_lectura(user) or es_admin_panol(user)
