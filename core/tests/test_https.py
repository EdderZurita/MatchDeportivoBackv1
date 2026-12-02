"""RNF-4: con FORZAR_HTTPS activo, el HTTP se redirige a HTTPS y /health/ queda libre."""
from django.test import SimpleTestCase, override_settings


@override_settings(
    SECURE_SSL_REDIRECT=True,
    SECURE_REDIRECT_EXEMPT=[r'^health/$'],
    SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
    SECURE_HSTS_SECONDS=3600,
    ALLOWED_HOSTS=['testserver'],
)
class ForzarHttpsTests(SimpleTestCase):
    def test_http_se_redirige_a_https(self):
        r = self.client.get('/api/auth/token/')
        self.assertEqual(r.status_code, 301)
        self.assertTrue(r['Location'].startswith('https://'))

    def test_health_no_se_redirige(self):
        r = self.client.get('/health/')
        self.assertEqual(r.status_code, 200)

    def test_tras_el_proxy_https_responde_con_hsts(self):
        r = self.client.get('/health/', HTTP_X_FORWARDED_PROTO='https')
        self.assertEqual(r.status_code, 200)
        self.assertIn('max-age=3600', r['Strict-Transport-Security'])

    def test_por_defecto_esta_apagado(self):
        from django.conf import settings
        with override_settings():
            self.assertFalse(getattr(settings, 'FORZAR_HTTPS', False))
