"""La ficha de usuario del admin debe abrirse y mostrar la reputación sin permitir editarla."""
from django.test import TestCase

from core.models import Usuario


class AdminUsuarioTests(TestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_superuser(
            username='root', email='root@t.cl', password='Clave12345')
        self.otro = Usuario.objects.create_user(
            username='ana', email='ana@t.cl', password='Clave12345')
        self.client.force_login(self.admin)

    def test_lista_de_usuarios_abre(self):
        r = self.client.get('/admin/core/usuario/')
        self.assertEqual(r.status_code, 200)

    def test_ficha_de_usuario_abre_y_muestra_reputacion(self):
        r = self.client.get(f'/admin/core/usuario/{self.otro.id}/change/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'reputacion_promedio')

    def test_la_reputacion_no_es_un_campo_editable(self):
        r = self.client.get(f'/admin/core/usuario/{self.otro.id}/change/')
        self.assertNotIn('reputacion_promedio', r.context['adminform'].form.fields)
