"""Administración: auditoría del sistema (solo staff)."""
import logging

from rest_framework import generics, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response

from ..models import (
    RegistroActividad,
)
from ..serializers import (
    RegistroActividadSerializer,
)
from ..utils import registrar_log

logger = logging.getLogger(__name__)


# ==========================================
# 10. AUDITORÍA DEL SISTEMA (RF-25)
# ==========================================
class AdminLogsListView(generics.ListAPIView):
    """RF-25: Permite únicamente al staff consultar los logs del sistema."""
    serializer_class = RegistroActividadSerializer
    permission_classes = [permissions.IsAdminUser]

    def get_queryset(self):
        queryset = RegistroActividad.objects.all().select_related('usuario')
        modulo = self.request.query_params.get('modulo')
        nivel = self.request.query_params.get('nivel')

        if modulo:
            queryset = queryset.filter(modulo=modulo.upper())
        if nivel:
            queryset = queryset.filter(nivel=nivel.upper())

        return queryset[:200]


    # ==========================================
    # RF-26: SUSPENSIÓN Y REACTIVACIÓN DE CUENTAS
    # ==========================================
    @action(detail=True, methods=['post'], url_path='cambiar-estado-cuenta', permission_classes=[permissions.IsAdminUser])
    def cambiar_estado_cuenta(self, request, pk=None):
        """
        RF-26: Permite a un administrador suspender (is_active=False) 
        o reactivar (is_active=True) a un usuario, registrando la auditoría (RF-25).
        """
        usuario = self.get_object()

        # 1. Reglas de protección de administradores
        if usuario == request.user:
            return Response(
                {'detail': 'No puedes suspender tu propia cuenta de administrador.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if usuario.is_superuser:
            return Response(
                {'detail': 'No está permitido suspender a un superusuario del sistema.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 2. Alternar estado y capturar motivo
        motivo = request.data.get('motivo', '').strip()
        if not motivo:
            motivo = 'Decisión administrativa / Infracción a normas comunitarias.'

        usuario.is_active = not usuario.is_active
        usuario.save()

        nuevo_estado_str = "ACTIVA" if usuario.is_active else "SUSPENDIDA"
        accion_log = "USUARIO_REACTIVADO" if usuario.is_active else "USUARIO_SUSPENDIDO"
        nivel_log = "INFO" if usuario.is_active else "WARNING"

        # 3. Disparar auditoría RF-25
        registrar_log(
            accion=accion_log,
            descripcion=(
                f"El administrador {request.user.username} cambió el estado de {usuario.username} "
                f"a {nuevo_estado_str}. Motivo: '{motivo}'."
            ),
            modulo='SEGURIDAD',
            nivel=nivel_log,
            usuario=request.user,
            request=request
        )

        return Response({
            'detail': f'Cuenta de {usuario.username} {nuevo_estado_str.lower()} exitosamente.',
            'usuario_id': usuario.id,
            'username': usuario.username,
            'is_active': usuario.is_active,
        }, status=status.HTTP_200_OK)
