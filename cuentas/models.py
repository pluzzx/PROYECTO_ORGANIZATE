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


# ---------------------------------------------------------------------------
# Diseño Organízate: perfil, grupos, contactos, mensajes y avisos leídos
# ---------------------------------------------------------------------------
class PerfilUsuario(models.Model):
    MODOS_VISUALES = [
        ('original', 'Original'),
        ('protanopia', 'Protanopia'),
        ('deuteranopia', 'Deuteranopia'),
        ('tritanopia', 'Tritanopia'),
        ('alto_contraste', 'Alto contraste'),
    ]
    ZONAS = [
        ('America/Bogota', 'Bogotá (GMT-5)'),
        ('America/Mexico_City', 'Ciudad de México (GMT-6)'),
        ('America/Lima', 'Lima (GMT-5)'),
        ('America/Santiago', 'Santiago (GMT-3)'),
        ('America/Argentina/Buenos_Aires', 'Buenos Aires (GMT-3)'),
        ('Europe/Madrid', 'Madrid (GMT+1)'),
    ]

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                   related_name='perfil')
    apellidos = models.CharField(max_length=100, blank=True)
    fecha_nacimiento = models.DateField(null=True, blank=True)
    telefono = models.CharField(max_length=30, blank=True)
    ocupacion = models.CharField(max_length=100, blank=True)
    zona_horaria = models.CharField(max_length=40, choices=ZONAS, default='America/Bogota')
    recordatorios = models.BooleanField(default=True)
    perfil_visible = models.BooleanField(default=True)
    modo_visual = models.CharField(max_length=20, choices=MODOS_VISUALES, default='original')

    def __str__(self):
        return f'Perfil de {self.usuario}'

    def porcentaje_completo(self):
        u = self.usuario
        campos = [u.first_name, self.apellidos, self.fecha_nacimiento, u.email,
                  u.username, self.telefono, self.ocupacion]
        return round(100 * sum(1 for c in campos if c) / len(campos))


class Grupo(models.Model):
    nombre = models.CharField(max_length=60)
    creador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='grupos_creados')
    miembros = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='grupos', blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nombre


class Contacto(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='contactos')
    contacto = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name='+')

    class Meta:
        unique_together = ('usuario', 'contacto')

    def __str__(self):
        return f'{self.usuario} → {self.contacto}'


class Mensaje(models.Model):
    """Mensaje directo (destinatario) o de grupo (grupo)."""
    remitente = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name='mensajes_enviados')
    destinatario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                     null=True, blank=True, related_name='mensajes_recibidos')
    grupo = models.ForeignKey(Grupo, on_delete=models.CASCADE, null=True, blank=True,
                              related_name='mensajes')
    texto = models.CharField(max_length=500)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['creado', 'id']

    def __str__(self):
        return self.texto[:30]


class AvisoLeido(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='avisos_leidos')
    clave = models.CharField(max_length=60)

    class Meta:
        unique_together = ('usuario', 'clave')
