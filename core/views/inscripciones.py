"""Inscripciones: lectura de las inscripciones propias o de un partido."""
import logging

from django.db.models import Q
from rest_framework import permissions, viewsets
from rest_framework.exceptions import ValidationError

from ..models import (
    Actividad,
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

    Con `?actividad=<id>`: el organizador del partido (y el staff) ven todas las inscripciones,
    incluidas las pendientes; el resto solo ve a los confirmados y su propia inscripción.
    """
    serializer_class = InscripcionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Inscripcion.objects.all().select_related('actividad', 'usuario')
        usuario = self.request.user
        actividad_id = self.request.query_params.get('actividad')
        if actividad_id:
            try:
                actividad_id = int(actividad_id)
            except (TypeError, ValueError):
                raise ValidationError({'actividad': 'Debe ser un número.'})
            queryset = queryset.filter(actividad_id=actividad_id)
            es_organizador = Actividad.objects.filter(id=actividad_id, organizador=usuario).exists()
            if es_organizador or usuario.is_staff:
                return queryset
            return queryset.filter(Q(estado='CONFIRMADA') | Q(usuario=usuario))
        return queryset.filter(usuario=usuario)
