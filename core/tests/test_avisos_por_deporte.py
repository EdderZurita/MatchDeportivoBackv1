"""Avisos push: la palabra (partido, carrera, actividad) sigue al deporte, y el aviso de
mensaje privado trae el nombre de quien escribe para poder abrir el chat al tocarlo."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Actividad, Amistad, Inscripcion, Usuario
from core.textos import texto_de_actividad


class TextoDeActividadTests(SimpleTestCase):
    def nombre(self, deporte):
        return texto_de_actividad(SimpleNamespace(deporte=deporte)).nombre

    def test_los_deportes_de_equipo_y_raqueta_son_partidos(self):
        for d in ['FUTBOL', 'BASKETBOL', 'PADEL', 'TENIS', 'VOLEIBOL']:
            self.assertEqual(self.nombre(d), 'partido', d)

    def test_running_es_carrera(self):
        self.assertEqual(self.nombre('RUNNING'), 'carrera')

    def test_otro_es_actividad(self):
        self.assertEqual(self.nombre('OTRO'), 'actividad')
        self.assertEqual(self.nombre(None), 'actividad')


class AvisosPorDeporteTests(TestCase):
    def setUp(self):
        self.org = Usuario.objects.create_user(username='org', email='o@t.cl', password='Clave12345', es_premium=True)
        self.jug = Usuario.objects.create_user(username='jug', email='j@t.cl', password='Clave12345')

    def actividad(self, deporte):
        act = Actividad.objects.create(
            organizador=self.org, titulo='Salida', deporte=deporte, direccion='C', comuna='S',
            latitud='-33.5', longitud='-70.6', cupos_totales=6,
            fecha_hora=timezone.now() + timedelta(days=2),
        )
        Inscripcion.objects.create(actividad=act, usuario=self.jug, estado='CONFIRMADA')
        return act

    def cancelar(self, deporte):
        act = self.actividad(deporte)
        c = APIClient()
        c.force_authenticate(self.org)
        with patch('core.views.actividades.enviar_notificacion_push') as push:
            r = c.delete(f'/api/actividades/{act.id}/')
        self.assertIn(r.status_code, (200, 204), r.content)
        return push.call_args.kwargs['titulo']

    def test_cancelar_un_partido_dice_partido_cancelado(self):
        self.assertEqual(self.cancelar('FUTBOL'), 'Partido cancelado: Salida')

    def test_cancelar_una_carrera_dice_carrera_cancelada(self):
        self.assertEqual(self.cancelar('RUNNING'), 'Carrera cancelada: Salida')

    def test_cancelar_otro_deporte_dice_actividad_cancelada(self):
        self.assertEqual(self.cancelar('OTRO'), 'Actividad cancelada: Salida')

    @patch('core.views._comun.enviar_notificacion_push')
    def test_mensaje_privado_trae_el_nombre_del_amigo(self, push):
        Amistad.objects.create(solicitante=self.org, receptor=self.jug, estado='ACEPTADA')
        c = APIClient()
        c.force_authenticate(self.org)
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post('/api/mensajes/', {'receptor': self.jug.id, 'contenido': 'Hola'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        data = push.call_args.kwargs['data']
        self.assertEqual(data['tipo'], 'MENSAJE_PRIVADO')
        self.assertEqual(data['amigo_id'], str(self.org.id))
        self.assertEqual(data['amigo_nombre'], 'org')
