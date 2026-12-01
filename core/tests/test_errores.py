"""Errores de la API: frases claras en español neutro y código estable (core/errores.py)."""
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from rest_framework import exceptions, serializers
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from ..errores import manejador_de_errores, traducir_texto
from ..models import Usuario


def crear(username, **extra):
    return Usuario.objects.create_user(
        username=username, email=f'{username}@correo.cl', password='Clave-segura-123', **extra,
    )


class ErroresDeLaApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.ana = crear('ana')

    def assert_error(self, respuesta, estado, mensaje, codigo):
        self.assertEqual(respuesta.status_code, estado)
        datos = respuesta.json()
        self.assertEqual(datos['detail'], mensaje)
        self.assertEqual(datos['code'], codigo)

    def test_sin_sesion(self):
        r = self.client.get('/api/amistades/solicitudes-recibidas/')
        self.assert_error(r, 401, 'Tu sesión expiró. Vuelve a iniciar sesión.', 'sesion_expirada')

    def test_token_invalido(self):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer esto-no-es-un-token')
        r = self.client.get('/api/amistades/solicitudes-recibidas/')
        self.assert_error(r, 401, 'Tu sesión expiró. Vuelve a iniciar sesión.', 'sesion_expirada')

    def test_renovar_token_de_cuenta_inactiva_ya_no_sale_en_ingles(self):
        refresh = str(RefreshToken.for_user(self.ana))
        Usuario.objects.filter(pk=self.ana.pk).update(is_active=False)
        r = self.client.post('/api/auth/token/refresh/', {'refresh': refresh}, format='json')
        self.assert_error(r, 401, 'Tu sesión expiró. Vuelve a iniciar sesión.', 'sesion_expirada')

    def test_login_con_clave_incorrecta(self):
        r = self.client.post('/api/auth/token/', {'username': 'ana', 'password': 'otra'}, format='json')
        self.assert_error(r, 401, 'Usuario o contraseña incorrectos.', 'credenciales_invalidas')

    def test_no_encontrado(self):
        self.client.force_authenticate(self.ana)
        r = self.client.get('/api/actividades/999999/')
        self.assert_error(r, 404, 'No encontramos lo que buscabas.', 'no_encontrado')

    def test_metodo_no_permitido(self):
        self.client.force_authenticate(self.ana)
        r = self.client.delete('/api/actividades/')
        self.assert_error(r, 405, 'Esta acción no está disponible.', 'accion_no_disponible')

    def test_sin_permiso_de_staff(self):
        self.client.force_authenticate(self.ana)
        r = self.client.get('/api/admin/logs/')
        self.assert_error(r, 403, 'No tienes permiso para hacer esto.', 'sin_permiso')

    def test_pagina_inexistente(self):
        self.client.force_authenticate(self.ana)
        r = self.client.get('/api/actividades/?page=999')
        self.assert_error(r, 404, 'No hay más resultados.', 'pagina_invalida')


class ManejadorTests(SimpleTestCase):
    def datos(self, exc):
        respuesta = manejador_de_errores(exc, {'view': None})
        return respuesta.data

    def test_se_respeta_el_mensaje_propio_de_permiso(self):
        datos = self.datos(exceptions.PermissionDenied('Solo el organizador puede editar esta actividad.'))
        self.assertEqual(datos['detail'], 'Solo el organizador puede editar esta actividad.')
        self.assertEqual(datos['code'], 'sin_permiso')

    def test_limite_de_frecuencia_indica_cuanto_esperar(self):
        datos = self.datos(exceptions.Throttled(wait=29.2))
        self.assertEqual(datos['code'], 'demasiados_intentos')
        self.assertEqual(datos['espera_segundos'], 30)
        self.assertNotIn('throttled', datos['detail'].lower())

    def test_errores_de_campo_conservan_su_forma_y_se_traducen(self):
        class Formulario(serializers.Serializer):
            nombre = serializers.CharField(max_length=5)
            edad = serializers.IntegerField()
            correo = serializers.EmailField()

        f = Formulario(data={'nombre': 'demasiado largo', 'edad': 'abc'})
        with self.assertRaises(exceptions.ValidationError) as ctx:
            f.is_valid(raise_exception=True)
        datos = self.datos(ctx.exception)
        self.assertEqual(datos['nombre'], ['No puede tener más de 5 caracteres.'])
        self.assertEqual(datos['edad'], ['El valor ingresado no es válido.'])
        self.assertEqual(datos['correo'], ['Este dato es obligatorio.'])
        self.assertNotIn('code', datos)

    def test_mensaje_propio_de_validacion_no_se_toca(self):
        exc = exceptions.ValidationError({'fecha_hora': ['La fecha y hora del partido no puede ser en el pasado.']})
        self.assertEqual(self.datos(exc)['fecha_hora'], ['La fecha y hora del partido no puede ser en el pasado.'])

    def test_validacion_con_detail_recibe_codigo(self):
        datos = self.datos(exceptions.ValidationError({'detail': 'No puedes calificarte a ti mismo.'}))
        self.assertEqual(datos['detail'], 'No puedes calificarte a ti mismo.')
        self.assertEqual(datos['code'], 'datos_invalidos')

    def test_traducir_texto_deja_igual_lo_que_no_es_de_drf(self):
        self.assertEqual(traducir_texto('Ese nombre de usuario no está disponible.'),
                         'Ese nombre de usuario no está disponible.')
