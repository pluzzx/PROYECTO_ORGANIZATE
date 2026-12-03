from datetime import timedelta

from django import forms
from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time

from .forms import TareaForm
from .models import MINUTOS_EXPIRACION_TOKEN, PasswordResetToken, Tarea, hash_token
from .views import MENSAJE_RECUPERACION_GENERICO, validar_contrasena_basica

CORREO = "usuario@gmail.com"
OTRO_CORREO = "otro@gmail.com"
CLAVE = "Abcd1234"
CLAVE_NUEVA = "Nueva1234"


# ------------------------------------------------------------------ utilidades
def mensajes(response):
    """Textos de los mensajes (django.contrib.messages) de la respuesta."""
    return [str(m) for m in response.context["messages"]]


def crear_usuario(correo=CORREO, nombre="Usuario", **extra):
    return User.objects.create_user(
        username=correo, email=correo, first_name=nombre, password=CLAVE, **extra)


def crear_tarea(usuario, nombre="Tarea", estado="pendiente", inicio=None, fin=None):
    hoy = timezone.localdate()
    return Tarea.objects.create(
        usuario=usuario,
        nombre=nombre,
        estado=estado,
        fecha_inicio=inicio or hoy,
        fecha_fin=fin or hoy + timedelta(days=1),
    )


def datos_tarea(**cambios):
    hoy = timezone.localdate()
    datos = {
        "nombre": "Entregar parcial",
        "descripcion": "Repasar JOIN",
        "fecha_inicio": hoy.isoformat(),
        "fecha_fin": (hoy + timedelta(days=2)).isoformat(),
        "estado": "pendiente",
    }
    datos.update(cambios)
    return datos


# ------------------------------------------------------------ registro e inicio
class ReglasDeContrasenaTests(TestCase):
    def test_cp04_reglas_de_contrasena(self):
        """CA-01.4: mínimo 8 caracteres, una mayúscula, una minúscula y un número."""
        casos = [
            ("Abcd1234", True),    # cumple todo
            ("Abcd123", False),    # límite: 7 caracteres
            ("abcd1234", False),   # sin mayúscula
            ("ABCD1234", False),   # sin minúscula
            ("Abcdefgh", False),   # sin número
        ]
        for clave, esperado in casos:
            with self.subTest(clave=clave):
                self.assertIs(validar_contrasena_basica(clave), esperado)


class RegistroTests(TestCase):
    def registrar(self, correo=CORREO, clave=CLAVE):
        return self.client.post(reverse("inicio"), {
            "accion": "registro",
            "nombre": "Usuario Prueba",
            "correo": correo,
            "clave": clave,
        }, follow=True)

    def test_inicio_get_muestra_la_pagina(self):
        self.assertEqual(self.client.get(reverse("inicio")).status_code, 200)

    def test_cp06_datos_validos_crean_usuario_y_muestran_confirmacion(self):
        """CA-01.6: se crea el usuario y se presenta un mensaje de confirmación."""
        response = self.registrar()
        usuario = User.objects.get(username=CORREO)
        self.assertEqual(usuario.first_name, "Usuario Prueba")
        self.assertIn("Cuenta creada correctamente", mensajes(response))

    def test_cp07_contrasena_se_almacena_con_hash(self):
        """CA-01.7: hashing seguro, nunca texto plano."""
        self.registrar()
        usuario = User.objects.get(username=CORREO)
        self.assertNotEqual(usuario.password, CLAVE)
        self.assertNotIn(CLAVE, usuario.password)
        self.assertTrue(usuario.password.startswith(("pbkdf2_", "argon2", "bcrypt", "scrypt")))
        self.assertTrue(usuario.check_password(CLAVE))

    def test_contrasena_debil_no_crea_usuario(self):
        response = self.registrar(clave="abc")
        self.assertFalse(User.objects.filter(username=CORREO).exists())
        self.assertTrue(any("mínimo 8 caracteres" in m for m in mensajes(response)))

    def test_correo_duplicado_se_rechaza(self):
        crear_usuario()
        response = self.registrar()
        self.assertEqual(User.objects.filter(username=CORREO).count(), 1)
        self.assertIn("El correo ya está registrado", mensajes(response))


class InicioSesionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = crear_usuario()

    def login(self, correo=CORREO, clave=CLAVE):
        return self.client.post(
            reverse("inicio"), {"accion": "login", "correo": correo, "clave": clave}, follow=True)

    def test_login_correcto_redirige_al_area_privada(self):
        response = self.login()
        self.assertRedirects(response, reverse("privada"))
        self.assertIn("_auth_user_id", self.client.session)
        self.assertIn("Bienvenido Usuario", mensajes(response))

    def test_cp10_credenciales_incorrectas_mensaje_generico(self):
        """CA-02.3: mensaje genérico sin revelar cuál dato falló."""
        clave_mala = self.login(clave="Abcd1235")
        correo_inexistente = self.login(correo="noexiste@gmail.com")

        self.assertEqual(mensajes(clave_mala), ["Correo o contraseña incorrectos"])
        self.assertEqual(mensajes(clave_mala), mensajes(correo_inexistente))
        self.assertNotIn("_auth_user_id", self.client.session)


class AreaPrivadaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = crear_usuario()

    def test_privada_requiere_sesion(self):
        response = self.client.get(reverse("privada"))
        self.assertRedirects(response, f"{reverse('inicio')}?next={reverse('privada')}")

    def test_privada_con_sesion(self):
        self.client.force_login(self.usuario)
        response = self.client.get(reverse("privada"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Bienvenido, Usuario")

    def test_cerrar_sesion_por_post(self):
        self.client.force_login(self.usuario)
        response = self.client.post(reverse("cerrar_sesion"), follow=True)
        self.assertRedirects(response, reverse("inicio"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertIn("Sesión cerrada correctamente", mensajes(response))

    def test_cerrar_sesion_solo_acepta_post(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse("cerrar_sesion")).status_code, 405)


# ----------------------------------------------------------------- recuperación
class SolicitarRecuperacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = crear_usuario()

    def solicitar(self, correo):
        return self.client.post(
            reverse("solicitar_recuperacion"), {"correo": correo}, follow=True)

    def test_get_muestra_el_formulario(self):
        self.assertEqual(self.client.get(reverse("solicitar_recuperacion")).status_code, 200)

    def test_correo_registrado_envia_enlace_y_crea_token(self):
        response = self.solicitar(CORREO)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [CORREO])
        self.assertIn("/restablecer/", mail.outbox[0].body)
        self.assertEqual(PasswordResetToken.objects.filter(usuario=self.usuario).count(), 1)
        self.assertEqual(mensajes(response), [MENSAJE_RECUPERACION_GENERICO])

    def test_correo_inexistente_responde_igual_y_no_envia(self):
        """CA-03.2: misma respuesta exista o no la cuenta."""
        existente = self.solicitar(CORREO)
        mail.outbox.clear()
        inexistente = self.solicitar("noexiste@gmail.com")
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(mensajes(existente), mensajes(inexistente))

    def test_correo_vacio_responde_generico_sin_enviar(self):
        response = self.solicitar("   ")
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(mensajes(response), [MENSAJE_RECUPERACION_GENERICO])

    def test_usuario_inactivo_no_recibe_correo(self):
        crear_usuario(OTRO_CORREO, is_active=False)
        self.solicitar(OTRO_CORREO)
        self.assertEqual(len(mail.outbox), 0)


class RestablecerContrasenaTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario()
        _, self.token = PasswordResetToken.generar(self.usuario)
        self.url = reverse("restablecer_contrasena", args=[self.token])

    def enviar(self, clave=CLAVE_NUEVA, clave2=None, url=None):
        return self.client.post(
            url or self.url, {"clave": clave, "clave2": clave2 or clave}, follow=True)

    def test_get_con_token_vigente_muestra_formulario(self):
        response = self.client.get(self.url)
        self.assertFalse(response.context["enlace_invalido"])

    def test_get_con_token_invalido(self):
        url = reverse("restablecer_contrasena", args=["token-falso"])
        self.assertTrue(self.client.get(url).context["enlace_invalido"])

    def test_post_con_token_invalido(self):
        url = reverse("restablecer_contrasena", args=["token-falso"])
        self.assertTrue(self.enviar(url=url).context["enlace_invalido"])

    def test_post_valido_cambia_la_contrasena(self):
        response = self.enviar()
        self.assertRedirects(response, reverse("inicio"))
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(CLAVE_NUEVA))
        self.assertFalse(self.usuario.check_password(CLAVE))
        self.assertTrue(any("restablecida correctamente" in m for m in mensajes(response)))

    def test_el_token_solo_se_usa_una_vez(self):
        self.enviar()
        self.assertTrue(self.client.get(self.url).context["enlace_invalido"])

    def test_contrasenas_que_no_coinciden(self):
        response = self.enviar(clave2="Otra12345")
        self.assertIn("Las contraseñas no coinciden", mensajes(response))
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(CLAVE))

    def test_contrasena_debil_se_rechaza(self):
        response = self.enviar(clave="abc")
        self.assertTrue(any("mínimo 8 caracteres" in m for m in mensajes(response)))
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(CLAVE))


class ExpiracionDelEnlaceTests(TestCase):
    def test_cp17_enlace_expira_despues_de_30_minutos(self):
        """CA-03.4 (límite): vigente a los 29 min 59 s; expirado a los 30 min 1 s."""
        usuario = crear_usuario()

        with freeze_time("2026-11-05 10:00:00") as reloj:
            _, token = PasswordResetToken.generar(usuario)
            url = reverse("restablecer_contrasena", args=[token])

            reloj.tick(timedelta(minutes=MINUTOS_EXPIRACION_TOKEN, seconds=-1))   # 29:59
            self.assertFalse(self.client.get(url).context["enlace_invalido"])

            reloj.tick(timedelta(seconds=2))                                       # 30:01
            self.assertTrue(self.client.get(url).context["enlace_invalido"])


# ----------------------------------------------------------------------- modelos
class PasswordResetTokenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = crear_usuario()

    def test_str_incluye_usuario(self):
        obj, _ = PasswordResetToken.generar(self.usuario)
        self.assertIn(CORREO, str(obj))

    def test_en_la_bd_solo_se_guarda_el_hash(self):
        obj, token = PasswordResetToken.generar(self.usuario)
        self.assertNotEqual(obj.token_hash, token)
        self.assertEqual(obj.token_hash, hash_token(token))

    def test_generar_invalida_los_tokens_pendientes(self):
        anterior, token_anterior = PasswordResetToken.generar(self.usuario)
        _, token_nuevo = PasswordResetToken.generar(self.usuario)
        self.assertIsNone(PasswordResetToken.buscar_vigente(token_anterior))
        self.assertIsNotNone(PasswordResetToken.buscar_vigente(token_nuevo))
        anterior.refresh_from_db()
        self.assertIsNotNone(anterior.usado_en)

    def test_buscar_vigente_inexistente_devuelve_none(self):
        self.assertIsNone(PasswordResetToken.buscar_vigente("no-existe"))

    def test_buscar_vigente_con_bloqueo(self):
        _, token = PasswordResetToken.generar(self.usuario)
        self.assertIsNotNone(PasswordResetToken.buscar_vigente(token, bloquear=True))

    def test_invalidar_marca_el_token_como_usado(self):
        obj, token = PasswordResetToken.generar(self.usuario)
        self.assertTrue(obj.esta_vigente())
        obj.invalidar()
        self.assertFalse(obj.esta_vigente())
        self.assertIsNone(PasswordResetToken.buscar_vigente(token))


