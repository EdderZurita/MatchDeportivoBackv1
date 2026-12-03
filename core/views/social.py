"""Red social: amistades, reportes y bloqueos."""
import logging

from django.db.models import Q
from rest_framework import exceptions, mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from ..errores import error_api
from ..models import (
    Amistad,
    Bloqueo,
    Reporte,
    Usuario,
)
from ..serializers import (
    AmistadSerializer,
    BloqueoSerializer,
    ReporteSerializer,
)
from ..utils import registrar_log
from ._comun import push_al_confirmar

logger = logging.getLogger(__name__)


# ==========================================
# 4. RED SOCIAL Y AMISTADES (RF-6, RF-7, RF-22)
# ==========================================
class AmistadViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """
    Gestión de solicitudes de contacto entre deportistas (RF-6, RF-7).
    Regla Premium: usuarios gratuitos limitados a un máximo de 5 amigos confirmados.

    Las rutas genéricas son SOLO LECTURA (list/retrieve). Crear, aceptar, rechazar o
    eliminar una amistad pasa únicamente por las acciones personalizadas, que validan
    el tope de 5 amigos y que quien responde sea el receptor. Antes, un POST/PATCH
    genérico permitía saltarse esas reglas (p. ej. fijar estado=ACEPTADA).
    """
    serializer_class = AmistadSerializer
    permission_classes = [permissions.IsAuthenticated]

    def _total_amigos(self, usuario):
        return Amistad.objects.filter(
            Q(solicitante=usuario) | Q(receptor=usuario),
            estado='ACEPTADA'
        ).count()

    def get_queryset(self):
        user = self.request.user
        return Amistad.objects.filter(Q(solicitante=user) | Q(receptor=user)).order_by('id')

    @action(detail=False, methods=['get'], url_path='mis-amigos')
    def mis_amigos(self, request):
        relaciones = Amistad.objects.filter(
            Q(solicitante=request.user) | Q(receptor=request.user),
            estado='ACEPTADA'
        ).select_related('solicitante', 'receptor')

        amigos = []
        for rel in relaciones:
            otro_usuario = rel.receptor if rel.solicitante == request.user else rel.solicitante
            amigos.append({
                'id': otro_usuario.id,
                'username': otro_usuario.username,
                'email': otro_usuario.email,
                'es_premium': getattr(otro_usuario, 'es_premium', False),
            })

        return Response(amigos, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='enviar-solicitud')
    def enviar_solicitud(self, request):
        if not getattr(request.user, 'es_premium', False) and self._total_amigos(request.user) >= 5:
            registrar_log(
                accion='LIMITE_AMIGOS_BLOQUEADO',
                descripcion=f'{request.user.username} intentó enviar solicitud superando el límite de 5 amigos.',
                modulo='AMISTADES',
                nivel='WARNING',
                usuario=request.user,
                request=request
            )
            return Response(
                {
                    'detail': 'Has alcanzado el límite de 5 amigos del Plan Gratuito. '
                              'Actualiza a MatchDeportivo Premium para agregar amigos ilimitados.',
                    'code': 'limite_amigos',
                },
                status=status.HTTP_403_FORBIDDEN
            )

        username_destino = request.data.get('username', '').strip()
        if not username_destino:
            return error_api('Debes ingresar un nombre de usuario.', 'usuario_requerido', status.HTTP_400_BAD_REQUEST)

        if username_destino.lower() == request.user.username.lower():
            return error_api('No puedes enviarte una solicitud a ti mismo.', 'solicitud_a_si_mismo', status.HTTP_400_BAD_REQUEST)

        destinatario = Usuario.objects.filter(username__iexact=username_destino).first()
        if not destinatario:
            return error_api('Usuario no encontrado.', 'usuario_no_encontrado', status.HTTP_404_NOT_FOUND)

        relacion = Amistad.objects.filter(
            Q(solicitante=request.user, receptor=destinatario) |
            Q(solicitante=destinatario, receptor=request.user)
        ).first()

        if relacion:
            if relacion.estado == 'ACEPTADA':
                return error_api('Ya son amigos.', 'ya_son_amigos', status.HTTP_400_BAD_REQUEST)
            return error_api('Ya existe una solicitud pendiente entre ustedes.', 'solicitud_pendiente', status.HTTP_400_BAD_REQUEST)

        Amistad.objects.create(solicitante=request.user, receptor=destinatario, estado='PENDIENTE')

        push_al_confirmar(
            usuario=destinatario,
            titulo="Nueva solicitud de amistad",
            cuerpo=f"{request.user.username} quiere ser tu amigo.",
            data={'tipo': 'AMISTAD_SOLICITUD'}
        )

        registrar_log(
            accion='SOLICITUD_AMISTAD_ENVIADA',
            descripcion=f'{request.user.username} envió solicitud de amistad a {destinatario.username}.',
            modulo='AMISTADES',
            nivel='INFO',
            usuario=request.user,
            request=request
        )

        return Response({'detail': f'Solicitud enviada a {destinatario.username}. Debe aceptarla.'}, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'], url_path='solicitudes-recibidas')
    def solicitudes_recibidas(self, request):
        pendientes = Amistad.objects.filter(
            receptor=request.user,
            estado='PENDIENTE'
        ).select_related('solicitante')

        data = [{
            'id': p.id,
            'solicitante_id': p.solicitante.id,
            'username': p.solicitante.username,
            # Datos para decidir si aceptar: solo nivel y reputación, nada privado.
            'nivel_habilidad': p.solicitante.nivel_habilidad,
            'nivel_habilidad_display': p.solicitante.get_nivel_habilidad_display(),
            'reputacion_promedio': p.solicitante.reputacion_promedio,
        } for p in pendientes]

        return Response(data, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='responder-solicitud')
    def responder_solicitud(self, request):
        solicitud_id = request.data.get('solicitud_id')
        accion = request.data.get('accion')

        solicitud = Amistad.objects.filter(
            id=solicitud_id,
            receptor=request.user,
            estado='PENDIENTE'
        ).select_related('solicitante').first()

        if not solicitud:
            return error_api('Solicitud no encontrada o ya procesada.', 'solicitud_no_encontrada', status.HTTP_404_NOT_FOUND)

        if accion == 'ACEPTAR':
            if not getattr(request.user, 'es_premium', False) and self._total_amigos(request.user) >= 5:
                registrar_log(
                    accion='LIMITE_AMIGOS_BLOQUEADO',
                    descripcion=f'{request.user.username} intentó aceptar amistad pero tiene el límite de 5 amigos lleno.',
                    modulo='AMISTADES',
                    nivel='WARNING',
                    usuario=request.user,
                    request=request
                )
                return Response(
                    {
                        'detail': 'Has alcanzado el límite de 5 amigos del Plan Gratuito. '
                                  'Pásate a MatchDeportivo Premium para aceptar más amigos.'
                    },
                    status=status.HTTP_403_FORBIDDEN
                )

            if not getattr(solicitud.solicitante, 'es_premium', False) and self._total_amigos(solicitud.solicitante) >= 5:
                return Response(
                    {
                        'detail': f'{solicitud.solicitante.username} ya ha alcanzado el límite de 5 amigos de su plan estándar.'
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            solicitud.estado = 'ACEPTADA'
            solicitud.save()

            registrar_log(
                accion='AMISTAD_CONFIRMADA',
                descripcion=f'{request.user.username} aceptó la solicitud de amistad de {solicitud.solicitante.username}.',
                modulo='AMISTADES',
                nivel='SUCCESS',
                usuario=request.user,
                request=request
            )
            push_al_confirmar(
                usuario=solicitud.solicitante,
                titulo="¡Tienes un nuevo amigo!",
                cuerpo=f"{request.user.username} aceptó tu solicitud de amistad.",
                data={'tipo': 'AMISTAD_ACEPTADA'}
            )
            return Response({'detail': f'¡Ahora eres amigo de {solicitud.solicitante.username}!'}, status=status.HTTP_200_OK)

        elif accion == 'RECHAZAR':
            nombre_solicitante = solicitud.solicitante.username
            solicitud.delete()

            registrar_log(
                accion='SOLICITUD_AMISTAD_RECHAZADA',
                descripcion=f'{request.user.username} rechazó la solicitud de amistad de {nombre_solicitante}.',
                modulo='AMISTADES',
                nivel='INFO',
                usuario=request.user,
                request=request
            )
            return Response({'detail': 'Solicitud rechazada.'}, status=status.HTTP_200_OK)

        return error_api('Acción inválida. Usa ACEPTAR o RECHAZAR.', 'accion_invalida', status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['post'], url_path='eliminar-amigo')
    def eliminar_amigo(self, request):
        amigo_id = request.data.get('amigo_id')
        if not amigo_id:
            return error_api('Debes especificar el ID del usuario.', 'usuario_requerido', status.HTTP_400_BAD_REQUEST)

        relacion = Amistad.objects.filter(
            Q(solicitante=request.user, receptor_id=amigo_id) |
            Q(solicitante_id=amigo_id, receptor=request.user)
        ).first()

        if not relacion:
            return error_api('No se encontró relación de amistad con este usuario.', 'amistad_no_encontrada', status.HTTP_404_NOT_FOUND)

        relacion.delete()

        registrar_log(
            accion='AMIGO_ELIMINADO',
            descripcion=f'{request.user.username} eliminó al amigo ID #{amigo_id}.',
            modulo='AMISTADES',
            nivel='INFO',
            usuario=request.user,
            request=request
        )
        return Response({'detail': 'Amistad eliminada correctamente.'}, status=status.HTTP_200_OK)


# ==========================================
# 7. MODERACIÓN, REPORTES Y BLOQUEOS (RF-20, RF-21)
# ==========================================
class ReporteViewSet(viewsets.ModelViewSet):
    """
    Emisión y revisión de reportes por faltas al reglamento comunitario (RF-20).
    """
    serializer_class = ReporteSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post']

    def get_throttles(self):
        # El tope aplica solo al enviar reportes, no a verlos.
        if self.action == 'create':
            self.throttle_scope = 'reportar'
            return [ScopedRateThrottle()]
        return super().get_throttles()

    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            return Reporte.objects.all().select_related('reportante', 'reportado')
        return Reporte.objects.filter(reportante=user)

    def perform_create(self, serializer):
        if serializer.validated_data.get('reportado') == self.request.user:
            raise exceptions.ValidationError({'detail': 'No puedes reportarte a ti mismo.'})

        reporte = serializer.save(reportante=self.request.user)

        registrar_log(
            accion='REPORTE_CREADO',
            descripcion=f'{self.request.user.username} reportó a {reporte.reportado.username}. Motivo: {reporte.motivo}.',
            modulo='SEGURIDAD',
            nivel='WARNING',
            usuario=self.request.user,
            request=self.request
        )


class BloqueoViewSet(viewsets.ModelViewSet):
    """
    RF-21: Bloqueo de usuarios.
    """
    serializer_class = BloqueoSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post', 'delete']

    def get_queryset(self):
        return Bloqueo.objects.filter(bloqueador=self.request.user)

    def perform_create(self, serializer):
        bloqueado = serializer.validated_data['bloqueado']
        if bloqueado == self.request.user:
            raise exceptions.ValidationError({'detail': 'No puedes bloquearte a ti mismo.'})

        serializer.save(bloqueador=self.request.user)

        registrar_log(
            accion='USUARIO_BLOQUEADO',
            descripcion=f'{self.request.user.username} bloqueó al usuario {bloqueado.username}.',
            modulo='SEGURIDAD',
            nivel='INFO',
            usuario=self.request.user,
            request=self.request
        )

    @action(detail=False, methods=['post'], url_path='desbloquear')
    def desbloquear(self, request):
        bloqueado_id = request.data.get('bloqueado_id')
        if not bloqueado_id:
            return error_api('Falta bloqueado_id.', 'usuario_requerido', status.HTTP_400_BAD_REQUEST)

        eliminados, _ = Bloqueo.objects.filter(
            bloqueador=request.user, bloqueado_id=bloqueado_id
        ).delete()

        if eliminados > 0:
            registrar_log(
                accion='USUARIO_DESBLOQUEADO',
                descripcion=f'{request.user.username} desbloqueó al usuario ID #{bloqueado_id}.',
                modulo='SEGURIDAD',
                nivel='INFO',
                usuario=request.user,
                request=request
            )
            return Response({'detail': 'Usuario desbloqueado exitosamente.'}, status=status.HTTP_200_OK)

        return error_api('No se encontró el bloqueo.', 'bloqueo_no_encontrado', status.HTTP_404_NOT_FOUND)
