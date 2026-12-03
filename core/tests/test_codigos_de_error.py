"""Los errores armados a mano deben traer `code` estable, además del mensaje."""
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import Usuario


def usuario(nombre):
    return Usuario.objects.create_user(
        username=nombre, email=f'{nombre}@t.cl', password='Clave12345')


class CodigosDeErrorTests(TestCase):
    def setUp(self):
        self.yo = usuario('yo')
        self.c = APIClient()
        self.c.force_authenticate(self.yo)

    def _verifica(self, r, estado, codigo):
        self.assertEqual(r.status_code, estado, r.content)
        self.assertEqual(r.data['code'], codigo)
        self.assertTrue(r.data['detail'])

    def test_recuperacion_sin_correo(self):
        r = APIClient().post('/api/auth/solicitar-recuperacion/', {}, format='json')
        self._verifica(r, 400, 'correo_requerido')

    def test_restablecer_sin_campos(self):
        r = APIClient().post('/api/auth/restablecer-password/', {}, format='json')
        self._verifica(r, 400, 'campos_obligatorios')

    def test_solicitud_de_amistad_a_si_mismo(self):
        r = self.c.post('/api/amistades/enviar-solicitud/', {'username': 'yo'}, format='json')
        self._verifica(r, 400, 'solicitud_a_si_mismo')

    def test_solicitud_a_usuario_inexistente(self):
        r = self.c.post('/api/amistades/enviar-solicitud/', {'username': 'nadie'}, format='json')
        self._verifica(r, 404, 'usuario_no_encontrado')

    def test_registrar_fcm_sin_token(self):
        r = self.c.post('/api/usuarios/registrar-fcm/', {}, format='json')
        self._verifica(r, 400, 'token_requerido')

    def test_cambiar_password_con_clave_actual_incorrecta(self):
        r = self.c.post('/api/usuarios/cambiar-password/',
                        {'password_actual': 'otra', 'password_nueva': 'NuevaClave123'}, format='json')
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn('code', r.data)
