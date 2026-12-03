"""Autenticación: registro y recuperación de contraseña (código OTP)."""
import json
import logging
import os
import urllib.error
import urllib.request

from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError as ErrorDeValidacion
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from ..errores import error_api
from ..models import (
    CodigoRecuperacion,
    Usuario,
)
from ..serializers import (
    RegistroUsuarioSerializer,
)
from ..sesiones import cerrar_todas_las_sesiones
from ..utils import registrar_log

logger = logging.getLogger(__name__)


# ==========================================
# 1. AUTENTICACIÓN Y USUARIOS (RF-1, RF-3, RF-5, RF-26)
# ==========================================
class IniciarSesionView(TokenObtainPairView):
    """Inicio de sesión (RF-2) con tope de intentos por IP para frenar la fuerza bruta."""
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'login'


class RenovarSesionView(TokenRefreshView):
    """Renovación del token de acceso. El tope es holgado: la app renueva sola cada 15 minutos."""
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'refresh'


class RegistroUsuarioView(generics.CreateAPIView):
    """
    Endpoint público para el registro de nuevos usuarios (RF-1).
    """
    queryset = Usuario.objects.all()
    serializer_class = RegistroUsuarioSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'registro'

    def perform_create(self, serializer):
        usuario = serializer.save()
        registrar_log(
            accion='USUARIO_REGISTRADO',
            descripcion=f'Nueva cuenta creada para {usuario.username} ({usuario.email}).',
            modulo='USUARIOS',
            nivel='SUCCESS',
            usuario=usuario,
            request=self.request
        )


# ==========================================
# 9. RECUPERACIÓN DE CONTRASEÑA (CÓDIGO OTP)
# ==========================================
class SolicitarRecuperacionView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'otp_solicitar'

    def post(self, request):
        email = request.data.get('email', '').strip().lower()
        if not email:
            return error_api('Debes ingresar un correo electrónico.', 'correo_requerido', status.HTTP_400_BAD_REQUEST)

        usuario = Usuario.objects.filter(email__iexact=email).first()
        if usuario:
            registro_codigo = CodigoRecuperacion.generar_codigo(usuario)

            api_key = os.getenv('BREVO_API_KEY')
            remitente_email = os.getenv('EMAIL_HOST_USER')

            payload = {
                "sender": {"name": "Match Deportivo", "email": remitente_email},
                "to": [{"email": usuario.email, "name": usuario.username}],
                "subject": "Código de recuperación - Match Deportivo",
                "htmlContent": (
                    f"<h3>Hola {usuario.username},</h3>"
                    f"<p>Tu código para restablecer tu contraseña en Match Deportivo es:</p>"
                    f"<h2 style='color: #2E7D32; letter-spacing: 4px;'>{registro_codigo.codigo}</h2>"
                    f"<p>Este código es válido durante los próximos 15 minutos.</p>"
                    f"<p>Si no solicitaste este cambio, puedes ignorar este mensaje.</p>"
                )
            }

            try:
                req = urllib.request.Request(
                    "https://api.brevo.com/v3/smtp/email",
                    data=json.dumps(payload).encode('utf-8'),
                    headers={
                        "accept": "application/json",
                        "api-key": api_key,
                        "content-type": "application/json"
                    },
                    method="POST"
                )
                # URL fija con https: no hay esquemas arbitrarios que validar.
                with urllib.request.urlopen(req, timeout=10) as response:  # nosec B310
                    pass

                registrar_log(
                    accion='SOLICITUD_CODIGO_RECUPERACION',
                    descripcion=f'Código de recuperación OTP generado y enviado a {usuario.email}.',
                    modulo='USUARIOS',
                    nivel='INFO',
                    usuario=usuario,
                    request=request
                )
            except urllib.error.HTTPError as e:
                cuerpo = e.read().decode("utf-8", "replace")[:300]
                logger.error("Brevo rechazó el correo de recuperación: HTTP %s %s", e.code, cuerpo)
            except Exception:
                logger.exception("Error al enviar correo por Brevo API")

        return Response({
            'detail': 'Si el correo está registrado en el sistema, recibirás un código de 6 dígitos en tu bandeja de entrada.'
        }, status=status.HTTP_200_OK)


class RestablecerPasswordView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'otp_restablecer'

    MAX_INTENTOS = 5
    VENTANA_SEGUNDOS = 15 * 60

    def post(self, request):
        email = request.data.get('email', '').strip().lower()
        codigo = request.data.get('codigo', '').strip()
        nueva_password = request.data.get('nueva_password', '')

        if not email or not codigo or not nueva_password:
            return error_api('Todos los campos son obligatorios.', 'campos_obligatorios', status.HTTP_400_BAD_REQUEST)

        if len(nueva_password) < 8:
            return error_api('La nueva contraseña debe tener al menos 8 caracteres.', 'password_corta', status.HTTP_400_BAD_REQUEST)

        usuario = Usuario.objects.filter(email__iexact=email).first()
        if not usuario:
            return error_api('Código o correo inválido.', 'codigo_invalido', status.HTTP_400_BAD_REQUEST)

        clave_intentos = f'otp_intentos:{usuario.pk}'
        if cache.get(clave_intentos, 0) >= self.MAX_INTENTOS:
            return error_api('Demasiados intentos. Solicita un nuevo código.', 'demasiados_intentos', status.HTTP_429_TOO_MANY_REQUESTS)

        registro_codigo = CodigoRecuperacion.objects.filter(usuario=usuario, codigo=codigo).first()
        if not registro_codigo or not registro_codigo.es_valido():
            cache.set(clave_intentos, cache.get(clave_intentos, 0) + 1, self.VENTANA_SEGUNDOS)
            return error_api('El código es inválido o ha expirado.', 'codigo_invalido', status.HTTP_400_BAD_REQUEST)

        cache.delete(clave_intentos)

        # Misma regla que al registrarse: sin claves comunes ni parecidas al usuario o al correo.
        # El código sigue sin usar para que la persona pueda elegir otra clave.
        try:
            validate_password(nueva_password, user=usuario)
        except ErrorDeValidacion as error:
            return error_api(' '.join(error.messages), 'password_invalida', status.HTTP_400_BAD_REQUEST)

        usuario.set_password(nueva_password)
        usuario.save()
        # Quien recupera la clave porque alguien más la tenía no debe dejarlo con la sesión abierta.
        cerrar_todas_las_sesiones(usuario)

        registro_codigo.usado = True
        registro_codigo.save()

        registrar_log(
            accion='PASSWORD_RESTABLECIDO',
            descripcion=f'El usuario {usuario.username} restableció exitosamente su contraseña con código OTP.',
            modulo='USUARIOS',
            nivel='SUCCESS',
            usuario=usuario,
            request=request
        )

        return Response({'detail': '¡Contraseña restablecida con éxito! Ya puedes iniciar sesión.'}, status=status.HTTP_200_OK)
