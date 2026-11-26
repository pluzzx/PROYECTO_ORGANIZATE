import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

MINUTOS_EXPIRACION_TOKEN = 30  # CA-03.4

INACTIVITY_TIMEOUT = 60
SESSION_SAVE_EVERY_REQUEST = True


def hash_token(token_plano):
    """El token en texto plano solo viaja por el correo; en la BD se guarda su SHA-256."""
    return hashlib.sha256(token_plano.encode()).hexdigest()


class PasswordResetToken(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='tokens_recuperacion',
    )
    token_hash = models.CharField(max_length=64, unique=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    expira_en = models.DateTimeField()
    usado_en = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'Token de {self.usuario} (expira {self.expira_en:%Y-%m-%d %H:%M})'

    @classmethod
    def generar(cls, usuario):
        """Invalida los tokens pendientes del usuario y crea uno nuevo.
        Devuelve (objeto, token_plano)."""
        ahora = timezone.now()
        cls.objects.filter(usuario=usuario, usado_en__isnull=True).update(usado_en=ahora)
        token_plano = secrets.token_urlsafe(32)  # 256 bits de entropía (CSPRNG)
        obj = cls.objects.create(
            usuario=usuario,
            token_hash=hash_token(token_plano),
            expira_en=ahora + timedelta(minutes=MINUTOS_EXPIRACION_TOKEN),
        )
        return obj, token_plano

    @classmethod
    def buscar_vigente(cls, token_plano, bloquear=False):
        """Devuelve el token si existe, no se ha usado y no ha expirado; si no, None."""
        qs = cls.objects.select_related('usuario')
        if bloquear:
            qs = qs.select_for_update()
        try:
            obj = qs.get(token_hash=hash_token(token_plano))
        except cls.DoesNotExist:
            return None
        return obj if obj.esta_vigente() else None

    def esta_vigente(self):
        return self.usado_en is None and timezone.now() < self.expira_en

    def invalidar(self):
        self.usado_en = timezone.now()
        self.save(update_fields=['usado_en'])

class Tarea(models.Model):
    ESTADOS = [
        ('pendiente', 'Pendiente'),
        ('en_progreso', 'En progreso'),
        ('completada', 'Completada'),
    ]
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='tareas')
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(blank=True)   
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    estado = models.CharField(max_length=15, choices=ESTADOS, default='pendiente')

    def __str__(self):
        return self.nombre
