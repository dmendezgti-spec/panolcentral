from django import template

register = template.Library()


@register.filter
def en_grupo(user, group_name):
    """
    Uso en templates:
        {% if request.user|en_grupo:"admin_panol" %}
            ...
        {% endif %}
    """
    return user.is_authenticated and user.groups.filter(name=group_name).exists()
