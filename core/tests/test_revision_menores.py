"""Cancelar dos veces no repite avisos; recomendadas responde con `code`."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Actividad, Usuario


class RevisionMenoresTests(TestCase):
    def setUp(self):
        self.org = Usuario.objects.create_user(username='org', email='o@t.cl', password='Clave12345')
        self.c = APIClient()
        self.c.force_authenticate(self.org)
        self.act = Actividad.objects.create(
            organizador=self.org, titulo='P', deporte='FUTBOL', nivel_esperado='INTERMEDIO',
            fecha_hora=timezone.now() + timedelta(days=2), direccion='C', comuna='S',
            latitud='-33.45', longitud='-70.66', cupos_totales=10)

    def test_cancelar_dos_veces_registra_una_sola_vez(self):
        with mock.patch('core.views.actividades.registrar_log') as log:
            self.assertEqual(self.c.delete(f'/api/actividades/{self.act.id}/').status_code, 204)
            n = log.call_count
            self.assertEqual(self.c.delete(f'/api/actividades/{self.act.id}/').status_code, 204)
            self.assertEqual(log.call_count, n)

    def test_recomendadas_sin_premium_trae_code(self):
        r = self.c.get('/api/actividades/recomendadas/')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.data['code'], 'solo_premium')
