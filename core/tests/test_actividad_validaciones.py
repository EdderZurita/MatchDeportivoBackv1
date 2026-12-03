"""El cliente no puede fijar el estado de una actividad ni mandar coordenadas imposibles."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Actividad, Usuario


def usuario(nombre):
    return Usuario.objects.create_user(
        username=nombre, email=f'{nombre}@t.cl', password='Clave12345')


def datos(**extra):
    base = {
        'titulo': 'Pichanga', 'deporte': 'FUTBOL', 'nivel_esperado': 'INTERMEDIO',
        'fecha_hora': (timezone.now() + timedelta(days=2)).isoformat(),
        'direccion': 'Cancha 1', 'comuna': 'Santiago',
        'latitud': '-33.450000', 'longitud': '-70.660000', 'cupos_totales': 10,
    }
    base.update(extra)
    return base


class ActividadValidacionesTests(TestCase):
    def setUp(self):
        self.org = usuario('org')
        self.c = APIClient()
        self.c.force_authenticate(self.org)

    def _crear(self, **extra):
        return self.c.post('/api/actividades/', datos(**extra), format='json')

    def test_crear_ignora_estado_enviado(self):
        r = self._crear(estado='FINALIZADA')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Actividad.objects.get(id=r.data['id']).estado, 'ABIERTA')

    def test_editar_no_permite_reabrir_una_cancelada(self):
        r = self._crear()
        act = Actividad.objects.get(id=r.data['id'])
        act.estado = 'CANCELADA'
        act.save()
        self.c.patch(f'/api/actividades/{act.id}/', {'estado': 'ABIERTA'}, format='json')
        act.refresh_from_db()
        self.assertEqual(act.estado, 'CANCELADA')

    def test_latitud_fuera_de_rango(self):
        r = self._crear(latitud='95.000000')
        self.assertEqual(r.status_code, 400)
        self.assertIn('latitud', r.data)

    def test_longitud_fuera_de_rango(self):
        r = self._crear(longitud='-190.000000')
        self.assertEqual(r.status_code, 400)
        self.assertIn('longitud', r.data)

    def test_coordenadas_validas_se_aceptan(self):
        r = self._crear(latitud='-90.000000', longitud='180.000000')
        self.assertEqual(r.status_code, 201, r.content)
