"""Tope de frecuencia al enviar mensajes y reportes (no al leer)."""
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from core.models import Usuario


def usuario(nombre):
    return Usuario.objects.create_user(
        username=nombre, email=f'{nombre}@t.cl', password='Clave12345')


class LimitesChatYReportesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.yo = usuario('yo')
        self.otro = usuario('otro')
        self.c = APIClient()
        self.c.force_authenticate(self.yo)

    def tearDown(self):
        cache.clear()

    def test_enviar_mensajes_se_bloquea_al_pasarse(self):
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'chat_enviar': '2/minute'}):
            for _ in range(2):
                r = self.c.post('/api/mensajes/', {'contenido': 'hola'}, format='json')
                self.assertNotEqual(r.status_code, 429)
            r = self.c.post('/api/mensajes/', {'contenido': 'hola'}, format='json')
            self.assertEqual(r.status_code, 429)
            self.assertEqual(r.data['code'], 'demasiados_intentos')

    def test_leer_mensajes_no_cuenta_para_el_tope(self):
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'chat_enviar': '1/minute'}):
            for _ in range(5):
                r = self.c.get('/api/mensajes/')
                self.assertNotEqual(r.status_code, 429)

    def test_reportes_se_bloquean_al_pasarse(self):
        datos = {'reportado': self.otro.id, 'motivo': 'Prueba'}
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'reportar': '2/hour'}):
            for _ in range(2):
                r = self.c.post('/api/reportes/', datos, format='json')
                self.assertNotEqual(r.status_code, 429)
            r = self.c.post('/api/reportes/', datos, format='json')
            self.assertEqual(r.status_code, 429)

    def test_ver_reportes_no_cuenta_para_el_tope(self):
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'reportar': '1/hour'}):
            for _ in range(5):
                r = self.c.get('/api/reportes/')
                self.assertNotEqual(r.status_code, 429)
