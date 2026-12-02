"""Opiniones del partido: promedio y cantidad en cada partido, y reseñas de solo lectura/creación.

Antes las reseñas se guardaban pero ninguna pantalla las mostraba, y cualquier persona con
sesión podía editar o borrar la reseña de otra.
"""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Inscripcion, ResenaActividad
from core.tests.test_caracterizacion import crear_actividad, crear_usuario


def resultados(respuesta):
    datos = respuesta.data
    return datos['results'] if isinstance(datos, dict) and 'results' in datos else datos


class OpinionesEnElPartidoTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.org = crear_usuario('org')
        self.a = crear_usuario('a')
        self.b = crear_usuario('b')
        self.c = crear_usuario('c')
        self.pasado = timezone.now() - timedelta(hours=3)
        self.act = crear_actividad(self.org, fecha_hora=self.pasado, cupos_totales=6)
        for u in (self.a, self.b, self.c):
            Inscripcion.objects.create(actividad=self.act, usuario=u, estado='CONFIRMADA')
        self.client.force_authenticate(self.a)

    def resena(self, usuario, puntos, texto='Buen partido'):
        return ResenaActividad.objects.create(
            actividad=self.act, usuario=usuario, puntuacion=puntos, comentario=texto)

    def test_partido_sin_opiniones_no_inventa_promedio(self):
        r = self.client.get(f'/api/actividades/{self.act.id}/')
        self.assertEqual(r.data['resenas_total'], 0)
        self.assertIsNone(r.data['resenas_promedio'])

    def test_promedio_y_total_en_el_detalle(self):
        self.resena(self.a, 5)
        self.resena(self.b, 4)
        self.resena(self.c, 4)
        r = self.client.get(f'/api/actividades/{self.act.id}/')
        self.assertEqual(r.data['resenas_total'], 3)
        self.assertEqual(r.data['resenas_promedio'], 4.3)

    def test_promedio_y_total_en_el_listado(self):
        self.resena(self.a, 5)
        self.resena(self.b, 3)
        r = self.client.get('/api/actividades/')
        partido = next(p for p in resultados(r) if p['id'] == self.act.id)
        self.assertEqual(partido['resenas_total'], 2)
        self.assertEqual(partido['resenas_promedio'], 4.0)

    def test_las_opiniones_no_alteran_los_cupos_disponibles(self):
        # 6 cupos - 1 organizador - 3 confirmados = 2, con o sin opiniones.
        antes = self.client.get(f'/api/actividades/{self.act.id}/').data['cupos_disponibles']
        self.resena(self.a, 5)
        self.resena(self.b, 4)
        despues = self.client.get(f'/api/actividades/{self.act.id}/').data['cupos_disponibles']
        self.assertEqual(antes, 2)
        self.assertEqual(despues, 2)

    def test_listado_de_opiniones_trae_la_mas_reciente_primero_con_el_autor(self):
        self.resena(self.a, 5, 'Primera')
        self.resena(self.b, 4, 'Segunda')
        r = self.client.get(f'/api/resenas/?actividad={self.act.id}')
        filas = resultados(r)
        self.assertEqual([f['comentario'] for f in filas], ['Segunda', 'Primera'])
        self.assertEqual(filas[0]['usuario_nombre'], 'b')

    def test_no_se_pueden_editar_ni_borrar_opiniones(self):
        ajena = self.resena(self.b, 5)
        self.assertEqual(self.client.patch(f'/api/resenas/{ajena.id}/', {'puntuacion': 1}, format='json').status_code, 405)
        self.assertEqual(self.client.put(f'/api/resenas/{ajena.id}/', {}, format='json').status_code, 405)
        self.assertEqual(self.client.delete(f'/api/resenas/{ajena.id}/').status_code, 405)
        ajena.refresh_from_db()
        self.assertEqual(ajena.puntuacion, 5)

    def test_se_puede_crear_una_opinion_y_cuenta_en_el_promedio(self):
        r = self.client.post('/api/resenas/', {
            'actividad': self.act.id, 'puntuacion': 4, 'comentario': 'Muy bien'}, format='json')
        self.assertEqual(r.status_code, 201)
        detalle = self.client.get(f'/api/actividades/{self.act.id}/')
        self.assertEqual(detalle.data['resenas_total'], 1)
        self.assertEqual(detalle.data['resenas_promedio'], 4.0)

    def test_el_comentario_es_opcional(self):
        sin_campo = self.client.post('/api/resenas/', {'actividad': self.act.id, 'puntuacion': 5}, format='json')
        self.assertEqual(sin_campo.status_code, 201, sin_campo.content)
        self.assertEqual(sin_campo.data['comentario'], '')
