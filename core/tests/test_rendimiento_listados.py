"""Rendimiento de los listados: la cantidad de consultas no debe crecer con la cantidad de partidos.

Antes, cada partido hacía su propia consulta para contar cupos (y "mis actividades"
además una por organizador), así que Lista, Mapa y Mis partidos se volvían lentos a
medida que había más partidos. Estas pruebas fijan que:
  * el número de consultas es el mismo con 3 que con 12 partidos;
  * los cupos disponibles siguen siendo correctos;
  * "mis actividades" y "mis inscripciones" tienen un tope de resultados.
"""
from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Actividad, Calificacion, Inscripcion, Usuario


def usuario(nombre, **kw):
    return Usuario.objects.create_user(
        username=nombre, email=f'{nombre}@t.cl', password='Clave12345', **kw)


class ListadosRendimientoTests(TestCase):
    def setUp(self):
        self.org = usuario('org', es_premium=True)
        self.yo = usuario('yo', es_premium=True)
        self.jugadores = [usuario(f'j{i}') for i in range(3)]
        self.client = APIClient()
        self.client.force_authenticate(self.yo)
        self._n = 0

    def _partido(self, organizador=None, confirmados=2, cupos_totales=4, **extra):
        self._n += 1
        datos = dict(
            titulo=f'Partido {self._n}', deporte='FUTBOL', direccion='Cancha', comuna='Santiago',
            latitud='-33.4', longitud='-70.6', cupos_totales=cupos_totales,
            fecha_hora=timezone.now() + timedelta(days=1, minutes=self._n),
        )
        datos.update(extra)
        act = Actividad.objects.create(organizador=organizador or self.org, **datos)
        for j in self.jugadores[:confirmados]:
            Inscripcion.objects.create(actividad=act, usuario=j, estado='CONFIRMADA')
        return act

    def _consultas(self, url):
        with CaptureQueriesContext(connection) as ctx:
            r = self.client.get(url)
        self.assertEqual(r.status_code, 200, r.content)
        return len(ctx), r

    def _items(self, r):
        return r.data['results'] if isinstance(r.data, dict) and 'results' in r.data else r.data

    # ---------- /api/actividades/ ----------
    def test_lista_general_no_crece_con_mas_partidos(self):
        for _ in range(3):
            self._partido()
        pocas, _ = self._consultas('/api/actividades/')
        for _ in range(9):
            self._partido()
        muchas, r = self._consultas('/api/actividades/')
        self.assertEqual(pocas, muchas)
        self.assertEqual(len(self._items(r)), 12)

    def test_lista_general_cupos_disponibles_correctos(self):
        self._partido(confirmados=2, cupos_totales=4, titulo='Con 1 libre')
        self._partido(confirmados=2, cupos_totales=3, titulo='Lleno')
        # una inscripción pendiente no ocupa cupo
        extra = self._partido(confirmados=0, cupos_totales=5, titulo='Solo pendiente')
        Inscripcion.objects.create(actividad=extra, usuario=self.jugadores[0], estado='PENDIENTE')
        _, r = self._consultas('/api/actividades/')
        por_titulo = {a['titulo']: a['cupos_disponibles'] for a in self._items(r)}
        self.assertEqual(por_titulo, {'Con 1 libre': 1, 'Lleno': 0, 'Solo pendiente': 4})

    def test_detalle_de_un_partido_sigue_dando_los_cupos(self):
        act = self._partido(confirmados=2, cupos_totales=6)
        _, r = self._consultas(f'/api/actividades/{act.id}/')
        self.assertEqual(r.data['cupos_disponibles'], 3)  # 6 - organizador - 2 confirmados

    # ---------- /api/actividades/mis-actividades/ ----------
    def test_mis_actividades_no_crece_y_cupos_correctos(self):
        for _ in range(3):
            self._partido(organizador=self.yo)
        pocas, _ = self._consultas('/api/actividades/mis-actividades/')
        for _ in range(9):
            self._partido(organizador=self.yo)
        muchas, r = self._consultas('/api/actividades/mis-actividades/')
        self.assertEqual(pocas, muchas)
        items = self._items(r)
        self.assertEqual(len(items), 12)
        self.assertTrue(all(a['cupos_disponibles'] == 1 for a in items))
        self.assertTrue(all(a['organizador_nombre'] == 'yo' for a in items))

    def test_mis_actividades_tiene_tope_y_devuelve_las_mas_recientes(self):
        for _ in range(5):
            self._partido(organizador=self.yo)
        with patch('core.views.actividades.LIMITE_MIS_LISTADOS', 3):
            _, r = self._consultas('/api/actividades/mis-actividades/')
        items = self._items(r)
        self.assertEqual(len(items), 3)
        fechas = [a['fecha_hora'] for a in items]
        self.assertEqual(fechas, sorted(fechas, reverse=True))
        self.assertEqual(items[0]['titulo'], 'Partido 5')

    # ---------- /api/actividades/mis-inscripciones/ ----------
    def test_mis_inscripciones_no_crece_y_conserva_estado_y_cupos(self):
        def inscribirme(estado):
            act = self._partido(confirmados=2, cupos_totales=5)
            Inscripcion.objects.create(actividad=act, usuario=self.yo, estado=estado)

        for _ in range(3):
            inscribirme('CONFIRMADA')
        pocas, _ = self._consultas('/api/actividades/mis-inscripciones/')
        for _ in range(4):
            inscribirme('CONFIRMADA')
        for _ in range(4):
            inscribirme('PENDIENTE')
        muchas, r = self._consultas('/api/actividades/mis-inscripciones/')
        self.assertEqual(pocas, muchas)
        items = self._items(r)
        self.assertEqual(len(items), 11)
        estados = sorted(a['mi_estado_inscripcion'] for a in items)
        self.assertEqual(estados, ['CONFIRMADA'] * 7 + ['PENDIENTE'] * 4)
        # organizador + 2 jugadores confirmados (+ yo si estoy CONFIRMADA)
        for a in items:
            esperado = 5 - 1 - (3 if a['mi_estado_inscripcion'] == 'CONFIRMADA' else 2)
            self.assertEqual(a['cupos_disponibles'], esperado)

    def test_mis_inscripciones_tiene_tope(self):
        for _ in range(4):
            act = self._partido()
            Inscripcion.objects.create(actividad=act, usuario=self.yo, estado='CONFIRMADA')
        with patch('core.views.actividades.LIMITE_MIS_LISTADOS', 2):
            _, r = self._consultas('/api/actividades/mis-inscripciones/')
        self.assertEqual(len(self._items(r)), 2)

    # ---------- /api/actividades/recomendadas/ ----------
    def test_recomendadas_no_crece_excluye_llenos_y_conserva_cupos(self):
        for _ in range(3):
            self._partido()
        pocas, _ = self._consultas('/api/actividades/recomendadas/')
        for _ in range(9):
            self._partido()
        lleno = self._partido(confirmados=2, cupos_totales=3, titulo='Lleno')
        muchas, r = self._consultas('/api/actividades/recomendadas/')
        self.assertEqual(pocas, muchas)
        items = self._items(r)
        self.assertEqual(len(items), 12)
        self.assertNotIn(lleno.id, [a['id'] for a in items])
        self.assertTrue(all(a['cupos_disponibles'] == 1 for a in items))
        self.assertTrue(all('porcentaje_match' in a for a in items))

    def test_recomendadas_excluye_mis_partidos_y_en_los_que_ya_estoy(self):
        propio = self._partido(organizador=self.yo, titulo='Mío')
        ya = self._partido(titulo='Ya inscrito')
        Inscripcion.objects.create(actividad=ya, usuario=self.yo, estado='CONFIRMADA')
        libre = self._partido(titulo='Libre')
        _, r = self._consultas('/api/actividades/recomendadas/')
        ids = [a['id'] for a in self._items(r)]
        self.assertEqual(ids, [libre.id])
        self.assertNotIn(propio.id, ids)

    def test_recomendadas_la_reputacion_del_organizador_pesa_igual_que_antes(self):
        """El puntaje de afinidad debe ser el mismo que con la reputación calculada una a una."""
        from core.views import _calcular_afinidad_partido

        mala = usuario('mala_rep', es_premium=True)
        buena = usuario('buena_rep', es_premium=True)
        previo = self._partido(organizador=self.org, titulo='Previo')
        for i, org in enumerate((mala, buena)):
            for j, puntaje in zip(self.jugadores, ((1, 2, 1), (5, 5, 4))[i]):
                act = self._partido(organizador=org, confirmados=0, titulo=f'Hist {org.username} {j.id}')
                Calificacion.objects.create(evaluador=j, evaluado=org, actividad=act, puntuacion=puntaje)
        _, r = self._consultas('/api/actividades/recomendadas/')
        items = {a['id']: a for a in self._items(r)}
        escala = {'PRINCIPIANTE': 1, 'INTERMEDIO': 2, 'AVANZADO': 3}
        for act in Actividad.objects.select_related('organizador').filter(id__in=items):
            esperado = _calcular_afinidad_partido(
                act, self.yo.deporte_favorito, self.yo.comuna,
                escala.get(str(self.yo.nivel_habilidad).upper(), 2), escala)
            self.assertEqual(items[act.id]['porcentaje_match'], esperado, act.titulo)
        punt = {a['titulo']: a['porcentaje_match'] for a in items.values()}
        self.assertGreater(punt['Hist buena_rep %d' % self.jugadores[0].id], punt['Hist mala_rep %d' % self.jugadores[0].id])
        self.assertIn(previo.id, items)
