"""Suscripciones Premium: alta con Flow, retorno de tarjeta, estado y cancelación."""
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from ..errores import error_api
from ..flow_service import FlowService
from ..models import (
    Suscripcion,
)
from ..serializers import (
    SuscripcionSerializer,
)
from ..utils import fin_del_periodo_pagado, registrar_log

logger = logging.getLogger(__name__)


# ==========================================
# 8. SUSCRIPCIONES PREMIUM (RF-22, RF-23, RF-24)
# ==========================================
class SuscripcionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Consulta de suscripciones (solo lectura).

    SEGURIDAD (hotfix C1): antes existian `activar` y `cancelar` manuales y el
    viewset era escribible, lo que permitia obtener Premium gratis. La unica via
    para activar es el retorno verificado de Flow (RetornoRegistroTarjetaView) y
    para cancelar, CancelarSuscripcionView.
    """
    serializer_class = SuscripcionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            return Suscripcion.objects.all()
        return Suscripcion.objects.filter(usuario=user)


# ====================================================
# PASARELA FLOW (RF-22, RF-23, RF-24)
# ====================================================
class IniciarSuscripcionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        usuario = request.user

        suscripcion, _ = Suscripcion.objects.get_or_create(usuario=usuario)

        if suscripcion.estado == 'ACTIVA' and usuario.es_premium:
            return Response(
                {'detail': 'Ya posees una suscripción Premium activa.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if (suscripcion.estado == 'CANCELADA' and usuario.es_premium
                and suscripcion.fecha_vencimiento and suscripcion.fecha_vencimiento > timezone.now()):
            return Response(
                {'detail': 'Tu Premium sigue vigente hasta el final del período pagado. '
                           'Podrás suscribirte de nuevo cuando termine.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        customer_id = suscripcion.flow_customer_id
        if not customer_id or customer_id.startswith('usr_'):
            res_cliente = FlowService.crear_cliente(usuario)
            customer_id = res_cliente.get('customerId')
            if not customer_id:
                error_msg = res_cliente.get('message', str(res_cliente))
                registrar_log(
                    accion='FLOW_ERROR_CREAR_CLIENTE',
                    descripcion=f'Fallo al registrar cliente Flow para {usuario.username}: {error_msg}',
                    modulo='PAGOS',
                    nivel='ERROR',
                    usuario=usuario,
                    request=request
                )
                return Response(
                    {
                        'detail': f'Error Flow al registrar cliente: {error_msg}',
                        'flow_error': res_cliente
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            suscripcion.flow_customer_id = customer_id
            suscripcion.save()

        url_retorno = f"{settings.BASE_URL_BACKEND}/api/pagos/retorno-tarjeta/"
        res_tarjeta = FlowService.iniciar_registro_tarjeta(customer_id, url_retorno)

        url_pago = res_tarjeta.get('url')
        token = res_tarjeta.get('token')

        if not url_pago or not token:
            error_tarjeta = res_tarjeta.get('message', str(res_tarjeta))
            registrar_log(
                accion='FLOW_ERROR_REGISTRO_TARJETA',
                descripcion=f'Flow no generó pasarela para {usuario.username}: {error_tarjeta}',
                modulo='PAGOS',
                nivel='ERROR',
                usuario=usuario,
                request=request
            )
            return Response(
                {
                    'detail': f'Flow no generó la pasarela: {error_tarjeta}',
                    'flow_error': res_tarjeta
                },
                status=status.HTTP_502_BAD_GATEWAY
            )

        suscripcion.flow_token = token
        suscripcion.estado = 'PENDIENTE'
        suscripcion.save()

        registrar_log(
            accion='SUSCRIPCION_INICIADA',
            descripcion=f'Usuario {usuario.username} abrió la pasarela Webpay/Flow con token: {token[:12]}...',
            modulo='PAGOS',
            nivel='INFO',
            usuario=usuario,
            request=request
        )

        return Response({
            'url': f"{url_pago}?token={token}",
            'token': token
        }, status=status.HTTP_200_OK)


class RetornoRegistroTarjetaView(APIView):
    """
    Endpoint al que Flow redirige al usuario tras completar el registro en Webpay.
    """
    permission_classes = [permissions.AllowAny]

    HTML_EXITO = """
        <!DOCTYPE html>
        <html lang="es">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>MatchDeportivo Premium</title>
            <style>
                body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; background-color: #f7f9fa; }
                .card { background: white; padding: 32px; border-radius: 16px; box-shadow: 0 4px 20px rgba(0,0,0,0.08); text-align: center; max-width: 400px; margin: 16px; }
                .icon { font-size: 56px; color: #2e7d32; margin-bottom: 16px; }
                h1 { color: #1e293b; margin: 0 0 8px; font-size: 24px; }
                p { color: #64748b; line-height: 1.5; margin-bottom: 24px; }
                .badge { display: inline-block; background-color: #2e7d32; color: white; padding: 6px 14px; border-radius: 20px; font-weight: bold; font-size: 14px; }
            </style>
        </head>
        <body>
            <div class="card">
                <div class="icon">✓</div>
                <span class="badge">MATCHDEPORTIVO PREMIUM</span>
                <h1>¡Suscripción Activada!</h1>
                <p>Tu tarjeta ha sido vinculada correctamente. Tu plan ya se encuentra activo en tu cuenta.</p>
                <p style="font-size: 13px; color: #94a3b8;">Puedes cerrar esta ventana y regresar a la aplicación móvil.</p>
            </div>
        </body>
        </html>
        """

    def post(self, request):
        return self._procesar_retorno(request)

    def get(self, request):
        return self._procesar_retorno(request)

    def _procesar_retorno(self, request):
        # 1. Extracción tolerante del token
        token = (
            request.data.get('token')
            or request.query_params.get('token')
            or (request.POST.get('token') if hasattr(request, 'POST') else None)
            or (request.GET.get('token') if hasattr(request, 'GET') else None)
        )

        logger.info("flow_retorno metodo=%s token=%s", request.method, str(token)[:12])

        if not token:
            return HttpResponse("<h2>Token no proporcionado por la pasarela de pagos.</h2>", status=400)

        # 2. Consultar estado en Flow API
        estado_registro = FlowService.consultar_registro_tarjeta(token)
        logger.info("flow_retorno getRegisterStatus=%s", estado_registro)

        status_code = estado_registro.get('status')
        customer_id = estado_registro.get('customerId')

        # Si responde con 0 (aún pendiente), esperamos 1.5s y reintentamos una vez por latencia
        if str(status_code) == '0':
            time.sleep(1.5)
            estado_registro = FlowService.consultar_registro_tarjeta(token)
            logger.info("flow_retorno reintento=%s", estado_registro)
            status_code = estado_registro.get('status')
            customer_id = estado_registro.get('customerId') or customer_id

        # 3. Localizar suscripción local SOLO por datos que Flow confirma.
        # (Antes se usaba como ultimo recurso "la ultima PENDIENTE de cualquiera",
        # lo que permitia activar la suscripcion de otro usuario.)
        suscripcion = Suscripcion.objects.filter(flow_token=token).first()
        if not suscripcion and customer_id:
            suscripcion = Suscripcion.objects.filter(flow_customer_id=customer_id).first()

        if not suscripcion:
            registrar_log(
                accion='RETORNO_PAGO_HUERFANO',
                descripcion=f'Confirmación recibida con token {str(token)[:12]}... pero sin suscripción local asociada.',
                modulo='PAGOS',
                nivel='WARNING',
                request=request
            )
            return HttpResponse("<h2>Error: No se encontró la suscripción asociada.</h2>", status=404)

        usuario = suscripcion.usuario

        # 4. Validar estado (1 o '1' significa tarjeta registrada con éxito)
        es_exitoso = (str(status_code) == '1' or status_code == 1)

        if es_exitoso:
            # Idempotencia: si ya esta activa, no se vuelve a crear nada en Flow.
            if suscripcion.estado == 'ACTIVA' and usuario.es_premium:
                return HttpResponse(self.HTML_EXITO, content_type="text/html; charset=utf-8")

            # El customerId que confirma Flow debe ser el de esta suscripcion.
            if (suscripcion.flow_customer_id and customer_id
                    and str(suscripcion.flow_customer_id) != str(customer_id)):
                registrar_log(
                    accion='RETORNO_PAGO_INCONSISTENTE',
                    descripcion=f'customerId de Flow no coincide con la suscripción de {usuario.username}.',
                    modulo='PAGOS',
                    nivel='ERROR',
                    usuario=usuario,
                    request=request
                )
                return HttpResponse("<h2>No se pudo validar el pago.</h2>", status=400,
                                    content_type="text/html; charset=utf-8")

            sub_id = None
            try:
                res_sub = FlowService.crear_suscripcion(customer_id, settings.FLOW_PLAN_ID)
                logger.info("flow_retorno crear_suscripcion respuesta=%s", res_sub)
                sub_id = res_sub.get('subscriptionId')
            except Exception:
                logger.exception("flow_retorno error al crear suscripcion en Flow")

            # Sin subscriptionId real NO se activa Premium (antes se inventaba "sub_<id>").
            if not sub_id:
                registrar_log(
                    accion='SUSCRIPCION_NO_CREADA_EN_FLOW',
                    descripcion=f'Flow no devolvió subscriptionId para {usuario.username}; Premium NO activado.',
                    modulo='PAGOS',
                    nivel='ERROR',
                    usuario=usuario,
                    request=request
                )
                return HttpResponse(
                    "<h2>Tu tarjeta se registró pero no pudimos crear la suscripción. Inténtalo nuevamente desde la app.</h2>",
                    status=502,
                    content_type="text/html; charset=utf-8"
                )

            suscripcion.flow_subscription_id = sub_id
            if customer_id and not suscripcion.flow_customer_id:
                suscripcion.flow_customer_id = customer_id
            suscripcion.estado = 'ACTIVA'
            suscripcion.fecha_inicio = timezone.now()
            suscripcion.fecha_vencimiento = timezone.now() + timedelta(days=30)
            suscripcion.save()

            usuario.es_premium = True
            usuario.save()

            registrar_log(
                accion='SUSCRIPCION_ACTIVADA',
                descripcion=f'Plan Premium activado para {usuario.username} (SubscriptionID: {suscripcion.flow_subscription_id}).',
                modulo='PAGOS',
                nivel='SUCCESS',
                usuario=usuario,
                request=request
            )

            return HttpResponse(self.HTML_EXITO, content_type="text/html; charset=utf-8")
        else:
            # Un retorno fallido nunca debe degradar una suscripcion ya activa.
            if suscripcion.estado != 'ACTIVA':
                suscripcion.estado = 'PENDIENTE'
                suscripcion.save()

            registrar_log(
                accion='PAGO_CANCELADO_O_RECHAZADO',
                descripcion=f'El usuario {usuario.username} canceló o la pasarela rechazó la tarjeta (Status: {status_code}). Detalle: {estado_registro}',
                modulo='PAGOS',
                nivel='WARNING',
                usuario=usuario,
                request=request
            )

            return HttpResponse(
                "<h2>No se pudo vincular la tarjeta o el proceso fue cancelado. Por favor, inténtalo nuevamente desde la app.</h2>",
                status=400,
                content_type="text/html; charset=utf-8"
            )


class EstadoSuscripcionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        usuario = request.user
        try:
            sub = usuario.suscripcion
            data = {
                'es_premium': usuario.es_premium,
                'estado': sub.estado,
                'fecha_inicio': sub.fecha_inicio,
                'fecha_vencimiento': sub.fecha_vencimiento,
                'plan': settings.FLOW_PLAN_ID,
                'flow_token': sub.flow_token,
            }
        except Suscripcion.DoesNotExist:
            data = {
                'es_premium': False,
                'estado': 'SIN_PLAN',
                'fecha_inicio': None,
                'fecha_vencimiento': None,
                'plan': None,
                'flow_token': None,
            }
        return Response(data, status=status.HTTP_200_OK)


class CancelarSuscripcionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        usuario = request.user
        try:
            sub = usuario.suscripcion
        except Suscripcion.DoesNotExist:
            return error_api('No tienes una suscripción activa.', 'sin_suscripcion', status.HTTP_404_NOT_FOUND)

        if sub.estado != 'ACTIVA':
            return error_api('No tienes una suscripción activa para cancelar.', 'sin_suscripcion', status.HTTP_400_BAD_REQUEST)

        # RF-24: la cancelación rige al final del período ya pagado; hasta entonces
        # el usuario conserva Premium y Flow deja de cobrar desde el próximo ciclo.
        if sub.flow_subscription_id:
            res_flow = FlowService.cancelar_suscripcion(sub.flow_subscription_id, al_final_del_periodo=True)
            logger.info("flow cancelacion respuesta=%s", res_flow)

        premium_hasta = fin_del_periodo_pagado(sub)
        sub.estado = 'CANCELADA'
        sub.fecha_vencimiento = premium_hasta
        sub.save()

        registrar_log(
            accion='SUSCRIPCION_CANCELADA',
            descripcion=(
                f'Usuario {usuario.username} canceló su suscripción Premium; '
                f'conserva Premium hasta el {timezone.localtime(premium_hasta):%d-%m-%Y}.'
            ),
            modulo='PAGOS',
            nivel='INFO',
            usuario=usuario,
            request=request
        )

        return Response({
            'detail': 'Cancelaste tu suscripción. Seguirás con Premium hasta el final del período que ya pagaste.',
            'es_premium': usuario.es_premium,
            'premium_hasta': premium_hasta,
        }, status=status.HTTP_200_OK)
