"""Los listados paginados deben tener orden explícito (si no, DRF avisa y
la paginación puede repetir o saltarse elementos entre páginas)."""
import warnings
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from django.core.paginator import UnorderedObjectListWarning
from rest_framework.test import APIClient

from core.models import Actividad, Amistad, Usuario


def usuario(nombre):
    return Usuario.objects.create_user(
        username=nombre, email=f'{nombre}@t.cl', password='Clave12345')


class PaginacionOrdenadaTests(TestCase):
    def setUp(self):
        self.yo = usuario('yo')
        self.c = APIClient()
        self.c.force_authenticate(self.yo)

    def _sin_aviso_de_orden(self, url):
        with warnings.catch_warnings():
            warnings.simplefilter('error', UnorderedObjectListWarning)
            return self.c.get(url)

    def test_usuarios_ordenados(self):
        for n in ('a', 'b', 'c'):
            usuario(n)
        r = self._sin_aviso_de_orden('/api/usuarios/')
        self.assertEqual(r.status_code, 200)
        ids = [u['id'] for u in r.data['results']]
        self.assertEqual(ids, sorted(ids))

    def test_amistades_ordenadas(self):
        for n in ('a', 'b', 'c'):
            Amistad.objects.create(solicitante=usuario(n), receptor=self.yo)
        r = self._sin_aviso_de_orden('/api/amistades/')
        self.assertEqual(r.status_code, 200)
        ids = [a['id'] for a in r.data['results']]
        self.assertEqual(ids, sorted(ids))

    def test_actividades_mas_recientes_primero_y_estables(self):
        base = timezone.now() + timedelta(days=1)
        misma_hora = base + timedelta(hours=2)
        for i, fecha in enumerate([base, misma_hora, misma_hora]):
            Actividad.objects.create(
                organizador=self.yo, titulo=f'P{i}', deporte='FUTBOL', comuna='La Granja',
                direccion='Cancha', fecha_hora=fecha, cupos_totales=10, estado='ABIERTA',
                latitud=-33.5, longitud=-70.6)
        r = self._sin_aviso_de_orden('/api/actividades/')
        self.assertEqual(r.status_code, 200)
        fechas = [a['fecha_hora'] for a in r.data['results']]
        self.assertEqual(fechas, sorted(fechas, reverse=True))
        # mismas fechas: el desempate por id es siempre el mismo
        r2 = self._sin_aviso_de_orden('/api/actividades/')
        self.assertEqual([a['id'] for a in r.data['results']],
                         [a['id'] for a in r2.data['results']])
