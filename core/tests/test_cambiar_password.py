"""Cambiar la contraseña desde el perfil (con sesión y con la contraseña actual)."""
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import Usuario

URL = '/api/usuarios/cambiar-password/'
ACTUAL = 'ClaveVieja123'
NUEVA = 'ClaveNueva-456x'


class CambiarPasswordTests(TestCase):
    def setUp(self):
        cache.clear()  # el límite de intentos usa la memoria compartida entre pruebas
        self.user = Usuario.objects.create_user(username='edder', email='e@t.cl', password=ACTUAL)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def _cambiar(self, actual=ACTUAL, nueva=NUEVA):
        return self.client.post(URL, {'password_actual': actual, 'password_nueva': nueva}, format='json')

    def _clave_sigue_siendo(self, clave):
        self.user.refresh_from_db()
        return self.user.check_password(clave)

    def test_cambia_la_clave_y_la_nueva_permite_ingresar(self):
        r = self._cambiar()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._clave_sigue_siendo(NUEVA))
        ingreso = APIClient().post('/api/auth/token/', {'username': 'edder', 'password': NUEVA}, format='json')
        self.assertEqual(ingreso.status_code, 200)
        viejo = APIClient().post('/api/auth/token/', {'username': 'edder', 'password': ACTUAL}, format='json')
        self.assertEqual(viejo.status_code, 401)

    def test_con_la_actual_incorrecta_no_cambia_nada(self):
        r = self._cambiar(actual='otra-cosa')
        self.assertEqual(r.status_code, 400)
        self.assertIn('actual', r.data['detail'])
        self.assertTrue(self._clave_sigue_siendo(ACTUAL))

    def test_la_nueva_no_puede_ser_igual_a_la_actual(self):
        r = self._cambiar(nueva=ACTUAL)
        self.assertEqual(r.status_code, 400)
        self.assertTrue(self._clave_sigue_siendo(ACTUAL))

    def test_rechaza_claves_debiles(self):
        for debil in ('abc123', '12345678', 'password', 'edder1234'):
            r = self._cambiar(nueva=debil)
            self.assertEqual(r.status_code, 400, debil)
        self.assertTrue(self._clave_sigue_siendo(ACTUAL))

    def test_exige_la_nueva(self):
        r = self._cambiar(nueva='')
        self.assertEqual(r.status_code, 400)
        self.assertTrue(self._clave_sigue_siendo(ACTUAL))

    def test_exige_sesion(self):
        r = APIClient().post(URL, {'password_actual': ACTUAL, 'password_nueva': NUEVA}, format='json')
        self.assertEqual(r.status_code, 401)
        self.assertTrue(self._clave_sigue_siendo(ACTUAL))

    def test_solo_acepta_post(self):
        self.assertEqual(self.client.get(URL).status_code, 405)
