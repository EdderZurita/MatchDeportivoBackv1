"""Renovación de tokens: acceso corto, renovación con rotación y cierre de sesiones."""
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import CodigoRecuperacion, Usuario

ACTUAL = 'ClaveVieja123'
NUEVA = 'ClaveNueva-456x'


def ingresar(nombre='edder', clave=ACTUAL):
    r = APIClient().post('/api/auth/token/', {'username': nombre, 'password': clave}, format='json')
    assert r.status_code == 200, r.data
    return r.data


def renovar(refresh):
    return APIClient().post('/api/auth/token/refresh/', {'refresh': refresh}, format='json')


class RenovarTokenTests(TestCase):
    def setUp(self):
        self.user = Usuario.objects.create_user(username='edder', email='e@t.cl', password=ACTUAL)

    def test_el_acceso_dura_15_minutos_y_la_renovacion_90_dias(self):
        self.assertEqual(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'], timedelta(minutes=15))
        self.assertEqual(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'], timedelta(days=90))

    def test_renovar_entrega_acceso_y_renovacion_nuevos(self):
        tokens = ingresar()
        r = renovar(tokens['refresh'])
        self.assertEqual(r.status_code, 200)
        self.assertIn('access', r.data)
        self.assertIn('refresh', r.data)
        self.assertNotEqual(r.data['refresh'], tokens['refresh'])

    def test_el_token_de_renovacion_viejo_ya_no_sirve(self):
        tokens = ingresar()
        renovar(tokens['refresh'])
        r = renovar(tokens['refresh'])
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.data['code'], 'sesion_expirada')

    def test_el_nuevo_acceso_funciona(self):
        r = renovar(ingresar()['refresh'])
        cliente = APIClient()
        cliente.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
        self.assertEqual(cliente.get('/api/usuarios/mi_perfil/').status_code, 200)

    def test_un_token_inventado_da_sesion_expirada(self):
        r = renovar('esto-no-es-un-token')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.data['code'], 'sesion_expirada')


class CerrarSesionesTests(TestCase):
    def setUp(self):
        cache.clear()  # el límite de intentos usa la memoria compartida entre pruebas
        self.user = Usuario.objects.create_user(username='edder', email='e@t.cl', password=ACTUAL)

    def test_cambiar_la_clave_cierra_las_otras_sesiones_y_deja_la_actual(self):
        otro_telefono = ingresar()
        este_telefono = ingresar()
        cliente = APIClient()
        cliente.credentials(HTTP_AUTHORIZATION=f"Bearer {este_telefono['access']}")

        r = cliente.post(
            '/api/usuarios/cambiar-password/',
            {'password_actual': ACTUAL, 'password_nueva': NUEVA}, format='json',
        )

        self.assertEqual(r.status_code, 200)
        self.assertEqual(renovar(otro_telefono['refresh']).status_code, 401)
        self.assertEqual(renovar(este_telefono['refresh']).status_code, 401)
        # Este teléfono sigue con la sesión gracias a los tokens nuevos de la respuesta.
        self.assertEqual(renovar(r.data['refresh']).status_code, 200)

    def test_los_tokens_de_la_respuesta_sirven(self):
        tokens = ingresar()
        cliente = APIClient()
        cliente.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        r = cliente.post(
            '/api/usuarios/cambiar-password/',
            {'password_actual': ACTUAL, 'password_nueva': NUEVA}, format='json',
        )
        nuevo = APIClient()
        nuevo.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
        self.assertEqual(nuevo.get('/api/usuarios/mi_perfil/').status_code, 200)

    def test_un_cambio_rechazado_no_cierra_sesiones(self):
        tokens = ingresar()
        cliente = APIClient()
        cliente.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        r = cliente.post(
            '/api/usuarios/cambiar-password/',
            {'password_actual': 'mala', 'password_nueva': NUEVA}, format='json',
        )
        self.assertEqual(r.status_code, 400)
        self.assertEqual(renovar(tokens['refresh']).status_code, 200)

    def test_recuperar_la_clave_por_correo_cierra_las_sesiones(self):
        tokens = ingresar()
        CodigoRecuperacion.objects.create(usuario=self.user, codigo='123456')
        r = APIClient().post(
            '/api/auth/restablecer-password/',
            {'email': 'e@t.cl', 'codigo': '123456', 'nueva_password': NUEVA}, format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(renovar(tokens['refresh']).status_code, 401)

    def test_cerrar_sesion_anula_el_token_de_renovacion(self):
        tokens = ingresar()
        r = APIClient().post('/api/auth/token/blacklist/', {'refresh': tokens['refresh']}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(renovar(tokens['refresh']).status_code, 401)

    def test_cerrar_sesion_en_un_telefono_no_toca_las_otras_sesiones(self):
        a = ingresar()
        b = ingresar()
        APIClient().post('/api/auth/token/blacklist/', {'refresh': a['refresh']}, format='json')
        self.assertEqual(renovar(b['refresh']).status_code, 200)
