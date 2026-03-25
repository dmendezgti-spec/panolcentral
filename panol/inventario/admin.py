from django.contrib import admin
from .models import Usuario, Item, Prestamo, Movimiento

admin.site.register(Usuario)
admin.site.register(Item)
admin.site.register(Prestamo)
admin.site.register(Movimiento)
