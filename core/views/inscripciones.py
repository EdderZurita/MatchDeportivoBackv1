"""Inscripciones: lectura de las inscripciones propias o de un partido."""
import logging

from rest_framework import permissions, viewsets

from ..models import (
    Inscripcion,
)
from ..serializers import (
    InscripcionSerializer,
)

logger = logging.getLogger(__name__)


# ==========================================
# 3. INSCRIPCIONES
# ==========================================
class InscripcionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Consulta de las inscripciones del usuario autenticado o por actividad.
    """
    serializer_class = InscripcionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Inscripcion.objects.all().select_related('actividad', 'usuario')
        actividad_id = self.request.query_params.get('actividad')
        if actividad_id:
            return queryset.filter(actividad_id=actividad_id)
        return queryset.filter(usuario=self.request.user)
