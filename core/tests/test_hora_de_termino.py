"""Hora de término del partido: validaciones, valor por defecto y efecto en finalización y chat."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Actividad, Usuario


def datos(inicio, **extra):
    base = {
        'titulo': 'Pichanga', 'deporte': 'FUTBOL', 'nivel_esperado': 'INTERMEDIO',
        'fecha_hora': inicio.isoformat(), 'direccion': 'Cancha 1', 'comuna': 'Santiago',
        'latitud': '-33.450000', 'longitud': '-70.660000', 'cupos_totales': 10,
    }
    base.update(extra)
    return base


class HoraDeTerminoTests(TestCase):
    def setUp(self):
        self.org = Usuario.objects.create_user(username='org', email='o@t.cl', password='Clave12345')
        self.c = APIClient()
        self.c.force_authenticate(self.org)
        self.inicio = timezone.now() + timedelta(days=2)

    def _crear(self, **extra):
        return self.c.post('/api/actividades/', datos(self.inicio, **extra), format='json')

    def test_crear_con_termino(self):
        fin = self.inicio + timedelta(hours=2)
        r = self._crear(fecha_fin=fin.isoformat())
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Actividad.objects.get(id=r.data['id']).fecha_fin, fin)

    def test_sin_termino_se_propone_una_hora_y_media(self):
        r = self._crear()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Actividad.objects.get(id=r.data['id']).fecha_fin, self.inicio + timedelta(minutes=90))

    def test_termino_antes_del_inicio_se_rechaza(self):
        r = self._crear(fecha_fin=(self.inicio - timedelta(hours=1)).isoformat())
        self.assertEqual(r.status_code, 400)
        self.assertIn('fecha_fin', r.data)

    def test_mas_de_12_horas_se_rechaza(self):
        r = self._crear(fecha_fin=(self.inicio + timedelta(hours=13)).isoformat())
        self.assertEqual(r.status_code, 400)
        self.assertIn('fecha_fin', r.data)

    def test_cambiar_el_inicio_mueve_el_termino(self):
        r = self._crear(fecha_fin=(self.inicio + timedelta(hours=2)).isoformat())
        nuevo = self.inicio + timedelta(days=1)
        r2 = self.c.patch(f'/api/actividades/{r.data["id"]}/', {'fecha_hora': nuevo.isoformat()}, format='json')
        self.assertEqual(r2.status_code, 200, r2.content)
        self.assertEqual(Actividad.objects.get(id=r.data['id']).fecha_fin, nuevo + timedelta(hours=2))

    def test_fin_efectivo_de_actividades_antiguas_es_inicio_mas_2_horas(self):
        a = Actividad.objects.create(
            organizador=self.org, titulo='Vieja', deporte='FUTBOL', fecha_hora=self.inicio,
            direccion='C', comuna='S', latitud=-33.45, longitud=-70.66, cupos_totales=10)
        self.assertIsNone(a.fecha_fin)
        self.assertEqual(a.fin_efectivo, self.inicio + timedelta(hours=2))

    def test_partido_en_curso_no_se_finaliza(self):
        a = Actividad.objects.create(
            organizador=self.org, titulo='En curso', deporte='FUTBOL',
            fecha_hora=timezone.now() - timedelta(minutes=30),
            fecha_fin=timezone.now() + timedelta(minutes=30),
            direccion='C', comuna='S', latitud=-33.45, longitud=-70.66, cupos_totales=10)
        self.c.get('/api/actividades/')
        a.refresh_from_db()
        self.assertEqual(a.estado, 'ABIERTA')

    def test_partido_terminado_se_finaliza(self):
        a = Actividad.objects.create(
            organizador=self.org, titulo='Terminado', deporte='FUTBOL',
            fecha_hora=timezone.now() - timedelta(hours=3),
            fecha_fin=timezone.now() - timedelta(hours=1),
            direccion='C', comuna='S', latitud=-33.45, longitud=-70.66, cupos_totales=10)
        self.c.get('/api/actividades/')
        a.refresh_from_db()
        self.assertEqual(a.estado, 'FINALIZADA')

    def test_el_chat_cierra_24_horas_despues_del_termino(self):
        fin = timezone.now() + timedelta(hours=1)
        a = Actividad.objects.create(
            organizador=self.org, titulo='X', deporte='FUTBOL', fecha_hora=fin - timedelta(hours=2),
            fecha_fin=fin, direccion='C', comuna='S', latitud=-33.45, longitud=-70.66, cupos_totales=10)
        self.assertEqual(a.chat_cierra_en, fin + timedelta(hours=24))
