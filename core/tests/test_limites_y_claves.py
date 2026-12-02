"""Tope de intentos en login/registro/renovación y reglas de contraseña al registrarse y restablecer."""
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from core.models import CodigoRecuperacion, Usuario
from core.tests.test_caracterizacion import crear_usuario


def datos_registro(**extra):
    d = {'username': 'maria_lopez', 'email': 'maria@test.cl', 'password': 'Cancha-Verde-2026'}
    d.update(extra)
    return d


class LimitesDeFrecuenciaTests(TestCase):
    def setUp(self):
        cache.clear()  # los topes viven en la caché compartida entre pruebas
        self.client = APIClient()
        crear_usuario('ana')

    def tearDown(self):
        cache.clear()

    def test_login_se_bloquea_tras_demasiados_intentos(self):
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'login': '3/hour'}):
            for _ in range(3):
                r = self.client.post('/api/auth/token/', {'username': 'ana', 'password': 'mala'}, format='json')
                self.assertEqual(r.status_code, 401)
            r = self.client.post('/api/auth/token/', {'username': 'ana', 'password': 'Clave12345'}, format='json')
            self.assertEqual(r.status_code, 429)

    def test_login_normal_funciona(self):
        r = self.client.post('/api/auth/token/', {'username': 'ana', 'password': 'Clave12345'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertIn('access', r.data)

    def test_registro_se_bloquea_tras_demasiados_intentos(self):
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'registro': '2/hour'}):
            for i in range(2):
                r = self.client.post('/api/auth/registro/', datos_registro(
                    username=f'user{i}x', email=f'u{i}@test.cl'), format='json')
                self.assertEqual(r.status_code, 201, r.data)
            r = self.client.post('/api/auth/registro/', datos_registro(
                username='otrox', email='o@test.cl'), format='json')
            self.assertEqual(r.status_code, 429)

    def test_renovar_token_se_bloquea_tras_demasiados_intentos(self):
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'refresh': '2/hour'}):
            for _ in range(2):
                r = self.client.post('/api/auth/token/refresh/', {'refresh': 'no-vale'}, format='json')
                self.assertEqual(r.status_code, 401)
            r = self.client.post('/api/auth/token/refresh/', {'refresh': 'no-vale'}, format='json')
            self.assertEqual(r.status_code, 429)


class ReglasDeContrasenaTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def tearDown(self):
        cache.clear()

    def registrar(self, **extra):
        return self.client.post('/api/auth/registro/', datos_registro(**extra), format='json')

    def test_clave_comun_se_rechaza_y_no_crea_la_cuenta(self):
        r = self.registrar(password='12345678')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Usuario.objects.filter(username='maria_lopez').exists())

    def test_clave_parecida_al_usuario_se_rechaza(self):
        r = self.registrar(password='maria_lopez1')
        self.assertEqual(r.status_code, 400)

    def test_clave_solo_numeros_se_rechaza(self):
        self.assertEqual(self.registrar(password='83920174651').status_code, 400)

    def test_clave_buena_crea_la_cuenta(self):
        r = self.registrar()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(Usuario.objects.filter(username='maria_lopez').exists())

    def test_restablecer_rechaza_clave_comun_sin_gastar_el_codigo(self):
        usuario = crear_usuario('pedro')
        codigo = CodigoRecuperacion.generar_codigo(usuario)
        cuerpo = {'email': usuario.email, 'codigo': codigo.codigo, 'nueva_password': 'password123'}
        r = self.client.post('/api/auth/restablecer-password/', cuerpo, format='json')
        self.assertEqual(r.status_code, 400)
        codigo.refresh_from_db()
        self.assertFalse(codigo.usado)
        cuerpo['nueva_password'] = 'Cancha-Verde-2026'
        r = self.client.post('/api/auth/restablecer-password/', cuerpo, format='json')
        self.assertEqual(r.status_code, 200, r.data)
