"""Las valoraciones antiguas ya no se pueden crear, editar ni borrar, y solo se ven las propias."""
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import ValoracionJugador
from core.tests.test_caracterizacion import crear_actividad, crear_usuario


class ValoracionesCerradasTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.a = crear_usuario('a')
        self.b = crear_usuario('b')
        self.c = crear_usuario('c')
        self.act = crear_actividad(self.a)
        self.val = ValoracionJugador.objects.create(
            actividad=self.act, evaluador=self.a, evaluado=self.b, puntuacion=4)

    def test_no_se_puede_crear(self):
        self.client.force_authenticate(self.c)
        r = self.client.post('/api/valoraciones/', {
            'actividad': self.act.id, 'evaluado': self.b.id, 'puntuacion': 1}, format='json')
        self.assertEqual(r.status_code, 405)

    def test_no_se_puede_editar_ni_borrar_la_de_otro(self):
        self.client.force_authenticate(self.c)
        url = f'/api/valoraciones/{self.val.id}/'
        self.assertEqual(self.client.patch(url, {'puntuacion': 1}, format='json').status_code, 405)
        self.assertEqual(self.client.delete(url).status_code, 405)
        self.val.refresh_from_db()
        self.assertEqual(self.val.puntuacion, 4)

    def test_un_tercero_no_ve_la_valoracion(self):
        self.client.force_authenticate(self.c)
        r = self.client.get('/api/valoraciones/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data['results']), 0)
        self.assertEqual(self.client.get(f'/api/valoraciones/{self.val.id}/').status_code, 404)

    def test_evaluador_y_evaluado_la_ven(self):
        for u in (self.a, self.b):
            self.client.force_authenticate(u)
            self.assertEqual(len(self.client.get('/api/valoraciones/').data['results']), 1)
