"""Eliminar cuenta (POST /api/usuarios/eliminar-cuenta/)."""
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from ..flow_service import FlowService
from ..models import (
    Actividad,
    Amistad,
    Bloqueo,
    CodigoRecuperacion,
    DispositivoFCM,
    Inscripcion,
    Mensaje,
    RegistroActividad,
    Suscripcion,
    Usuario,
)

URL = '/api/usuarios/eliminar-cuenta/'
CLAVE = 'Clave-segura-123'
FLOW_OK = {'status': 1}


def crear_usuario(username, **extra):
    return Usuario.objects.create_user(
        username=username, email=f'{username}@correo.cl', password=CLAVE, **extra
    )


def crear_actividad(organizador, dias=3, **extra):
    datos = dict(
        titulo='Pichanga', organizador=organizador, deporte='FUTBOL',
        fecha_hora=timezone.now() + timedelta(days=dias), direccion='Cancha', comuna='Santiago',
        latitud=-33.45, longitud=-70.66, cupos_totales=2,
    )
    datos.update(extra)
    return Actividad.objects.create(**datos)


class EliminarCuentaTests(TestCase):
    def setUp(self):
        cache.clear()  # el tope de intentos vive en la caché y se compartiría entre tests
        self.client = APIClient()
        self.ana = crear_usuario('ana', first_name='Ana', telefono='+56911111111', biografia='hola')
        self.beto = crear_usuario('beto')
        self.client.force_authenticate(self.ana)

    def eliminar(self, clave=CLAVE):
        return self.client.post(URL, {'password': clave}, format='json')

    def test_requiere_autenticacion(self):
        r = APIClient().post(URL, {'password': CLAVE}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_clave_incorrecta(self):
        r = self.eliminar('otra')
        self.assertEqual(r.status_code, 400)
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.is_active)
        self.assertEqual(self.ana.username, 'ana')

    def test_anonimiza_y_no_permite_ingresar(self):
        r = self.eliminar()
        self.assertEqual(r.status_code, 200)
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.username, f'eliminado_{self.ana.id}')
        self.assertTrue(self.ana.email.endswith('@eliminado.invalid'))
        self.assertEqual(self.ana.first_name, '')
        self.assertIsNone(self.ana.telefono)
        self.assertIsNone(self.ana.biografia)
        self.assertFalse(self.ana.is_active)
        self.assertIsNotNone(self.ana.eliminada_en)
        self.assertFalse(self.ana.has_usable_password())
        r = APIClient().post('/api/auth/token/', {'username': 'ana', 'password': CLAVE}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_username_y_correo_quedan_libres(self):
        self.eliminar()
        crear_usuario('ana')
        self.assertEqual(Usuario.objects.filter(email='ana@correo.cl').count(), 1)

    def test_registro_rechaza_prefijo_reservado(self):
        r = APIClient().post('/api/auth/registro/', {
            'username': 'Eliminado_99', 'email': 'x@correo.cl', 'password': CLAVE,
            'fecha_nacimiento': '1990-01-01',
        }, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('username', r.json())

    def test_no_aparece_en_el_listado_de_usuarios(self):
        self.eliminar()
        self.client.force_authenticate(self.beto)
        r = self.client.get('/api/usuarios/')
        self.assertEqual(r.status_code, 200)
        cuerpo = r.json()
        filas = cuerpo['results'] if isinstance(cuerpo, dict) else cuerpo
        self.assertNotIn(self.ana.id, [f['id'] for f in filas])

    def test_cancela_partidos_futuros_y_avisa(self):
        futura = crear_actividad(self.ana)
        pasada = crear_actividad(self.ana, dias=-3)
        Inscripcion.objects.create(actividad=futura, usuario=self.beto, estado='CONFIRMADA')
        with patch('core.views._comun.enviar_notificacion_push') as push:
            with self.captureOnCommitCallbacks(execute=True):
                self.eliminar()
        futura.refresh_from_db()
        pasada.refresh_from_db()
        self.assertEqual(futura.estado, 'CANCELADA')
        self.assertNotEqual(pasada.estado, 'CANCELADA')
        self.assertEqual(push.call_count, 1)
        self.assertEqual(push.call_args.kwargs['usuario'], self.beto)

    def test_libera_su_cupo_en_partidos_ajenos(self):
        partido = crear_actividad(self.beto, cupos_totales=1)
        insc = Inscripcion.objects.create(actividad=partido, usuario=self.ana, estado='CONFIRMADA')
        self.eliminar()
        insc.refresh_from_db()
        self.assertEqual(insc.estado, 'CANCELADA')

    def test_borra_vinculos_personales_y_conserva_chat_de_partidos(self):
        partido = crear_actividad(self.beto)
        DispositivoFCM.objects.create(usuario=self.ana, token='tok')
        CodigoRecuperacion.objects.create(usuario=self.ana, codigo='123456')
        Amistad.objects.create(solicitante=self.ana, receptor=self.beto)
        Bloqueo.objects.create(bloqueador=self.beto, bloqueado=self.ana)
        Mensaje.objects.create(usuario=self.ana, receptor=self.beto, contenido='privado')
        Mensaje.objects.create(usuario=self.beto, receptor=self.ana, contenido='privado 2')
        Mensaje.objects.create(usuario=self.ana, actividad=partido, contenido='grupo')
        self.eliminar()
        self.assertFalse(DispositivoFCM.objects.filter(usuario=self.ana).exists())
        self.assertFalse(CodigoRecuperacion.objects.filter(usuario=self.ana).exists())
        self.assertFalse(Amistad.objects.exists())
        self.assertFalse(Bloqueo.objects.exists())
        self.assertEqual(Mensaje.objects.filter(receptor__isnull=False).count(), 0)
        self.assertEqual(Mensaje.objects.filter(actividad=partido).count(), 1)

    def test_quita_correo_y_usuario_de_los_logs(self):
        RegistroActividad.objects.create(
            usuario=self.ana, modulo='USUARIOS', nivel='INFO', accion='X',
            descripcion='ana@correo.cl inició sesión como ana (analía no cambia)',
        )
        self.eliminar()
        textos = ' '.join(RegistroActividad.objects.values_list('descripcion', flat=True))
        self.assertNotIn('ana@correo.cl', textos)
        self.assertNotIn('como ana ', textos)
        self.assertIn('CUENTA', ' '.join(RegistroActividad.objects.values_list('accion', flat=True)))

    def test_staff_no_puede_eliminarse(self):
        self.ana.is_staff = True
        self.ana.save()
        r = self.eliminar()
        self.assertEqual(r.status_code, 403)
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.is_active)


class EliminarCuentaPremiumTests(TestCase):
    def setUp(self):
        cache.clear()  # el tope de intentos vive en la caché y se compartiría entre tests
        self.client = APIClient()
        self.ana = crear_usuario('ana', es_premium=True)
        self.client.force_authenticate(self.ana)
        self.sus = Suscripcion.objects.create(
            usuario=self.ana, flow_customer_id='cus_1', flow_subscription_id='sub_1', estado='ACTIVA',
        )

    def test_cancela_en_flow_de_inmediato_y_borra_el_cliente(self):
        with patch.object(FlowService, 'cancelar_suscripcion', return_value=FLOW_OK) as cancela, \
             patch.object(FlowService, 'eliminar_cliente', return_value=FLOW_OK) as borra:
            r = self.client.post(URL, {'password': CLAVE}, format='json')
        self.assertEqual(r.status_code, 200)
        cancela.assert_called_once_with('sub_1', al_final_del_periodo=False)
        borra.assert_called_once_with('cus_1')
        self.sus.refresh_from_db()
        self.assertEqual(self.sus.estado, 'CANCELADA')
        self.assertIsNone(self.sus.flow_customer_id)
        self.ana.refresh_from_db()
        self.assertFalse(self.ana.es_premium)

    def test_si_flow_falla_no_se_borra_nada(self):
        with patch.object(FlowService, 'cancelar_suscripcion', return_value={'code': 105, 'message': 'x'}), \
             patch.object(FlowService, 'eliminar_cliente') as borra:
            r = self.client.post(URL, {'password': CLAVE}, format='json')
        self.assertEqual(r.status_code, 502)
        borra.assert_not_called()
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.is_active)
        self.assertEqual(self.ana.username, 'ana')
        self.sus.refresh_from_db()
        self.assertEqual(self.sus.estado, 'ACTIVA')

    def test_suscripcion_ya_cancelada_no_llama_a_cancelar(self):
        self.sus.estado = 'CANCELADA'
        self.sus.save()
        with patch.object(FlowService, 'cancelar_suscripcion') as cancela, \
             patch.object(FlowService, 'eliminar_cliente', return_value=FLOW_OK):
            r = self.client.post(URL, {'password': CLAVE}, format='json')
        self.assertEqual(r.status_code, 200)
        cancela.assert_not_called()
