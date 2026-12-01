"""Alta de cliente en Flow: el externalId no debe repetirse entre altas del mismo usuario."""
from unittest.mock import patch

from django.test import TestCase

from core.flow_service import FlowService
from core.models import Usuario


class CrearClienteFlowTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user(
            username='flowuser', email='flow@example.com', password='Clave12345!'
        )

    def _external_ids(self, veces):
        with patch.object(
            FlowService, '_enviar_peticion', return_value={'customerId': 'cus_x'}
        ) as enviar:
            for _ in range(veces):
                FlowService.crear_cliente(self.usuario)
        return [llamada.args[1]['externalId'] for llamada in enviar.call_args_list]

    def test_external_id_incluye_el_id_del_usuario(self):
        (external_id,) = self._external_ids(1)
        self.assertTrue(external_id.startswith(f'{self.usuario.id}-'), external_id)

    def test_dos_altas_del_mismo_usuario_no_repiten_external_id(self):
        # Antes era siempre str(usuario.id): la segunda alta fallaba en Flow con
        # "There is a customer with this externalId".
        primero, segundo = self._external_ids(2)
        self.assertNotEqual(primero, segundo)

    def test_se_envia_al_endpoint_de_crear_cliente(self):
        with patch.object(
            FlowService, '_enviar_peticion', return_value={'customerId': 'cus_x'}
        ) as enviar:
            FlowService.crear_cliente(self.usuario)
        self.assertEqual(enviar.call_args.args[0], 'customer/create')
        self.assertEqual(enviar.call_args.args[1]['email'], 'flow@example.com')
