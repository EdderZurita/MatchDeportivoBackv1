"""Edad, género y orientación del perfil: validaciones y privacidad."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Usuario


def usuario(nombre, **kw):
    return Usuario.objects.create_user(
        username=nombre, email=f'{nombre}@t.cl', password='Clave12345', **kw)


def anios_atras(n):
    return timezone.localdate() - timedelta(days=365 * n + n // 4 + 2)


class PerfilDemograficoTests(TestCase):
    def setUp(self):
        self.yo = usuario('yo')
        self.otro = usuario('otro')
        self.admin = usuario('admin', is_staff=True)
        self.c = APIClient()
        self.c.force_authenticate(self.yo)

    def _patch(self, **datos):
        return self.c.patch('/api/usuarios/mi_perfil/', datos, format='json')

    def _ver(self, quien, objetivo):
        c = APIClient()
        c.force_authenticate(quien)
        return c.get(f'/api/usuarios/{objetivo.pk}/').json()

    def test_guardar_fecha_y_genero_y_calcular_edad(self):
        r = self._patch(fecha_nacimiento=str(anios_atras(30)), genero='MUJER')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['edad'], 30)
        self.assertEqual(r.json()['genero'], 'MUJER')

    def test_rechaza_menor_de_edad_y_fecha_futura(self):
        self.assertEqual(self._patch(fecha_nacimiento=str(anios_atras(15))).status_code, 400)
        futura = timezone.localdate() + timedelta(days=1)
        self.assertEqual(self._patch(fecha_nacimiento=str(futura)).status_code, 400)

    def test_rechaza_genero_invalido(self):
        self.assertEqual(self._patch(genero='XYZ').status_code, 400)

    def test_otros_ven_edad_y_genero_pero_no_la_fecha(self):
        self._patch(fecha_nacimiento=str(anios_atras(25)), genero='HOMBRE')
        d = self._ver(self.otro, self.yo)
        self.assertEqual(d['edad'], 25)
        self.assertEqual(d['genero'], 'HOMBRE')
        self.assertNotIn('fecha_nacimiento', d)

    def test_orientacion_es_privada_por_defecto(self):
        r = self._patch(orientacion='BI')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['orientacion'], 'BI')
        self.assertFalse(r.json()['orientacion_visible'])
        for quien in (self.otro, self.admin):
            d = self._ver(quien, self.yo)
            self.assertNotIn('orientacion', d)
            self.assertNotIn('orientacion_visible', d)

    def test_orientacion_visible_solo_si_la_persona_lo_decide(self):
        self._patch(orientacion='GAY', orientacion_visible=True)
        self.assertEqual(self._ver(self.otro, self.yo)['orientacion'], 'GAY')
        # El administrador tampoco necesita verla: sigue siendo la misma regla.
        self.assertEqual(self._ver(self.admin, self.yo)['orientacion'], 'GAY')

    def test_borrar_la_orientacion_la_oculta(self):
        self._patch(orientacion='GAY', orientacion_visible=True)
        r = self._patch(orientacion=None)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNone(r.json()['orientacion'])
        self.assertFalse(r.json()['orientacion_visible'])

    def test_registro_acepta_fecha_y_genero_opcionales(self):
        c = APIClient()
        base = {'username': 'nuevo', 'email': 'n@t.cl', 'password': 'Clave12345'}
        r = c.post('/api/auth/registro/', base, format='json')
        self.assertIn(r.status_code, (200, 201), r.content)
        r = c.post('/api/auth/registro/', {**base, 'username': 'n2', 'email': 'n2@t.cl',
                                      'fecha_nacimiento': str(anios_atras(15))}, format='json')
        self.assertEqual(r.status_code, 400)
