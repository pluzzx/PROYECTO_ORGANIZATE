from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import AvisoLeido, Contacto, Grupo, Mensaje, PerfilUsuario, Tarea

CLAVE = "Abcd1234"


def usuario(correo, nombre="Ana"):
    return User.objects.create_user(username=correo, email=correo, first_name=nombre, password=CLAVE)


class PantallasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.u = usuario("ana@gmail.com")
        hoy = timezone.localdate()
        Tarea.objects.create(usuario=cls.u, nombre="Parcial", fecha_inicio=hoy,
                             fecha_fin=hoy + timedelta(days=2))
        Tarea.objects.create(usuario=cls.u, nombre="Vieja", fecha_inicio=hoy - timedelta(days=9),
                             fecha_fin=hoy - timedelta(days=5))

    def setUp(self):
        self.client.force_login(self.u)

    def test_todas_las_pantallas_cargan(self):
        for nombre in ["privada", "calendario", "avisos", "mensajes", "perfil",
                       "tareas_lista", "tablero", "tarea_crear"]:
            with self.subTest(nombre):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)

    def test_pantallas_requieren_sesion(self):
        self.client.logout()
        for nombre in ["avisos", "mensajes", "perfil"]:
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 302)

    def test_inicio_muestra_semana_y_proximos(self):
        r = self.client.get(reverse("privada"))
        self.assertContains(r, "Resumen semanal")
        self.assertContains(r, "Parcial")
        self.assertEqual(len(r.context["dias"]), 7)

    def test_calendario_colorea_tareas(self):
        r = self.client.get(reverse("calendario"))
        self.assertTrue(all(hasattr(t, "fuerza") for t in r.context["proximas"]))

    def test_aviso_se_marca_como_leido(self):
        r = self.client.get(reverse("avisos"))
        self.assertContains(r, "vence pronto")
        self.client.post(reverse("aviso_leer", args=["sistema-bienvenida"]))
        self.assertTrue(AvisoLeido.objects.filter(usuario=self.u, clave="sistema-bienvenida").exists())

    def test_perfil_guarda_datos_y_preferencias(self):
        r = self.client.post(reverse("perfil"), {
            "nombres": "Ana María", "apellidos": "Pérez", "telefono": "300",
            "ocupacion": "Estudiante", "fecha_nacimiento": "2003-05-01",
            "modo_visual": "protanopia", "zona_horaria": "America/Lima", "recordatorios": "on",
        })
        self.assertRedirects(r, reverse("perfil"))
        p = PerfilUsuario.objects.get(usuario=self.u)
        self.assertEqual(p.apellidos, "Pérez")
        self.assertEqual(p.modo_visual, "protanopia")
        self.assertFalse(p.perfil_visible)
        self.assertContains(self.client.get(reverse("perfil")), 'data-modo="protanopia"')

    def test_perfil_ignora_modo_invalido(self):
        self.client.post(reverse("perfil"), {"nombres": "Ana", "modo_visual": "hack"})
        self.assertEqual(PerfilUsuario.objects.get(usuario=self.u).modo_visual, "original")


class MensajesTests(TestCase):
    def setUp(self):
        self.a = usuario("a@gmail.com", "Ana")
        self.b = usuario("b@gmail.com", "Beto")
        self.c = usuario("c@gmail.com", "Caro")
        self.client.force_login(self.a)

    def test_agregar_contacto_y_chatear(self):
        self.client.post(reverse("contacto_agregar"), {"correo": "b@gmail.com"})
        self.assertTrue(Contacto.objects.filter(usuario=self.a, contacto=self.b).exists())
        self.client.post(reverse("mensaje_enviar"), {"con": self.b.pk, "texto": "Hola Beto"})
        r = self.client.get(reverse("mensajes"), {"con": self.b.pk})
        self.assertContains(r, "Hola Beto")

    def test_no_se_puede_escribir_a_quien_no_es_contacto(self):
        self.client.post(reverse("mensaje_enviar"), {"con": self.c.pk, "texto": "intruso"})
        self.assertEqual(Mensaje.objects.count(), 0)

    def test_contacto_inexistente_o_uno_mismo(self):
        self.client.post(reverse("contacto_agregar"), {"correo": "nadie@gmail.com"})
        self.client.post(reverse("contacto_agregar"), {"correo": "a@gmail.com"})
        self.assertEqual(Contacto.objects.count(), 0)

    def test_crear_grupo_con_contactos_y_enviar(self):
        Contacto.objects.create(usuario=self.a, contacto=self.b)
        r = self.client.post(reverse("grupo_crear"), {"nombre": "Proyecto", "miembros": [self.b.pk, self.c.pk]})
        g = Grupo.objects.get(nombre="Proyecto")
        self.assertRedirects(r, f"{reverse('mensajes')}?grupo={g.pk}")
        self.assertEqual(set(g.miembros.all()), {self.a, self.b})   # c no es contacto
        self.client.post(reverse("mensaje_enviar"), {"grupo": g.pk, "texto": "Reunión mañana"})
        self.assertContains(self.client.get(reverse("mensajes"), {"grupo": g.pk}), "Reunión mañana")

    def test_no_se_ve_un_grupo_ajeno(self):
        g = Grupo.objects.create(nombre="Secreto", creador=self.b)
        g.miembros.add(self.b)
        self.client.post(reverse("mensaje_enviar"), {"grupo": g.pk, "texto": "x"})
        self.assertEqual(Mensaje.objects.count(), 0)
        self.assertNotContains(self.client.get(reverse("mensajes"), {"grupo": g.pk}), "Secreto")
