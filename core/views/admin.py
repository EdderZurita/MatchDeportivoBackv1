"""Administración: auditoría del sistema (solo staff)."""
import logging

from rest_framework import generics, permissions

from ..models import (
    RegistroActividad,
)
from ..serializers import (
    RegistroActividadSerializer,
)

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
