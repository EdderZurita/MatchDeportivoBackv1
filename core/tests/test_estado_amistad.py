"""Perfil de otra persona: estado de amistad (GET /api/usuarios/<id>/)."""
from django.test import TestCase
from rest_framework.test import APIClient

from ..models import Amistad, Usuario


def crear(username):
    return Usuario.objects.create_user(username=username, email=f'{username}@correo.cl', password='Clave-segura-123')


class EstadoAmistadTests(TestCase):
    def setUp(self):
        self.ana = crear('ana')
        self.beto = crear('beto')
        self.client = APIClient()
        self.client.force_authenticate(self.ana)

    def estado(self, usuario):
        r = self.client.get(f'/api/usuarios/{usuario.id}/')
        self.assertEqual(r.status_code, 200)
        return r.json()['estado_amistad']

    def test_sin_relacion(self):
        self.assertEqual(self.estado(self.beto), 'NINGUNA')

    def test_mi_propio_perfil(self):
        self.assertEqual(self.estado(self.ana), 'YO')

    def test_solicitud_enviada(self):
        Amistad.objects.create(solicitante=self.ana, receptor=self.beto, estado='PENDIENTE')
        self.assertEqual(self.estado(self.beto), 'ENVIADA')

    def test_solicitud_recibida(self):
        Amistad.objects.create(solicitante=self.beto, receptor=self.ana, estado='PENDIENTE')
        self.assertEqual(self.estado(self.beto), 'RECIBIDA')

    def test_amigos_en_cualquier_sentido(self):
        Amistad.objects.create(solicitante=self.beto, receptor=self.ana, estado='ACEPTADA')
        self.assertEqual(self.estado(self.beto), 'AMIGOS')

    def test_rechazada_no_se_le_avisa_a_quien_la_envio(self):
        Amistad.objects.create(solicitante=self.ana, receptor=self.beto, estado='RECHAZADA')
        self.assertEqual(self.estado(self.beto), 'ENVIADA')
        self.client.force_authenticate(self.beto)
        self.assertEqual(self.estado(self.ana), 'NINGUNA')

    def test_el_listado_no_lo_incluye(self):
        r = self.client.get('/api/usuarios/')
        cuerpo = r.json()
        filas = cuerpo['results'] if isinstance(cuerpo, dict) else cuerpo
        self.assertTrue(filas)
        self.assertNotIn('estado_amistad', filas[0])
