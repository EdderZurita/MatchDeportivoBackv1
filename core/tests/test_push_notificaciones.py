"""Avisos push: quién recibe qué, y que se envíen una sola vez.

El envío real a Firebase se reemplaza por un doble; se comprueba a quién se le
avisa y con qué tipo de evento. Los push salen al confirmar la transacción
(`transaction.on_commit`), por eso las pruebas ejecutan esos callbacks.
"""
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Actividad, Amistad, Inscripcion, Usuario


def usuario(nombre, **kw):
    return Usuario.objects.create_user(
        username=nombre, email=f'{nombre}@t.cl', password='Clave12345', **kw)


def tipos(mock):
    return [c.kwargs['data']['tipo'] for c in mock.call_args_list]


class PushPartidosTests(TestCase):
    def setUp(self):
        self.org = usuario('org', es_premium=True)
        self.jug = usuario('jug')
        self.act = Actividad.objects.create(
            organizador=self.org, titulo='Pichanga', deporte='FUTBOL', direccion='C',
            comuna='S', latitud='-33.5', longitud='-70.6', cupos_totales=6,
            fecha_hora=timezone.now() + timedelta(days=2),
        )
        self.client = APIClient()
        self.client.force_authenticate(self.jug)

    @patch('core.views._comun.enviar_notificacion_push')
    def test_solicitar_unirse_avisa_al_organizador_una_vez(self, push):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(f'/api/actividades/{self.act.id}/inscribirse/')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(push.call_count, 1)
        self.assertEqual(push.call_args.kwargs['usuario'], self.org)
        self.assertEqual(tipos(push), ['SOLICITUD_RECIBIDA'])

    @patch('core.views._comun.enviar_notificacion_push')
    def test_solicitud_repetida_no_vuelve_a_avisar(self, push):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f'/api/actividades/{self.act.id}/inscribirse/')
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(f'/api/actividades/{self.act.id}/inscribirse/')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(push.call_count, 1)

    @patch('core.views._comun.enviar_notificacion_push')
    def test_abandonar_avisa_al_organizador(self, push):
        Inscripcion.objects.create(actividad=self.act, usuario=self.jug, estado='CONFIRMADA')
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(f'/api/actividades/{self.act.id}/abandonar/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(push.call_count, 1)
        self.assertEqual(push.call_args.kwargs['usuario'], self.org)
        self.assertEqual(tipos(push), ['PARTICIPANTE_ABANDONO'])


class PushAmistadTests(TestCase):
    def setUp(self):
        self.a = usuario('ana')
        self.b = usuario('beto')

    @patch('core.views._comun.enviar_notificacion_push')
    def test_enviar_solicitud_avisa_al_receptor(self, push):
        c = APIClient()
        c.force_authenticate(self.a)
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post('/api/amistades/enviar-solicitud/', {'username': 'beto'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(push.call_count, 1)
        self.assertEqual(push.call_args.kwargs['usuario'], self.b)
        self.assertEqual(tipos(push), ['AMISTAD_SOLICITUD'])

    @patch('core.views._comun.enviar_notificacion_push')
    def test_solicitud_duplicada_no_avisa_dos_veces(self, push):
        c = APIClient()
        c.force_authenticate(self.a)
        with self.captureOnCommitCallbacks(execute=True):
            c.post('/api/amistades/enviar-solicitud/', {'username': 'beto'}, format='json')
            r = c.post('/api/amistades/enviar-solicitud/', {'username': 'beto'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(push.call_count, 1)

    @patch('core.views._comun.enviar_notificacion_push')
    def test_aceptar_avisa_a_quien_envio_la_solicitud(self, push):
        sol = Amistad.objects.create(solicitante=self.a, receptor=self.b, estado='PENDIENTE')
        c = APIClient()
        c.force_authenticate(self.b)
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post('/api/amistades/responder-solicitud/',
                       {'solicitud_id': sol.id, 'accion': 'ACEPTAR'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(push.call_count, 1)
        self.assertEqual(push.call_args.kwargs['usuario'], self.a)
        self.assertEqual(tipos(push), ['AMISTAD_ACEPTADA'])

    @patch('core.views.actividades.enviar_notificacion_push')
    def test_rechazar_no_envia_push(self, push):
        sol = Amistad.objects.create(solicitante=self.a, receptor=self.b, estado='PENDIENTE')
        c = APIClient()
        c.force_authenticate(self.b)
        with self.captureOnCommitCallbacks(execute=True):
            c.post('/api/amistades/responder-solicitud/',
                   {'solicitud_id': sol.id, 'accion': 'RECHAZAR'}, format='json')
        push.assert_not_called()


class PushChatTests(TestCase):
    def setUp(self):
        self.org = usuario('org', es_premium=True)
        self.a = usuario('ana')
        self.b = usuario('beto')
        self.fuera = usuario('fuera')
        self.act = Actividad.objects.create(
            organizador=self.org, titulo='Pichanga', deporte='FUTBOL', direccion='C',
            comuna='S', latitud='-33.5', longitud='-70.6', cupos_totales=6,
            fecha_hora=timezone.now() + timedelta(days=2),
        )
        Inscripcion.objects.create(actividad=self.act, usuario=self.a, estado='CONFIRMADA')
        Inscripcion.objects.create(actividad=self.act, usuario=self.b, estado='CONFIRMADA')
        Inscripcion.objects.create(actividad=self.act, usuario=self.fuera, estado='PENDIENTE')

    @patch('core.views._comun.enviar_notificacion_push')
    def test_mensaje_de_actividad_avisa_a_los_demas_participantes(self, push):
        c = APIClient()
        c.force_authenticate(self.a)
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post('/api/mensajes/', {'actividad': self.act.id, 'contenido': 'Llego en 5'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        avisados = {call.kwargs['usuario'].username for call in push.call_args_list}
        self.assertEqual(avisados, {'org', 'beto'})  # no el autor, no el pendiente
        self.assertEqual(set(tipos(push)), {'MENSAJE_ACTIVIDAD'})

    @patch('core.views._comun.enviar_notificacion_push')
    def test_mensaje_privado_avisa_solo_al_receptor(self, push):
        Amistad.objects.create(solicitante=self.a, receptor=self.b, estado='ACEPTADA')
        c = APIClient()
        c.force_authenticate(self.a)
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post('/api/mensajes/', {'receptor': self.b.id, 'contenido': 'Hola'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(push.call_count, 1)
        self.assertEqual(push.call_args.kwargs['usuario'], self.b)
        self.assertEqual(tipos(push), ['MENSAJE_PRIVADO'])
