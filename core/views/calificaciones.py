"""Reputación: valoraciones de jugadores, reseñas de partidos y calificaciones."""
import logging

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone
from rest_framework import exceptions, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ..errores import error_api
from ..models import (
    Actividad,
    Calificacion,
    Inscripcion,
    ResenaActividad,
    ValoracionJugador,
)
from ..serializers import (
    CalificacionSerializer,
    ResenaActividadSerializer,
    ValoracionJugadorSerializer,
)
from ..utils import registrar_log

logger = logging.getLogger(__name__)


# ==========================================
# 6. REPUTACIÓN Y EVALUACIONES (RF-18, RF-19, RF-27)
# ==========================================
class ValoracionJugadorViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Valoraciones antiguas entre participantes (solo lectura).

    La reputación se calcula con las Calificaciones (/calificaciones/). Esta tabla quedó de
    una versión anterior: antes cualquier persona con sesión podía leer, crear, editar o
    borrar valoraciones ajenas. Ahora solo se consultan las propias (dadas o recibidas).
    """
    serializer_class = ValoracionJugadorSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        usuario = self.request.user
        return (
            ValoracionJugador.objects.filter(Q(evaluador=usuario) | Q(evaluado=usuario))
            .select_related('evaluador', 'evaluado', 'actividad')
            .order_by('-creado_en')
        )


class ResenaActividadViewSet(viewsets.ModelViewSet):
    """
    RF-27: Evaluación general del encuentro, recinto y organización
    tras finalizar la actividad, independiente de las notas a jugadores.
    """
    serializer_class = ResenaActividadSerializer
    permission_classes = [permissions.IsAuthenticated]
    # Las opiniones se leen y se crean, pero no se editan ni se borran: sin esto, cualquier
    # persona con sesión podía modificar o eliminar la reseña de otra.
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        actividad_id = self.request.query_params.get('actividad')
        if actividad_id:
            return ResenaActividad.objects.filter(
                actividad_id=actividad_id
            ).select_related('usuario').order_by('-creado_en')
        return ResenaActividad.objects.all().select_related('usuario').order_by('-creado_en')

    def perform_create(self, serializer):
        usuario = self.request.user
        actividad = serializer.validated_data.get('actividad')

        # 1. Validar que la actividad ya haya concluido
        es_finalizada = actividad.fin_efectivo <= timezone.now() or actividad.estado == 'FINALIZADA'
        if not es_finalizada:
            raise exceptions.ValidationError(
                {'detail': 'Solo puedes evaluar la actividad una vez que el partido haya finalizado.'}
            )

        # 2. Validar que el usuario haya participado (organizador o confirmado)
        es_organizador = (actividad.organizador == usuario)
        es_participante = Inscripcion.objects.filter(
            actividad=actividad,
            usuario=usuario,
            estado='CONFIRMADA'
        ).exists()

        if not (es_organizador or es_participante):
            raise exceptions.PermissionDenied(
                'Solo los jugadores que participaron en la convocatoria pueden dejar una reseña.'
            )

        # 3. Validar que no exista reseña previa del mismo usuario en este partido
        if ResenaActividad.objects.filter(actividad=actividad, usuario=usuario).exists():
            raise exceptions.ValidationError(
                {'detail': 'Ya has enviado una reseña para esta actividad.'}
            )

        resena = serializer.save(usuario=usuario)

        # 4. Auditoría RF-25
        puntuacion = getattr(resena, 'puntuacion', getattr(resena, 'calificacion', 5))
        registrar_log(
            accion='RESENA_ACTIVIDAD_CREADA',
            descripcion=f'{usuario.username} calificó el partido "{actividad.titulo}" con {puntuacion} estrellas.',
            modulo='ACTIVIDADES',
            nivel='INFO',
            usuario=usuario,
            request=self.request
        )

    @action(detail=False, methods=['get'], url_path=r'mi-resena/(?P<actividad_id>\d+)')
    def mi_resena(self, request, actividad_id=None):
        """Devuelve si el usuario en sesión ya emitió una opinión sobre este partido."""
        resena = ResenaActividad.objects.filter(
            actividad_id=actividad_id,
            usuario=request.user
        ).first()

        if not resena:
            return Response({'existe': False}, status=status.HTTP_200_OK)

        return Response({
            'existe': True,
            'resena': self.get_serializer(resena).data
        }, status=status.HTTP_200_OK)


class CalificacionViewSet(viewsets.ModelViewSet):
    """
    RF-18, RF-19: Valoración post-partido entre compañeros confirmados.
    """
    serializer_class = CalificacionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Calificacion.objects.filter(evaluador=self.request.user)

    def perform_create(self, serializer):
        actividad = serializer.validated_data['actividad']
        evaluado = serializer.validated_data['evaluado']
        evaluador = self.request.user

        if evaluador == evaluado:
            raise exceptions.ValidationError({'detail': 'No puedes calificarte a ti mismo.'})

        es_pasada = actividad.fin_efectivo <= timezone.now() or actividad.estado == 'FINALIZADA'
        if not es_pasada:
            raise exceptions.ValidationError({'detail': 'Solo puedes calificar cuando el partido haya finalizado.'})

        # Prevenir IntegrityError: validar si ya calificó previamente a este compañero en este partido
        if Calificacion.objects.filter(actividad=actividad, evaluador=evaluador, evaluado=evaluado).exists():
            raise exceptions.ValidationError({'detail': 'Ya calificaste a este jugador en este partido.'})

        participantes_ids = set(
            Inscripcion.objects.filter(actividad=actividad, estado='CONFIRMADA')
            .values_list('usuario_id', flat=True)
        )
        participantes_ids.add(actividad.organizador_id)

        if evaluador.id not in participantes_ids:
            raise exceptions.PermissionDenied('No participaste en este partido.')
        if evaluado.id not in participantes_ids:
            raise exceptions.ValidationError({'detail': 'El usuario a calificar no participó en este partido.'})

        calificacion = serializer.save(evaluador=evaluador)

        # RF-19: la reputación del evaluado es una propiedad calculada del modelo
        # Usuario (promedio de calificaciones_recibidas); se actualiza sola al guardar
        # la calificación, sin asignarla.

        # Registro de auditoría (RF-25)
        registrar_log(
            accion='COMPANERO_CALIFICADO',
            descripcion=f'{evaluador.username} calificó a {evaluado.username} con {calificacion.puntuacion} estrellas en "{actividad.titulo}".',
            modulo='USUARIOS',
            nivel='INFO',
            usuario=evaluador,
            request=self.request
        )

    @action(detail=False, methods=['get'], url_path=r'pendientes/(?P<actividad_id>\d+)')
    def pendientes_por_partido(self, request, actividad_id=None):
        try:
            actividad = Actividad.objects.get(pk=actividad_id)
        except Actividad.DoesNotExist:
            return error_api('Partido no encontrado.', 'actividad_no_encontrada', status.HTTP_404_NOT_FOUND)

        ids = list(
            Inscripcion.objects.filter(actividad=actividad, estado='CONFIRMADA')
            .values_list('usuario_id', flat=True)
        )
        ids.append(actividad.organizador_id)

        ya_calificados = Calificacion.objects.filter(
            actividad=actividad, evaluador=request.user
        ).values_list('evaluado_id', flat=True)

        User = get_user_model()
        pendientes = User.objects.filter(id__in=ids).exclude(id=request.user.id).exclude(id__in=ya_calificados)

        data = [{'id': u.id, 'username': u.username} for u in pendientes]
        return Response(data, status=status.HTTP_200_OK)
