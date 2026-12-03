"""Privacidad de la lista de inscripciones de un partido (?actividad=)."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Actividad, Inscripcion, Usuario


def usuario(nombre, **kw):
    return Usuario.objects.create_user(username=nombre, email=f'{nombre}@t.cl', password='Clave12345', **kw)


class InscripcionesPrivadasTests(TestCase):
    def setUp(self):
        self.org = usuario('org')
        self.ana = usuario('ana')
        self.beto = usuario('beto')
        self.extrano = usuario('extrano')
        self.admin = usuario('admin', is_staff=True)
        self.actividad = Actividad.objects.create(
            organizador=self.org, titulo='Partido', deporte='FUTBOL', direccion='Cancha', comuna='Santiago',
            latitud='-33.4', longitud='-70.6', cupos_totales=6,
            fecha_hora=timezone.now() + timedelta(days=2))
        Inscripcion.objects.create(actividad=self.actividad, usuario=self.ana, estado='CONFIRMADA')
        Inscripcion.objects.create(actividad=self.actividad, usuario=self.beto, estado='PENDIENTE')
        self.client = APIClient()

    def _nombres(self, quien):
        """Estados de las inscripciones que `quien` ve en la lista del partido."""
        self.client.force_authenticate(quien)
        r = self.client.get('/api/inscripciones/', {'actividad': self.actividad.id})
        filas = r.data['results'] if isinstance(r.data, dict) else r.data
        return sorted(f['estado'] for f in filas)

    def test_el_organizador_ve_todas_incluidas_pendientes(self):
        self.assertEqual(self._nombres(self.org), ['CONFIRMADA', 'PENDIENTE'])

    def test_el_staff_ve_todas(self):
        self.assertEqual(self._nombres(self.admin), ['CONFIRMADA', 'PENDIENTE'])

    def test_un_extrano_solo_ve_los_confirmados(self):
        self.assertEqual(self._nombres(self.extrano), ['CONFIRMADA'])

    def test_un_pendiente_ve_confirmados_y_su_propia_solicitud(self):
        self.assertEqual(self._nombres(self.beto), ['CONFIRMADA', 'PENDIENTE'])

    def test_un_confirmado_no_ve_las_solicitudes_ajenas(self):
        self.assertEqual(self._nombres(self.ana), ['CONFIRMADA'])

    def test_actividad_invalida_da_400_no_500(self):
        self.client.force_authenticate(self.ana)
        r = self.client.get('/api/inscripciones/', {'actividad': 'abc'})
        self.assertEqual(r.status_code, 400)

    def test_sin_actividad_cada_uno_ve_solo_las_suyas(self):
        self.client.force_authenticate(self.beto)
        r = self.client.get('/api/inscripciones/')
        filas = r.data['results'] if isinstance(r.data, dict) else r.data
        self.assertEqual([f['estado'] for f in filas], ['PENDIENTE'])
