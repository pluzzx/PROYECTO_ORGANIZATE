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
from .models import Tarea

from .models import PasswordResetToken, MINUTOS_EXPIRACION_TOKEN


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
    return render(request, 'privada.html')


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

    return render(request, 'calendario.html', {
        'semanas': semanas,
        'primer_dia': primer_dia,
        'anterior': primer_dia - timedelta(days=1),
        'siguiente': ultimo_dia + timedelta(days=1),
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
