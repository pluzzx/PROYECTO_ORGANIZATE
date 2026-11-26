from datetime import timedelta
from freezegun import freeze_time

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


from .models import MINUTOS_EXPIRACION_TOKEN, PasswordResetToken
from .views import validar_contrasena_basica

CORREO = "usuario@gmail.com"
CLAVE = "Abcd1234"


def mensajes(response):
    """Textos de los mensajes (django.contrib.messages) de la respuesta."""
    return [str(m) for m in response.context["messages"]]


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
    def registrar(self):
        return self.client.post(reverse("inicio"), {
            "accion": "registro",
            "nombre": "Usuario Prueba",
            "correo": CORREO,
            "clave": CLAVE,
        }, follow=True)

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



class InicioSesionTests(TestCase):
    def test_cp10_credenciales_incorrectas_mensaje_generico(self):
        """CA-02.3: mensaje genérico sin revelar cuál dato falló."""
        User.objects.create_user(username=CORREO, email=CORREO, first_name="Usuario", password=CLAVE)
        url = reverse("inicio")

        clave_mala = self.client.post(url, {"accion": "login", "correo": CORREO, "clave": "Abcd1235"}, follow=True)
        correo_inexistente = self.client.post(
            url, {"accion": "login", "correo": "noexiste@gmail.com", "clave": CLAVE}, follow=True
        )

        self.assertEqual(mensajes(clave_mala), ["Correo o contraseña incorrectos"])
        self.assertEqual(mensajes(clave_mala), mensajes(correo_inexistente))  # mismo mensaje en ambos casos
        self.assertNotIn("_auth_user_id", self.client.session)               # no se inició sesión


class ExpiracionDelEnlaceTests(TestCase):
    def test_cp17_enlace_expira_despues_de_30_minutos(self):
        """CA-03.4 (límite): vigente a los 29 min 59 s; expirado a los 30 min 1 s."""
        usuario = User.objects.create_user(username=CORREO, email=CORREO, password=CLAVE)

        with freeze_time("2026-11-05 10:00:00") as reloj:
            _, token = PasswordResetToken.generar(usuario)
            url = reverse("restablecer_contrasena", args=[token])

            reloj.tick(timedelta(minutes=MINUTOS_EXPIRACION_TOKEN, seconds=-1))   # 29:59
            self.assertFalse(self.client.get(url).context["enlace_invalido"])

            reloj.tick(timedelta(seconds=2))                                       # 30:01
            self.assertTrue(self.client.get(url).context["enlace_invalido"])