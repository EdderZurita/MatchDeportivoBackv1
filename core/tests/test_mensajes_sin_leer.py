"""Contador de mensajes privados sin leer."""
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import Amistad, Bloqueo, Mensaje, Usuario


def usuario(nombre):
    return Usuario.objects.create_user(username=nombre, email=f'{nombre}@t.cl', password='Clave12345')


def amigos(a, b):
    Amistad.objects.create(solicitante=a, receptor=b, estado='ACEPTADA')


class MensajesSinLeerTests(TestCase):
    def setUp(self):
        self.yo = usuario('yo')
        self.ana = usuario('ana')
        self.beto = usuario('beto')
        amigos(self.yo, self.ana)
        amigos(self.beto, self.yo)
        self.client = APIClient()
        self.client.force_authenticate(self.yo)

    def _msg(self, de, a, texto='hola'):
        return Mensaje.objects.create(usuario=de, receptor=a, contenido=texto)

    def _conteo(self):
        r = self.client.get('/api/mensajes/sin-leer/')
        self.assertEqual(r.status_code, 200)
        # Aquí solo importan los chats privados; los de partidos tienen su propio archivo de pruebas.
        return {'total': r.data['total'], 'por_amigo': r.data['por_amigo']}

    def test_sin_mensajes_el_total_es_cero(self):
        self.assertEqual(self._conteo(), {'total': 0, 'por_amigo': {}})

    def test_cuenta_por_amigo_y_total(self):
        self._msg(self.ana, self.yo)
        self._msg(self.ana, self.yo)
        self._msg(self.beto, self.yo)
        datos = self._conteo()
        self.assertEqual(datos['total'], 3)
        self.assertEqual(datos['por_amigo'], {str(self.ana.id): 2, str(self.beto.id): 1})

    def test_mis_mensajes_enviados_no_cuentan(self):
        self._msg(self.yo, self.ana)
        self.assertEqual(self._conteo()['total'], 0)

    def test_abrir_el_chat_los_marca_como_leidos(self):
        self._msg(self.ana, self.yo)
        self._msg(self.beto, self.yo)
        r = self.client.get('/api/mensajes/', {'amigo_id': self.ana.id})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._conteo()['por_amigo'], {str(self.beto.id): 1})

    def test_abrir_un_chat_no_marca_los_de_otro_amigo(self):
        self._msg(self.beto, self.yo)
        self.client.get('/api/mensajes/', {'amigo_id': self.ana.id})
        self.assertEqual(self._conteo()['total'], 1)

    def test_el_mensaje_nuevo_nace_sin_leer_y_no_se_puede_forzar(self):
        self.client.force_authenticate(self.ana)
        r = self.client.post('/api/mensajes/', {'receptor': self.yo.id, 'contenido': 'hola', 'leido': True}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertFalse(Mensaje.objects.get(pk=r.data['id']).leido)
        self.client.force_authenticate(self.yo)
        self.assertEqual(self._conteo()['total'], 1)

    def test_que_el_otro_lea_el_chat_no_marca_los_mios_como_leidos(self):
        m = self._msg(self.ana, self.yo)
        self.client.force_authenticate(self.ana)
        self.client.get('/api/mensajes/', {'amigo_id': self.yo.id})
        m.refresh_from_db()
        self.assertFalse(m.leido)

    def test_no_cuentan_bloqueados_ni_ex_amigos(self):
        self._msg(self.ana, self.yo)
        self._msg(self.beto, self.yo)
        Bloqueo.objects.create(bloqueador=self.yo, bloqueado=self.ana)
        Amistad.objects.filter(solicitante=self.beto).delete()
        self.assertEqual(self._conteo(), {'total': 0, 'por_amigo': {}})

    def test_los_mensajes_de_actividad_no_cuentan(self):
        from datetime import timedelta
        from django.utils import timezone
        from core.models import Actividad
        act = Actividad.objects.create(
            organizador=self.ana, titulo='P', deporte='FUTBOL', direccion='d', comuna='c',
            latitud='-33.4', longitud='-70.6', cupos_totales=5,
            fecha_hora=timezone.now() + timedelta(days=2))
        Mensaje.objects.create(actividad=act, usuario=self.ana, contenido='grupal')
        self.assertEqual(self._conteo()['total'], 0)

    def test_exige_sesion(self):
        r = APIClient().get('/api/mensajes/sin-leer/')
        self.assertEqual(r.status_code, 401)
