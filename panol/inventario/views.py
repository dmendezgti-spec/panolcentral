from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.db import models
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpResponse, JsonResponse
from django.contrib.staticfiles import finders
from django.utils.dateparse import parse_date
from django.db.models import Count, Q
from django.conf import settings
from django.contrib.auth import logout, authenticate, login
from django.contrib.auth.models import User, Group
from django.contrib import messages

from .models import Usuario, Prestamo, Item, Movimiento, SolicitudPanol, SolicitudItem
from .utils import es_admin_panol, es_profesor_lectura, puede_ver_portal_profesores

import csv, io, json
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle


# =========================================================
# LOGIN (redirige por rol)
# =========================================================
def login_view(request):
    """
    Admin pañol -> / (panol_home)
    Profesor lectura -> /portal-profesores/
    Otros -> no acceso
    """
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "").strip()

        user = authenticate(request, username=username, password=password)
        if user is None:
            return render(request, "login.html", {"form_errors": True})

        login(request, user)

        if es_admin_panol(user):
            return redirect("panol_home")

        if es_profesor_lectura(user):
            return redirect("portal_profesor_items")

        # si no es admin ni prof lectura -> no acceso
        logout(request)
        return render(request, "login.html", {"no_access": True})

    return render(request, "login.html")


# =========================================================
# HOME PAÑOL (SOLO ADMIN)
# =========================================================
@login_required
@user_passes_test(es_admin_panol)
def panol_home(request):
    usuario = None
    prestamos = None
    credencial = ''
    mensaje_error = ''
    mensaje_exito = ''

    if request.method == 'POST':
        accion = request.POST.get('accion')
        credencial = request.POST.get('credencial', '').strip()

        # Buscar usuario por credencial
        try:
            usuario = Usuario.objects.get(credencial_codigo=credencial)
        except Usuario.DoesNotExist:
            usuario = None
            mensaje_error = "No se encontró un usuario con esa credencial."

        # ENTREGAR
        if accion == 'entrega' and usuario:
            item_id = request.POST.get('item_id')
            cantidad_str = request.POST.get('cantidad', '1')

            try:
                cantidad = int(cantidad_str)
                if cantidad < 1:
                    cantidad = 1
            except ValueError:
                cantidad = 1

            if not item_id:
                mensaje_error = "Debes seleccionar un ítem desde la lista."
            else:
                try:
                    item = Item.objects.get(id=int(item_id))

                    # Validar stock
                    if item.stock_actual < cantidad:
                        mensaje_error = f"No hay suficiente stock de '{item.nombre}'. Stock: {item.stock_actual}"
                    else:
                        Movimiento.objects.create(
                            usuario=usuario,
                            item=item,
                            tipo='salida',
                            cantidad=cantidad,
                            responsable_panol=str(request.user.username or 'pañol')
                        )

                        item.stock_actual -= cantidad
                        item.save()

                        Prestamo.objects.create(
                            usuario=usuario,
                            item=item,
                            cantidad=cantidad,
                            estado='pendiente',
                        )

                        mensaje_exito = f"Entrega registrada: {cantidad} ud. de '{item.nombre}'."

                except Item.DoesNotExist:
                    mensaje_error = "El ítem no existe (selecciona uno válido)."
                except ValueError:
                    mensaje_error = "Selección inválida de ítem."

        # DEVOLVER (CON COMENTARIO)
        elif accion == 'devolver' and usuario:
            prestamo_id = request.POST.get('prestamo_id')
            comentario = request.POST.get('comentario_devolucion', '').strip()

            if prestamo_id:
                try:
                    prestamo = Prestamo.objects.get(id=prestamo_id, usuario=usuario)
                    item = prestamo.item

                    if prestamo.estado != 'pendiente':
                        mensaje_error = "Este préstamo ya fue devuelto o marcado como perdido."
                    else:
                        prestamo.estado = 'devuelto'
                        prestamo.fecha_devolucion = timezone.now()

                        # guardar comentario si viene
                        if comentario:
                            prestamo.observacion_devolucion = comentario

                        prestamo.save()

                        Movimiento.objects.create(
                            usuario=usuario,
                            item=item,
                            tipo='entrada',
                            cantidad=prestamo.cantidad,
                            responsable_panol=str(request.user.username or 'pañol')
                        )

                        item.stock_actual += prestamo.cantidad
                        item.save()

                        mensaje_exito = f"Devolución registrada: {prestamo.cantidad} ud. de '{item.nombre}'."

                except Prestamo.DoesNotExist:
                    mensaje_error = "El préstamo no existe."

        if usuario:
            prestamos = Prestamo.objects.filter(usuario=usuario, estado='pendiente')

    else:
        credencial = request.GET.get('credencial', '').strip()
        if credencial:
            try:
                usuario = Usuario.objects.get(credencial_codigo=credencial)
                prestamos = Prestamo.objects.filter(usuario=usuario, estado='pendiente')
            except Usuario.DoesNotExist:
                usuario = None
                mensaje_error = "No se encontró un usuario con esa credencial."

    context = {
        'credencial': credencial,
        'usuario': usuario,
        'prestamos': prestamos,
        'mensaje_error': mensaje_error,
        'mensaje_exito': mensaje_exito,
        'es_admin': True,  # ya entra solo admin por decorador
    }
    return render(request, 'panol_home.html', context)


# =========================================================
# CARGA MASIVA (LOGIN REQUERIDO, SOLO ADMIN SI QUIERES)
# =========================================================
@login_required
@user_passes_test(es_admin_panol)
def carga_masiva(request):
    resultado = None
    errores = []

    if request.method == 'POST':
        tipo = request.POST.get('tipo')
        archivo = request.FILES.get('archivo')

        if not archivo:
            errores.append("Debe seleccionar un archivo CSV.")
        else:
            try:
                data = archivo.read().decode('utf-8')
                f = io.StringIO(data)
                reader = csv.DictReader(f)

                creados = 0
                actualizados = 0

                if tipo == 'items':
                    for idx, row in enumerate(reader, start=2):
                        try:
                            nombre = row.get('nombre', '').strip()
                            codigo_interno = row.get('codigo_interno', '').strip()
                            tipo_item = row.get('tipo', '').strip()
                            area = row.get('area', '').strip() or 'general'
                            ubicacion = row.get('ubicacion', '').strip()
                            stock_actual = int(row.get('stock_actual', 0))
                            stock_minimo = int(row.get('stock_minimo', 0))

                            if not nombre or not codigo_interno or not tipo_item:
                                errores.append(f"Fila {idx}: faltan campos obligatorios.")
                                continue

                            item, created = Item.objects.update_or_create(
                                codigo_interno=codigo_interno,
                                defaults={
                                    'nombre': nombre,
                                    'tipo': tipo_item,
                                    'area': area,
                                    'ubicacion': ubicacion,
                                    'stock_actual': stock_actual,
                                    'stock_minimo': stock_minimo,
                                }
                            )
                            if created:
                                creados += 1
                            else:
                                actualizados += 1
                        except Exception as e:
                            errores.append(f"Fila {idx}: error {e}")

                elif tipo == 'usuarios':
                    for idx, row in enumerate(reader, start=2):
                        try:
                            rut = row.get('rut', '').strip()
                            nombre = row.get('nombre', '').strip()
                            tipo_usuario = row.get('tipo', '').strip()
                            credencial_codigo = row.get('credencial_codigo', '').strip()
                            curso = row.get('curso', '').strip()
                            especialidad = row.get('especialidad', '').strip()
                            activo_str = (row.get('activo', '1') or '1').strip()

                            if not rut or not nombre or not tipo_usuario or not credencial_codigo:
                                errores.append(f"Fila {idx}: faltan campos obligatorios.")
                                continue

                            activo = activo_str.lower() in ['1', 'true', 'si', 'sí', 'activo', 'yes']

                            usuario, created = Usuario.objects.update_or_create(
                                rut=rut,
                                defaults={
                                    'nombre': nombre,
                                    'tipo': tipo_usuario,
                                    'credencial_codigo': credencial_codigo,
                                    'curso': curso,
                                    'especialidad': especialidad,
                                    'activo': activo,
                                }
                            )
                            if created:
                                creados += 1
                            else:
                                actualizados += 1

                        except Exception as e:
                            errores.append(f"Fila {idx}: error {e}")

                else:
                    errores.append("Debe seleccionar un tipo válido (ítems o usuarios).")

                resultado = {
                    'creados': creados,
                    'actualizados': actualizados,
                    'tipo': tipo,
                }

            except UnicodeDecodeError:
                errores.append("Error al leer el archivo. Asegúrese de que esté en UTF-8.")
            except Exception as e:
                errores.append(f"Error general procesando el archivo: {e}")

    context = {
        'resultado': resultado,
        'errores': errores,
    }
    return render(request, 'carga_masiva.html', context)


# =========================================================
# REPORTE CURSOS (ADMIN)
# =========================================================
@login_required
@user_passes_test(es_admin_panol)
def reporte_cursos(request):
    mensaje_error = ''
    mensaje_exito = ''

    curso_sel = ''
    esp_sel = ''
    fecha_desde_str = ''
    fecha_hasta_str = ''
    fecha_desde = None
    fecha_hasta = None

    if request.method == 'POST':
        accion = request.POST.get('accion', '')
        prestamo_id = request.POST.get('prestamo_id')

        curso_sel = request.POST.get('curso_sel', '').strip()
        esp_sel = request.POST.get('esp_sel', '').strip()
        fecha_desde_str = request.POST.get('fecha_desde', '').strip()
        fecha_hasta_str = request.POST.get('fecha_hasta', '').strip()

        if fecha_desde_str:
            fecha_desde = parse_date(fecha_desde_str)
        if fecha_hasta_str:
            fecha_hasta = parse_date(fecha_hasta_str)

        if accion == 'devolver_desde_curso' and prestamo_id:
            try:
                prestamo = Prestamo.objects.select_related('item', 'usuario').get(id=prestamo_id)

                if prestamo.estado != 'pendiente':
                    mensaje_error = "Este préstamo ya fue devuelto o está marcado como perdido."
                else:
                    comentario = request.POST.get('comentario_devolucion', '').strip()
                    if comentario:
                        prestamo.observacion_devolucion = comentario

                    prestamo.estado = 'devuelto'
                    prestamo.fecha_devolucion = timezone.now()
                    prestamo.save()

                    Movimiento.objects.create(
                        usuario=prestamo.usuario,
                        item=prestamo.item,
                        tipo='entrada',
                        cantidad=prestamo.cantidad,
                        responsable_panol=str(request.user.username or 'pañol'),
                    )

                    item = prestamo.item
                    item.stock_actual += prestamo.cantidad
                    item.save()

                    mensaje_exito = (
                        f"Se registró la devolución de {prestamo.cantidad} ud(s) de "
                        f"'{item.nombre}' para {prestamo.usuario.nombre}."
                    )

            except Prestamo.DoesNotExist:
                mensaje_error = "El préstamo seleccionado no existe."

    else:
        curso_sel = request.GET.get('curso', '').strip()
        esp_sel = request.GET.get('especialidad', '').strip()
        fecha_desde_str = request.GET.get('desde', '').strip()
        fecha_hasta_str = request.GET.get('hasta', '').strip()

        if fecha_desde_str:
            fecha_desde = parse_date(fecha_desde_str)
        if fecha_hasta_str:
            fecha_hasta = parse_date(fecha_hasta_str)

    prestamos = Prestamo.objects.filter(
        estado='pendiente',
        usuario__tipo='alumno'
    ).select_related('usuario', 'item').order_by(
        'usuario__curso', 'usuario__especialidad', 'usuario__nombre'
    )

    if curso_sel:
        prestamos = prestamos.filter(usuario__curso=curso_sel)
    if esp_sel:
        prestamos = prestamos.filter(usuario__especialidad=esp_sel)
    if fecha_desde:
        prestamos = prestamos.filter(fecha_prestamo__date__gte=fecha_desde)
    if fecha_hasta:
        prestamos = prestamos.filter(fecha_prestamo__date__lte=fecha_hasta)

    cursos = Usuario.objects.filter(
        tipo='alumno'
    ).exclude(
        curso__isnull=True
    ).exclude(
        curso__exact=''
    ).values_list('curso', flat=True).distinct().order_by('curso')

    especialidades = Usuario.objects.filter(
        tipo='alumno'
    ).exclude(
        especialidad__isnull=True
    ).exclude(
        especialidad__exact=''
    ).values_list('especialidad', flat=True).distinct().order_by('especialidad')

    context = {
        'prestamos': prestamos,
        'cursos': cursos,
        'especialidades': especialidades,
        'curso_sel': curso_sel,
        'esp_sel': esp_sel,
        'fecha_desde': fecha_desde_str,
        'fecha_hasta': fecha_hasta_str,
        'mensaje_error': mensaje_error,
        'mensaje_exito': mensaje_exito,
    }
    return render(request, 'reporte_cursos.html', context)


# =========================================================
# REPORTE PROFESORES (ADMIN)
# =========================================================
@login_required
@user_passes_test(es_admin_panol)
def reporte_profesores(request):
    mensaje_error = ''
    mensaje_exito = ''

    profesor_id = ''
    fecha_desde_str = ''
    fecha_hasta_str = ''
    fecha_desde = None
    fecha_hasta = None

    if request.method == 'POST':
        accion = request.POST.get('accion', '')
        prestamo_id = request.POST.get('prestamo_id')

        profesor_id = request.POST.get('profesor_sel', '').strip()
        fecha_desde_str = request.POST.get('fecha_desde', '').strip()
        fecha_hasta_str = request.POST.get('fecha_hasta', '').strip()

        if fecha_desde_str:
            fecha_desde = parse_date(fecha_desde_str)
        if fecha_hasta_str:
            fecha_hasta = parse_date(fecha_hasta_str)

        if accion == 'devolver_desde_profesor' and prestamo_id:
            try:
                prestamo = Prestamo.objects.select_related('item', 'usuario').get(id=prestamo_id)

                if prestamo.estado != 'pendiente':
                    mensaje_error = "Este préstamo ya fue devuelto o está marcado como perdido."
                else:
                    comentario = request.POST.get('comentario_devolucion', '').strip()
                    if comentario:
                        prestamo.observacion_devolucion = comentario

                    prestamo.estado = 'devuelto'
                    prestamo.fecha_devolucion = timezone.now()
                    prestamo.save()

                    Movimiento.objects.create(
                        usuario=prestamo.usuario,
                        item=prestamo.item,
                        tipo='entrada',
                        cantidad=prestamo.cantidad,
                        responsable_panol=str(request.user.username or 'pañol'),
                    )

                    item = prestamo.item
                    item.stock_actual += prestamo.cantidad
                    item.save()

                    mensaje_exito = (
                        f"Se registró la devolución de {prestamo.cantidad} ud(s) de "
                        f"'{item.nombre}' para el profesor {prestamo.usuario.nombre}."
                    )

            except Prestamo.DoesNotExist:
                mensaje_error = "El préstamo seleccionado no existe."

    else:
        profesor_id = request.GET.get('profesor', '').strip()
        fecha_desde_str = request.GET.get('desde', '').strip()
        fecha_hasta_str = request.GET.get('hasta', '').strip()

        if fecha_desde_str:
            fecha_desde = parse_date(fecha_desde_str)
        if fecha_hasta_str:
            fecha_hasta = parse_date(fecha_hasta_str)

    prestamos = Prestamo.objects.filter(
        estado='pendiente',
        usuario__tipo='profesor'
    ).select_related('usuario', 'item').order_by('usuario__nombre', 'fecha_prestamo')

    if profesor_id:
        prestamos = prestamos.filter(usuario__id=profesor_id)
    if fecha_desde:
        prestamos = prestamos.filter(fecha_prestamo__date__gte=fecha_desde)
    if fecha_hasta:
        prestamos = prestamos.filter(fecha_prestamo__date__lte=fecha_hasta)

    profesores = Usuario.objects.filter(
        tipo='profesor',
        activo=True
    ).order_by('nombre')

    context = {
        'prestamos': prestamos,
        'profesores': profesores,
        'profesor_sel': profesor_id,
        'fecha_desde': fecha_desde_str,
        'fecha_hasta': fecha_hasta_str,
        'mensaje_error': mensaje_error,
        'mensaje_exito': mensaje_exito,
    }
    return render(request, 'reporte_profesores.html', context)


# =========================================================
# PDF REPORTE (ADMIN)
# =========================================================
@login_required
@user_passes_test(es_admin_panol)
def reporte_alumno_pdf(request, usuario_id):
    usuario = get_object_or_404(Usuario, id=usuario_id)

    prestamos = (
        Prestamo.objects
        .filter(usuario=usuario)
        .select_related('item')
        .order_by('-fecha_prestamo')
    )

    prestamos_pendientes_ids = set(
        Prestamo.objects
        .filter(usuario=usuario, estado='pendiente')
        .values_list('id', flat=True)
    )

    response = HttpResponse(content_type='application/pdf')
    filename = f"reporte_{usuario.rut or usuario.id}.pdf"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    doc = SimpleDocTemplate(
        response,
        pagesize=letter,
        leftMargin=50,
        rightMargin=50,
        topMargin=50,
        bottomMargin=40,
    )

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="TituloGrande", fontSize=14, leading=18, spaceAfter=10, fontName="Helvetica-Bold"))
    styles.add(ParagraphStyle(name="NormalPeque", fontSize=10, leading=13))

    elements = []

    logo_path = finders.find('img/logo_salesianos.png')
    logo_obj = None
    if logo_path:
        try:
            logo_obj = Image(logo_path, width=50, height=50)
        except Exception:
            logo_obj = None

    titulo = [
        Paragraph("Reporte de Préstamos - Sistema de Pañol", styles["TituloGrande"]),
        Paragraph("Salesianos Concepción", styles["NormalPeque"]),
    ]

    if logo_obj:
        header_table = Table([[logo_obj, titulo]], colWidths=[60, 430])
    else:
        header_table = Table([[titulo]], colWidths=[490])

    header_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    elements.append(header_table)
    elements.append(Spacer(1, 12))

    elements.append(Paragraph(f"<b>Nombre:</b> {usuario.nombre}", styles["NormalPeque"]))
    elements.append(Paragraph(f"<b>RUT:</b> {usuario.rut}", styles["NormalPeque"]))

    if usuario.curso:
        elements.append(Paragraph(f"<b>Curso:</b> {usuario.curso}", styles["NormalPeque"]))
    if usuario.especialidad:
        elements.append(Paragraph(f"<b>Especialidad:</b> {usuario.especialidad}", styles["NormalPeque"]))

    elements.append(Spacer(1, 12))
    elements.append(Paragraph("Préstamos (pendientes resaltados):", styles["NormalPeque"]))
    elements.append(Spacer(1, 8))

    if not prestamos:
        elements.append(Paragraph("No registra préstamos.", styles["NormalPeque"]))
    else:
        table_data = [[
            Paragraph("<b>Fecha</b>", styles["NormalPeque"]),
            Paragraph("<b>Ítem</b>", styles["NormalPeque"]),
            Paragraph("<b>Cant.</b>", styles["NormalPeque"]),
            Paragraph("<b>Estado</b>", styles["NormalPeque"]),
        ]]

        for pr in prestamos:
            fecha_local = timezone.localtime(pr.fecha_prestamo)
            fecha_str = fecha_local.strftime("%d-%m-%Y %H:%M")

            descripcion = f"{pr.item.nombre}"
            if getattr(pr, "observacion_devolucion", None):
                descripcion += f"<br/><font size='8'>Obs. devolución: {pr.observacion_devolucion}</font>"

            table_data.append([
                Paragraph(fecha_str, styles["NormalPeque"]),
                Paragraph(descripcion, styles["NormalPeque"]),
                Paragraph(str(pr.cantidad), styles["NormalPeque"]),
                Paragraph(pr.estado.capitalize(), styles["NormalPeque"]),
            ])

        tabla = Table(table_data, colWidths=[110, 260, 50, 70], repeatRows=1)

        style_commands = [
            ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#003f7d")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("ALIGN", (0, 0), (-1, 0), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]

        row_index = 1
        for pr in prestamos:
            if pr.id in prestamos_pendientes_ids:
                style_commands.append(("BACKGROUND", (0, row_index), (-1, row_index), colors.yellow))
                style_commands.append(("FONTNAME", (0, row_index), (-1, row_index), "Helvetica-Bold"))
            row_index += 1

        tabla.setStyle(TableStyle(style_commands))
        elements.append(tabla)

    doc.build(elements)
    return response


# =========================================================
# DASHBOARD (ADMIN O PROF LECTURA)
# =========================================================
@login_required
@user_passes_test(puede_ver_portal_profesores)
def dashboard(request):
    prestamos_por_dia_qs = (
        Prestamo.objects
        .values('fecha_prestamo__date')
        .annotate(total=Count('id'))
        .order_by('fecha_prestamo__date')
    )

    fechas = [
        row['fecha_prestamo__date'].strftime('%d-%m')
        for row in prestamos_por_dia_qs
        if row['fecha_prestamo__date'] is not None
    ]
    prestamos_por_dia = [row['total'] for row in prestamos_por_dia_qs]

    prestamos_pendientes = Prestamo.objects.filter(estado='pendiente').count()
    herramientas_distintas = Prestamo.objects.values('item').distinct().count()

    top_items_qs = (
        Prestamo.objects
        .values('item__nombre')
        .annotate(total=Count('id'))
        .order_by('-total')[:8]
    )

    labels_top_items = [row['item__nombre'] for row in top_items_qs]
    data_top_items = [row['total'] for row in top_items_qs]

    cursos_qs = (
        Prestamo.objects
        .exclude(usuario__curso__isnull=True)
        .exclude(usuario__curso__exact='')
        .values('usuario__curso', 'item__nombre')
        .annotate(total=Count('id'))
    )

    cursos_dict = {}
    items_set = set()

    for row in cursos_qs:
        curso = row['usuario__curso']
        item = row['item__nombre']
        total = row['total']
        items_set.add(item)
        cursos_dict.setdefault(curso, {})[item] = total

    items_globales = sorted(items_set)
    cursos_labels = sorted(cursos_dict.keys())

    datasets_por_curso = []
    for curso in cursos_labels:
        data_row = [cursos_dict[curso].get(item, 0) for item in items_globales]
        datasets_por_curso.append({"label": curso, "data": data_row})

    context = {
        "fechas_json": json.dumps(fechas),
        "prestamos_por_dia_json": json.dumps(prestamos_por_dia),
        "labels_top_items_json": json.dumps(labels_top_items),
        "data_top_items_json": json.dumps(data_top_items),
        "cursos_labels_json": json.dumps(cursos_labels),
        "datasets_por_curso_json": json.dumps(datasets_por_curso),
        "items_globales_json": json.dumps(items_globales),
        "prestamos_pendientes": prestamos_pendientes,
        "herramientas_distintas": herramientas_distintas,
        "ahora_servidor": timezone.now(),
    }
    return render(request, "dashboard.html", context)


# =========================================================
# API AUTOCOMPLETE (ADMIN + PROF LECTURA)
# =========================================================
@login_required
@user_passes_test(puede_ver_portal_profesores)
def buscar_items_api(request):
    q = request.GET.get('q', '').strip()
    resultados = []

    if q:
        items = (
            Item.objects.filter(
                models.Q(nombre__icontains=q) |
                models.Q(codigo_interno__icontains=q)
            )
            .order_by('nombre')[:15]
        )

        for item in items:
            resultados.append({
                'id': item.id,
                'nombre': item.nombre,
                'codigo_interno': item.codigo_interno,
                'tipo': item.tipo,
                'stock_actual': item.stock_actual,
                'ubicacion': item.ubicacion or '',
            })

    return JsonResponse({'results': resultados})


# =========================================================
# CREAR PROFESOR (SOLO ADMIN)
# =========================================================
@login_required
@user_passes_test(es_admin_panol)
def crear_profesor(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()
        email = request.POST.get('email', '').strip()

        if not username or not password:
            messages.error(request, 'Usuario y contraseña son obligatorios.')
        elif User.objects.filter(username=username).exists():
            messages.error(request, 'Ya existe un usuario con ese nombre.')
        else:
            user = User.objects.create_user(username=username, email=email, password=password)
            grupo_prof, _ = Group.objects.get_or_create(name='profesor_lectura')
            user.groups.add(grupo_prof)
            messages.success(request, 'Profesor creado correctamente.')
            return redirect("panol_home")

    return render(request, 'crear_profesor.html')


# =========================================================
# DASHBOARD SOLICITUDES (ADMIN)
# =========================================================
@login_required
@user_passes_test(es_admin_panol)
def dashboard_solicitudes(request):
    if request.method == "POST":
        solicitud_id = request.POST.get("solicitud_id")
        nuevo_estado = request.POST.get("nuevo_estado")
        comentario = request.POST.get("comentario", "").strip()

        solicitud = get_object_or_404(SolicitudPanol, id=solicitud_id)

        estados_validos = {code for code, _ in SolicitudPanol.ESTADO_CHOICES}
        if nuevo_estado in estados_validos:
            solicitud.estado = nuevo_estado

        if comentario:
            marca_tiempo = timezone.now().strftime("%d-%m-%Y %H:%M")
            texto = f"[{marca_tiempo}] {comentario}"
            if solicitud.comentarios:
                solicitud.comentarios += "\n" + texto
            else:
                solicitud.comentarios = texto

        solicitud.save()
        return redirect("dashboard_solicitudes")

    filtro_estado = request.GET.get("estado", "").strip()

    solicitudes = (
        SolicitudPanol.objects
        .select_related("profesor")
        .prefetch_related("items__item")
        .annotate(total_items=Count("items"))
        .order_by("-creada_en")
    )

    if filtro_estado:
        solicitudes = solicitudes.filter(estado=filtro_estado)

    context = {
        "solicitudes": solicitudes,
        "filtro_estado": filtro_estado,
        "estados": SolicitudPanol.ESTADO_CHOICES,
    }
    return render(request, "dashboard_solicitudes.html", context)


# =========================================================
# PORTAL PROFESORES (LECTURA)
# =========================================================
@login_required
@user_passes_test(puede_ver_portal_profesores)
def portal_profesor_items(request):
    buscar = request.GET.get("buscar", "").strip()
    items = Item.objects.all().order_by("nombre")

    if buscar:
        items = items.filter(
            Q(nombre__icontains=buscar) |
            Q(codigo_interno__icontains=buscar)
        )

    context = {
        "items": items,
        "buscar": buscar,
        "usuario": request.user,
    }
    return render(request, "portal_profesor_items.html", context)


# =========================================================
# VISTAS ANTIGUAS (ADMIN) - por si las sigues usando
# =========================================================
@login_required
@user_passes_test(es_admin_panol)
def profesor_seleccionar(request):
    profesores = Usuario.objects.filter(tipo='profesor', activo=True).order_by('nombre')
    return render(request, "profesor_seleccionar.html", {"profesores": profesores})


@login_required
@user_passes_test(es_admin_panol)
def profesor_crear_solicitud(request, profesor_id):
    profesor = get_object_or_404(Usuario, id=profesor_id, tipo='profesor')

    mensaje_error = ""
    mensaje_exito = ""

    if request.method == "POST":
        curso_destino = request.POST.get("curso_destino", "").strip()
        fecha_uso_str = request.POST.get("fecha_uso", "").strip()

        items_ids = request.POST.getlist("items_ids[]")
        items_cantidades = request.POST.getlist("items_cantidades[]")

        if not curso_destino:
            mensaje_error = "Debes indicar el curso que recibirá los materiales."
        elif not fecha_uso_str:
            mensaje_error = "Debes indicar la fecha de la clase."
        else:
            fecha_uso = parse_date(fecha_uso_str)
            if not fecha_uso:
                mensaje_error = "La fecha de uso no es válida."

        items_finales = []
        for raw_id, raw_cant in zip(items_ids, items_cantidades):
            if not raw_id:
                continue
            try:
                item = Item.objects.get(id=int(raw_id))
            except (Item.DoesNotExist, ValueError):
                continue

            try:
                cant = int(raw_cant)
            except (TypeError, ValueError):
                cant = 1

            if cant < 1:
                continue
            items_finales.append((item, cant))

        if not mensaje_error and not items_finales:
            mensaje_error = "Debes agregar al menos un ítem con cantidad."

        if not mensaje_error:
            solicitud = SolicitudPanol.objects.create(
                profesor=profesor,
                curso=curso_destino,
                fecha_clase=fecha_uso,
            )

            for item, cant in items_finales:
                SolicitudItem.objects.create(solicitud=solicitud, item=item, cantidad=cant)

            mensaje_exito = "Solicitud enviada correctamente."

    context = {"profesor": profesor, "mensaje_error": mensaje_error, "mensaje_exito": mensaje_exito}
    return render(request, "profesor_crear_solicitud.html", context)


@login_required
@user_passes_test(es_admin_panol)
def profesor_mis_solicitudes(request, profesor_id):
    profesor = get_object_or_404(Usuario, id=profesor_id, tipo='profesor')
    solicitudes = (
        SolicitudPanol.objects
        .filter(profesor=profesor)
        .prefetch_related("items__item")
        .order_by("-creada_en")
    )
    return render(request, "profesor_mis_solicitudes.html", {"profesor": profesor, "solicitudes": solicitudes})


# =========================================================
# LOGOUT
# =========================================================
@login_required
def logout_view(request):
    logout(request)
    return redirect('login')
