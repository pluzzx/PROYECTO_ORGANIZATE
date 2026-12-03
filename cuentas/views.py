from django.shortcuts import render, redirect
from django.contrib.auth.models import User
from django.contrib import messages
from django.http import JsonResponse
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
import calendar
from datetime import date, timedelta
from django.shortcuts import get_object_or_404
from django.utils import timezone
from .forms import TareaForm
from django.db.models import Q
from .models import (AvisoLeido, Contacto, Grupo, Mensaje, PerfilUsuario, Tarea)

from .models import PasswordResetToken, MINUTOS_EXPIRACION_TOKEN


def _colorear(tarea, hoy):
    """Cuanto más cerca la fecha de fin, más intenso el color (igual que en el Figma)."""
    distancia = max(0, (tarea.fecha_fin - hoy).days)
    tarea.fuerza = round(max(0.2, 1 - min(distancia, 30) / 37.5) * 100)
    tarea.texto_claro = distancia <= 12 and tarea.estado != 'completada'
    if tarea.estado == 'completada':
        tarea.fuerza = 25
    return tarea


def _perfil(usuario):
    return PerfilUsuario.objects.get_or_create(usuario=usuario)[0]


def validar_contrasena_basica(contrasena):
    if len(contrasena) < 8:
        return False

    tiene_mayuscula = any(c.isupper() for c in contrasena)
    tiene_minuscula = any(c.islower() for c in contrasena)
    tiene_numero = any(c.isdigit() for c in contrasena)

    return tiene_mayuscula and tiene_minuscula and tiene_numero


def inicio(request):
    if request.method == 'POST':
        accion = request.POST.get('accion')
        if accion == 'registro':
            nombre = request.POST['nombre']
            correo = request.POST['correo']
            clave = request.POST['clave']
            if not validar_contrasena_basica(clave):
                messages.error(request, 'La contraseña debe tener mínimo 8 caracteres, una mayúscula, una minúscula y un número')
            elif User.objects.filter(username=correo).exists():
                messages.error(request, 'El correo ya está registrado')
            else:
                User.objects.create_user(username=correo, email=correo,
                                         first_name=nombre, password=clave)
                messages.success(request, 'Cuenta creada correctamente')
        elif accion == 'login':
            user = authenticate(request,
                                username=request.POST['correo'],
                                password=request.POST['clave'])
            if user:
                login(request, user)
                messages.success(request, f'Bienvenido {user.first_name}')
                return redirect('privada')
            else:
                messages.error(request, 'Correo o contraseña incorrectos')
        return redirect('inicio')
    return render(request, 'inicio.html')


@never_cache
@login_required
def privada(request):
    """Inicio: resumen semanal (lunes a domingo) y próximos eventos."""
    hoy = timezone.localdate()
    lunes = hoy - timedelta(days=hoy.weekday())
    tareas = list(Tarea.objects.filter(usuario=request.user,
                                       fecha_inicio__lte=lunes + timedelta(days=6),
                                       fecha_fin__gte=lunes))
    nombres = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']
    dias = []
    for i in range(7):
        d = lunes + timedelta(days=i)
        dias.append({
            'nombre': nombres[i],
            'fecha': d,
            'es_hoy': d == hoy,
            'tareas': [t for t in tareas if t.fecha_inicio <= d <= t.fecha_fin],
        })
    proximos = list(Tarea.objects.filter(usuario=request.user, fecha_fin__gte=hoy)
                    .exclude(estado='completada').order_by('fecha_fin')[:5])
    return render(request, 'privada.html', {'dias': dias, 'proximos': proximos, 'hoy': hoy})


@require_POST
def cerrar_sesion(request):
    logout(request) 
    messages.success(request, 'Sesión cerrada correctamente')
    return redirect('inicio') 



MENSAJE_RECUPERACION_GENERICO = (
    'Si el correo está registrado, recibirás un enlace para restablecer tu contraseña. '
    f'El enlace expira en {MINUTOS_EXPIRACION_TOKEN} minutos.'
)


def solicitar_recuperacion(request):
    """CA-03.1, CA-03.2, CA-03.3"""
    if request.method == 'POST':
        correo = request.POST.get('correo', '').strip()
        if correo:
            usuario = User.objects.filter(
                email__iexact=correo, is_active=True
            ).first()
            if usuario:
                _, token = PasswordResetToken.generar(usuario)
                enlace = request.build_absolute_uri(
                    reverse('restablecer_contrasena', args=[token])
                )
                cuerpo = render_to_string('correo_recuperacion.txt', {
                    'usuario': usuario,
                    'enlace': enlace,
                    'minutos': MINUTOS_EXPIRACION_TOKEN,
                })
                send_mail(
                    'Restablecer tu contraseña',
                    cuerpo,
                    None,                  # usa DEFAULT_FROM_EMAIL
                    [usuario.email],
                    fail_silently=True,    # un fallo de envío no debe revelar si la cuenta existe
                )
        # Mismo mensaje y misma respuesta exista o no la cuenta (CA-03.2)
        messages.success(request, MENSAJE_RECUPERACION_GENERICO)
        return redirect('solicitar_recuperacion')
    return render(request, 'recuperar.html')


def restablecer_contrasena(request, token):
    """CA-03.4, CA-03.5, CA-03.6, CA-03.7"""
    if request.method == 'POST':
        clave = request.POST.get('clave', '')
        clave2 = request.POST.get('clave2', '')

        with transaction.atomic():
            # select_for_update evita que dos peticiones simultáneas usen el mismo token
            token_obj = PasswordResetToken.buscar_vigente(token, bloquear=True)
            if token_obj is None:
                return render(request, 'restablecer.html', {'enlace_invalido': True})

            if clave != clave2:
                messages.error(request, 'Las contraseñas no coinciden')
            elif not validar_contrasena_basica(clave):
                messages.error(request, 'La contraseña debe tener mínimo 8 caracteres, '
                                        'una mayúscula, una minúscula y un número')
            else:
                usuario = token_obj.usuario
                usuario.set_password(clave)   # nuevo hash; la anterior deja de funcionar
                usuario.save(update_fields=['password'])
                token_obj.invalidar()         # un solo uso
                messages.success(request, 'Contraseña restablecida correctamente. '
                                          'Ya puedes iniciar sesión.')
                return redirect('inicio')
        return render(request, 'restablecer.html', {'enlace_invalido': False})

    if PasswordResetToken.buscar_vigente(token) is None:
        return render(request, 'restablecer.html', {'enlace_invalido': True})
    return render(request, 'restablecer.html', {'enlace_invalido': False})

@login_required
def tareas_lista(request):
    tareas = Tarea.objects.filter(usuario=request.user).order_by('fecha_inicio')
    return render(request, 'tareas_lista.html', {'tareas': tareas})


@login_required
def tarea_crear(request):
    if request.method == 'POST':
        form = TareaForm(request.POST)
        if form.is_valid():
            tarea = form.save(commit=False)
            tarea.usuario = request.user
            tarea.save()
            messages.success(request, 'Tarea creada correctamente')
            return redirect('tareas_lista')
    else:
        form = TareaForm()
    return render(request, 'tarea_form.html', {'form': form, 'titulo': 'Nueva tarea'})


@login_required
def tarea_detalle(request, pk):
    tarea = get_object_or_404(Tarea, pk=pk, usuario=request.user)
    return render(request, 'tarea_detalle.html', {'tarea': tarea})


@login_required
def tarea_editar(request, pk):
    tarea = get_object_or_404(Tarea, pk=pk, usuario=request.user)
    if request.method == 'POST':
        form = TareaForm(request.POST, instance=tarea)
        if form.is_valid():
            form.save()
            messages.success(request, 'Tarea actualizada correctamente')
            return redirect('tareas_lista')
    else:
        form = TareaForm(instance=tarea)
    return render(request, 'tarea_form.html', {'form': form, 'titulo': 'Editar tarea'})


@login_required
def tarea_eliminar(request, pk):
    tarea = get_object_or_404(Tarea, pk=pk, usuario=request.user)
    if request.method == 'POST':               # solo borra tras confirmar (CA-07)
        tarea.delete()
        messages.success(request, 'Tarea eliminada correctamente')
        return redirect('tareas_lista')
    return render(request, 'tarea_confirmar_eliminar.html', {'tarea': tarea})


@login_required
def calendario(request):
    hoy = timezone.localdate()
    try:
        anio = int(request.GET.get('anio', hoy.year))
        mes = int(request.GET.get('mes', hoy.month))
        primer_dia = date(anio, mes, 1)
    except ValueError:                         # mes o año inválido en la URL
        primer_dia = date(hoy.year, hoy.month, 1)
    anio, mes = primer_dia.year, primer_dia.month
    ultimo_dia = date(anio, mes, calendar.monthrange(anio, mes)[1])

    # tareas cuyo rango se cruza con el mes (CA-03)
    tareas = list(Tarea.objects.filter(usuario=request.user,
                                       fecha_inicio__lte=ultimo_dia,
                                       fecha_fin__gte=primer_dia))
    semanas = []
    for semana in calendar.Calendar(firstweekday=0).monthdatescalendar(anio, mes):
        semanas.append([{
            'fecha': dia,
            'del_mes': dia.month == mes,
            'tareas': [t for t in tareas if t.fecha_inicio <= dia <= t.fecha_fin],
        } for dia in semana])

    for t in tareas:
        _colorear(t, hoy)
    proximas = sorted(tareas, key=lambda t: t.fecha_fin)

    return render(request, 'calendario.html', {
        'semanas': semanas,
        'primer_dia': primer_dia,
        'anterior': primer_dia - timedelta(days=1),
        'siguiente': ultimo_dia + timedelta(days=1),
        'hoy': hoy,
        'proximas': proximas,
        'grupos': request.user.grupos.all(),
    })


@login_required
def tablero(request):
    """Tablero Kanban: una columna por estado."""
    tareas = list(Tarea.objects.filter(usuario=request.user).order_by('fecha_fin'))
    columnas = [{
        'clave': clave,
        'titulo': titulo,
        'tareas': [t for t in tareas if t.estado == clave],
    } for clave, titulo in Tarea.ESTADOS]
    return render(request, 'tablero.html', {
        'columnas': columnas,
        'hoy': timezone.localdate(),
    })


@login_required
@require_POST
def tarea_cambiar_estado(request, pk):
    """Cambia el estado de una tarea propia (lo llama el tablero al soltar una tarjeta)."""
    tarea = get_object_or_404(Tarea, pk=pk, usuario=request.user)
    estado = request.POST.get('estado')
    if estado not in dict(Tarea.ESTADOS):
        return JsonResponse({'ok': False, 'error': 'Estado inválido'}, status=400)
    tarea.estado = estado
    tarea.save(update_fields=['estado'])
    return JsonResponse({'ok': True, 'estado': estado})


# ----------------------------------------------------------------- avisos
def _construir_avisos(usuario, hoy):
    avisos = []
    for t in Tarea.objects.filter(usuario=usuario).order_by('-fecha_fin')[:20]:
        if t.estado == 'completada':
            avisos.append({'clave': f't{t.pk}-completada', 'tag': 'COMPLETADA', 'tipo': 'ok',
                           'titulo': f'Completaste "{t.nombre}"',
                           'texto': 'Buen trabajo, una tarea menos por hacer.'})
        elif t.fecha_fin < hoy:
            avisos.append({'clave': f't{t.pk}-vencida', 'tag': 'PENDIENTE', 'tipo': 'alerta',
                           'titulo': f'"{t.nombre}" está vencida',
                           'texto': f'Venció el {t.fecha_fin:%d/%m/%Y}. Revísala o muévela en el tablero.'})
        elif (t.fecha_fin - hoy).days <= 3:
            avisos.append({'clave': f't{t.pk}-pronto', 'tag': 'PENDIENTE', 'tipo': 'alerta',
                           'titulo': f'"{t.nombre}" vence pronto',
                           'texto': f'Fecha de entrega: {t.fecha_fin:%d/%m/%Y}.'})
    avisos.append({'clave': 'sistema-bienvenida', 'tag': 'SISTEMA', 'tipo': 'info',
                   'titulo': 'Bienvenida a Organízate',
                   'texto': 'Aquí verás el resumen de tu actividad y tus recordatorios.'})
    avisos.append({'clave': 'novedad-accesibilidad', 'tag': 'ACTUALIZACIÓN', 'tipo': 'info',
                   'titulo': 'Nueva accesibilidad visual',
                   'texto': 'En tu perfil puedes cambiar los colores para daltonismo o alto contraste.'})
    leidos = set(AvisoLeido.objects.filter(usuario=usuario).values_list('clave', flat=True))
    for a in avisos:
        a['leido'] = a['clave'] in leidos
    return avisos


@never_cache
@login_required
def avisos(request):
    lista = _construir_avisos(request.user, timezone.localdate())
    return render(request, 'avisos.html', {
        'avisos': lista,
        'sin_leer': sum(1 for a in lista if not a['leido']),
    })


@login_required
@require_POST
def aviso_leer(request, clave):
    AvisoLeido.objects.get_or_create(usuario=request.user, clave=clave[:60])
    return redirect('avisos')


# --------------------------------------------------------------- mensajes
@never_cache
@login_required
def mensajes_vista(request):
    yo = request.user
    contactos = [c.contacto for c in yo.contactos.select_related('contacto')]
    grupos = list(yo.grupos.all())

    con = request.GET.get('con')
    gid = request.GET.get('grupo')
    activo = None          # {'tipo', 'nombre', 'obj'}
    conversacion = []
    if con and con.isdigit():
        otro = next((c for c in contactos if c.pk == int(con)), None)
        if otro:
            activo = {'tipo': 'con', 'id': otro.pk,
                      'nombre': otro.first_name or otro.username}
            conversacion = Mensaje.objects.filter(
                Q(remitente=yo, destinatario=otro) | Q(remitente=otro, destinatario=yo)
            ).select_related('remitente')
    elif gid and gid.isdigit():
        g = next((g for g in grupos if g.pk == int(gid)), None)
        if g:
            activo = {'tipo': 'grupo', 'id': g.pk, 'nombre': g.nombre}
            conversacion = g.mensajes.select_related('remitente')

    return render(request, 'mensajes.html', {
        'contactos': contactos,
        'grupos': grupos,
        'activo': activo,
        'conversacion': conversacion,
    })


@login_required
@require_POST
def mensaje_enviar(request):
    texto = request.POST.get('texto', '').strip()[:500]
    con = request.POST.get('con', '')
    gid = request.POST.get('grupo', '')
    if not texto:
        return redirect(request.META.get('HTTP_REFERER') or 'mensajes')
    if con.isdigit() and request.user.contactos.filter(contacto_id=int(con)).exists():
        Mensaje.objects.create(remitente=request.user, destinatario_id=int(con), texto=texto)
        return redirect(f"{reverse('mensajes')}?con={con}")
    if gid.isdigit() and request.user.grupos.filter(pk=int(gid)).exists():
        Mensaje.objects.create(remitente=request.user, grupo_id=int(gid), texto=texto)
        return redirect(f"{reverse('mensajes')}?grupo={gid}")
    return redirect('mensajes')


@login_required
@require_POST
def contacto_agregar(request):
    correo = request.POST.get('correo', '').strip()
    otro = User.objects.filter(username__iexact=correo, is_active=True).first() if correo else None
    if not otro:
        messages.error(request, 'No encontramos a nadie con ese correo')
    elif otro == request.user:
        messages.error(request, 'No puedes agregarte a ti mismo')
    else:
        _, creado = Contacto.objects.get_or_create(usuario=request.user, contacto=otro)
        messages.success(request, 'Contacto agregado' if creado else 'Ya tenías a este contacto')
    return redirect('mensajes')


@login_required
@require_POST
def grupo_crear(request):
    nombre = request.POST.get('nombre', '').strip()[:60]
    if not nombre:
        messages.error(request, 'Escribe un nombre para el grupo')
        return redirect(request.META.get('HTTP_REFERER') or 'mensajes')
    grupo = Grupo.objects.create(nombre=nombre, creador=request.user)
    grupo.miembros.add(request.user)
    ids = [int(i) for i in request.POST.getlist('miembros') if i.isdigit()]
    for c in request.user.contactos.filter(contacto_id__in=ids):
        grupo.miembros.add(c.contacto)
    messages.success(request, 'Grupo creado correctamente')
    return redirect(f"{reverse('mensajes')}?grupo={grupo.pk}")


# ----------------------------------------------------------------- perfil
@never_cache
@login_required
def perfil(request):
    u = request.user
    p = _perfil(u)
    if request.method == 'POST':
        u.first_name = request.POST.get('nombres', '').strip()[:150]
        u.save(update_fields=['first_name'])
        p.apellidos = request.POST.get('apellidos', '').strip()[:100]
        p.telefono = request.POST.get('telefono', '').strip()[:30]
        p.ocupacion = request.POST.get('ocupacion', '').strip()[:100]
        nacimiento = request.POST.get('fecha_nacimiento', '')
        try:
            p.fecha_nacimiento = date.fromisoformat(nacimiento) if nacimiento else None
        except ValueError:
            messages.error(request, 'La fecha de nacimiento no es válida')
        p.recordatorios = 'recordatorios' in request.POST
        p.perfil_visible = 'perfil_visible' in request.POST
        if request.POST.get('zona_horaria') in dict(PerfilUsuario.ZONAS):
            p.zona_horaria = request.POST['zona_horaria']
        if request.POST.get('modo_visual') in dict(PerfilUsuario.MODOS_VISUALES):
            p.modo_visual = request.POST['modo_visual']
        p.save()
        messages.success(request, 'Perfil actualizado correctamente')
        return redirect('perfil')

    return render(request, 'perfil.html', {
        'p': p,
        'zonas': PerfilUsuario.ZONAS,
        'modos': PerfilUsuario.MODOS_VISUALES,
        'total_tareas': Tarea.objects.filter(usuario=u).count(),
        'total_grupos': u.grupos.count(),
        'recientes': Tarea.objects.filter(usuario=u).order_by('-id')[:3],
    })
