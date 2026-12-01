"""El organizador ocupa uno de los cupos del partido.

`cupos_totales` cuenta a todos los que juegan, organizador incluido:
  cupos libres = cupos_totales - 1 (organizador) - jugadores confirmados.
"""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Actividad, Inscripcion, Usuario


def usuario(nombre, **kw):
    return Usuario.objects.create_user(
        username=nombre, email=f'{nombre}@t.cl', password='Clave12345', **kw)


def datos(**extra):
    d = {
        'titulo': 'Pichanga', 'deporte': 'FUTBOL', 'direccion': 'Cancha 1', 'comuna': 'La Pintana',
        'latitud': '-33.5800', 'longitud': '-70.6300', 'cupos_totales': 6,
        'fecha_hora': (timezone.now() + timedelta(days=2)).isoformat(),
    }
    d.update(extra)
    return d


class CuposDelOrganizadorTests(TestCase):
    def setUp(self):
        self.org = usuario('org', es_premium=True)
        self.j1 = usuario('j1')
        self.j2 = usuario('j2')
        self.client = APIClient()
        self.client.force_authenticate(self.org)

    def _crear(self, **extra):
        return self.client.post('/api/actividades/', datos(**extra), format='json')

    def test_un_partido_nuevo_ya_tiene_un_cupo_usado(self):
        r = self._crear(cupos_totales=6)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data['cupos_totales'], 6)
        self.assertEqual(r.data['cupos_disponibles'], 5)

    def test_no_se_puede_crear_un_partido_de_un_solo_cupo(self):
        r = self._crear(cupos_totales=1)
        self.assertEqual(r.status_code, 400)
        self.assertIn('cupos_totales', r.data)
        self.assertEqual(Actividad.objects.count(), 0)

    def test_dos_cupos_es_el_minimo_y_queda_uno_libre(self):
        r = self._crear(cupos_totales=2)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data['cupos_disponibles'], 1)

    def test_el_ultimo_jugador_llena_el_partido(self):
        act = Actividad.objects.create(
            organizador=self.org, titulo='P', deporte='FUTBOL', direccion='C', comuna='S',
            latitud='-33.4', longitud='-70.6', cupos_totales=3,
            fecha_hora=timezone.now() + timedelta(days=1))
        for j in (self.j1, self.j2):
            Inscripcion.objects.create(actividad=act, usuario=j, estado='PENDIENTE')
        url = f'/api/actividades/{act.id}/gestionar_participante/'
        r1 = self.client.post(url, {'usuario_id': self.j1.id, 'estado': 'CONFIRMADA'}, format='json')
        self.assertEqual(r1.status_code, 200, r1.content)
        act.refresh_from_db()
        self.assertEqual(act.estado, 'ABIERTA')  # organizador + j1: queda 1 libre
        r2 = self.client.post(url, {'usuario_id': self.j2.id, 'estado': 'CONFIRMADA'}, format='json')
        self.assertEqual(r2.status_code, 200, r2.content)
        act.refresh_from_db()
        self.assertEqual(act.estado, 'LLENA')
        self.assertEqual(act.cupos_disponibles, 0)

    def test_no_se_puede_confirmar_a_mas_jugadores_de_los_que_caben(self):
        act = Actividad.objects.create(
            organizador=self.org, titulo='P', deporte='FUTBOL', direccion='C', comuna='S',
            latitud='-33.4', longitud='-70.6', cupos_totales=2,
            fecha_hora=timezone.now() + timedelta(days=1))
        for j in (self.j1, self.j2):
            Inscripcion.objects.create(actividad=act, usuario=j, estado='PENDIENTE')
        url = f'/api/actividades/{act.id}/gestionar_participante/'
        self.assertEqual(
            self.client.post(url, {'usuario_id': self.j1.id, 'estado': 'CONFIRMADA'}, format='json').status_code, 200)
        r = self.client.post(url, {'usuario_id': self.j2.id, 'estado': 'CONFIRMADA'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_al_editar_no_se_puede_dejar_menos_cupos_que_los_ocupados(self):
        act = Actividad.objects.create(
            organizador=self.org, titulo='P', deporte='FUTBOL', direccion='C', comuna='S',
            latitud='-33.4', longitud='-70.6', cupos_totales=6,
            fecha_hora=timezone.now() + timedelta(days=1))
        for j in (self.j1, self.j2):
            Inscripcion.objects.create(actividad=act, usuario=j, estado='CONFIRMADA')
        url = f'/api/actividades/{act.id}/'
        # organizador + 2 confirmados = 3 ocupados: 2 es imposible, 3 alcanza
        self.assertEqual(self.client.patch(url, {'cupos_totales': 2}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'cupos_totales': 3}, format='json').status_code, 200)
        act.refresh_from_db()
        self.assertEqual(act.cupos_totales, 3)
        self.assertEqual(act.cupos_disponibles, 0)

    def test_editar_otros_campos_no_exige_cupos(self):
        act = Actividad.objects.create(
            organizador=self.org, titulo='P', deporte='FUTBOL', direccion='C', comuna='S',
            latitud='-33.4', longitud='-70.6', cupos_totales=1,  # partido antiguo, creado antes de la regla
            fecha_hora=timezone.now() + timedelta(days=1))
        r = self.client.patch(f'/api/actividades/{act.id}/', {'titulo': 'Nuevo título'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
