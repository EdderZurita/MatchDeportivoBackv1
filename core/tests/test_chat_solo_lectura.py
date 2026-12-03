"""El chat del partido pasa a solo lectura al cancelar o 24 h después del partido."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Actividad, Inscripcion, Mensaje, Usuario


def usuario(nombre):
    return Usuario.objects.create_user(
        username=nombre, email=f'{nombre}@t.cl', password='Clave12345')


class ChatSoloLecturaTests(TestCase):
    def setUp(self):
        self.org = usuario('org')
        self.ana = usuario('ana')
        self.act = Actividad.objects.create(
            organizador=self.org, titulo='Pichanga', deporte='FUTBOL',
            fecha_hora=timezone.now() - timedelta(hours=2),
            direccion='Cancha', comuna='Santiago', latitud=-33.45, longitud=-70.66,
            cupos_totales=10, estado='FINALIZADA')
        Inscripcion.objects.create(actividad=self.act, usuario=self.ana, estado='CONFIRMADA')
        Mensaje.objects.create(usuario=self.org, actividad=self.act, contenido='Hola')
        self.c = APIClient()
        self.c.force_authenticate(self.ana)

    def _enviar(self):
        return self.c.post('/api/mensajes/', {'actividad': self.act.id, 'contenido': 'gracias'}, format='json')

    def _mover(self, **kw):
        for campo, valor in kw.items():
            setattr(self.act, campo, valor)
        self.act.save()

    def test_abierto_pocas_horas_despues_del_partido(self):
        self.assertTrue(self.act.chat_abierto)
        self.assertEqual(self._enviar().status_code, 201)

    def test_cerrado_pasadas_24_horas(self):
        self._mover(fecha_hora=timezone.now() - timedelta(hours=27))
        self.assertFalse(self.act.chat_abierto)
        r = self._enviar()
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.data['code'], 'chat_cerrado')

    def test_cerrado_si_la_actividad_fue_cancelada(self):
        self._mover(estado='CANCELADA', fecha_hora=timezone.now() + timedelta(days=1))
        self.assertFalse(self.act.chat_abierto)
        r = self._enviar()
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.data['code'], 'chat_cerrado')

    def test_el_historial_se_puede_leer_aunque_este_cerrado(self):
        self._mover(estado='CANCELADA')
        r = self.c.get(f'/api/mensajes/?actividad_id={self.act.id}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data['results'] if isinstance(r.data, dict) else r.data), 1)

    def test_la_actividad_informa_si_el_chat_esta_abierto(self):
        r = self.c.get(f'/api/actividades/{self.act.id}/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.data['chat_abierto'])
        self.assertIn('chat_cierra_en', r.data)
        self._mover(estado='CANCELADA')
        r = self.c.get(f'/api/actividades/{self.act.id}/')
        self.assertFalse(r.data['chat_abierto'])
