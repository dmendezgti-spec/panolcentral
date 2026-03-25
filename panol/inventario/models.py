from django.db import models
from django.utils import timezone

# -----------------------------
#     USUARIOS (ALUMNOS/PROFES)
# -----------------------------
class Usuario(models.Model):
    TIPO_USUARIO_CHOICES = [
        ('alumno', 'Alumno'),
        ('profesor', 'Profesor'),
        ('admin', 'Admin de Pañol'),
    ]

    rut = models.CharField(max_length=12, unique=True)
    nombre = models.CharField(max_length=100)
    tipo = models.CharField(max_length=10, choices=TIPO_USUARIO_CHOICES)
    credencial_codigo = models.CharField(
        max_length=50,
        unique=True,
        help_text="Código QR o código de barras"
    )

    # NUEVOS CAMPOS
    curso = models.CharField(max_length=50, blank=True, null=True)
    especialidad = models.CharField(max_length=50, blank=True, null=True)

    activo = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.nombre} ({self.rut})"


# -----------------------------
#     ÍTEMS (HERRAMIENTAS / FUNGIBLES)
# -----------------------------
class Item(models.Model):
    TIPO_ITEM_CHOICES = [
        ('herramienta', 'Herramienta'),
        ('fungible', 'Fungible'),
    ]

    nombre = models.CharField(max_length=200)
    codigo_interno = models.CharField(max_length=50, unique=True)
    tipo = models.CharField(max_length=20, choices=TIPO_ITEM_CHOICES)

    ubicacion = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Ubicación física en el pañol. Ej: Estante A1, Casilla H4..."
    )

    # área del taller
    area = models.CharField(
        max_length=50,
        default='general',
        help_text="mecanica / electricidad / telecom / general"
    )

    # stock
    stock_actual = models.IntegerField(default=0)
    stock_minimo = models.IntegerField(default=0)

    def __str__(self):
        return f"{self.nombre} ({self.codigo_interno})"


# -----------------------------
#     PRÉSTAMOS DE HERRAMIENTAS
# -----------------------------
class Prestamo(models.Model):
    ESTADO_CHOICES = [
        ('pendiente', 'Pendiente'),
        ('devuelto', 'Devuelto'),
        ('perdido', 'Perdido'),
    ]

    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE)
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    cantidad = models.IntegerField(default=1)
    fecha_prestamo = models.DateTimeField(default=timezone.now)
    fecha_devolucion = models.DateTimeField(blank=True, null=True)
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='pendiente')

    # comentario que agregaste para las devoluciones
    observacion_devolucion = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.usuario.nombre} - {self.item.nombre} ({self.estado})"


# -----------------------------
#     MOVIMIENTOS DE BODEGA
# -----------------------------
class Movimiento(models.Model):
    TIPO_MOVIMIENTO = [
        ('entrada', 'Entrada'),
        ('salida', 'Salida'),
    ]

    usuario = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True)
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    tipo = models.CharField(max_length=20, choices=TIPO_MOVIMIENTO)
    cantidad = models.IntegerField(default=1)
    fecha = models.DateTimeField(default=timezone.now)

    responsable_panol = models.CharField(
        max_length=100,
        default='Sistema',
        help_text="Nombre del pañolero que registró el movimiento"
    )

    def __str__(self):
        return f"{self.tipo.upper()} - {self.item.nombre} ({self.cantidad})"


# -----------------------------
#     SOLICITUDES DE PAÑOL (PROFESORES)
# -----------------------------
class SolicitudPanol(models.Model):
    ESTADO_CHOICES = [
        ("pendiente", "Pendiente"),
        ("aprobada", "Aprobada"),
        ("rechazada", "Rechazada"),
        ("preparando", "Preparando"),
        ("entregado", "Entregado"),
    ]

    profesor = models.ForeignKey(Usuario, on_delete=models.CASCADE)
    curso = models.CharField(max_length=100)           # Curso que recibirá materiales
    fecha_clase = models.DateField()                  # Fecha de uso

    estado = models.CharField(
        max_length=20,
        choices=ESTADO_CHOICES,
        default="pendiente"
    )

    comentarios = models.TextField(blank=True, null=True)

    creada_en = models.DateTimeField(auto_now_add=True)
    actualizada_en = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Solicitud {self.id} - {self.profesor.nombre} ({self.estado})"


class SolicitudItem(models.Model):
    solicitud = models.ForeignKey(SolicitudPanol, on_delete=models.CASCADE, related_name="items")
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    cantidad = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"{self.item.nombre} x {self.cantidad}"
