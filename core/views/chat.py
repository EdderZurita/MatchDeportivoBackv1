"""Mensajería: chat grupal de partidos y chats privados."""
import logging
import re

from datetime import timedelta

from django.db.models import Count, F, Q
from django.utils import timezone
from rest_framework import exceptions, permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from ..models import (
    Actividad,
    Amistad,
    Bloqueo,
    Inscripcion,
    LecturaChatActividad,
    Mensaje,
    Reporte,
    Usuario,
)
from ..serializers import (
    MensajeSerializer,
)
from ..utils import registrar_log
from ._comun import push_al_confirmar

logger = logging.getLogger(__name__)


class ChatCerrado(exceptions.APIException):
    """El chat de la actividad pasó a solo lectura (se canceló o terminó la ventana tras el partido)."""
    status_code = 403
    default_detail = 'El chat de esta actividad está cerrado: solo puedes leer el historial.'
    default_code = 'chat_cerrado'


# ==========================================
# 5. MENSAJERÍA Y CHAT GRUPAL (RF-16)
# ==========================================
PALABRAS_RIESGO = [
    'droga', 'marihuana', 'coca', 'cocaina', 'tussi', 'keta', 'pasta base',
    'pitos', 'cogollos', 'clona', 'clonazepam', 'jarabe', 'codeina',
    'pistola', 'fierro', 'arma', 'balas', 'municion', 'revólver',
    'transferencia trucha', 'estafa', 'dealer', 'vender puntos'
]


class MensajeViewSet(viewsets.ModelViewSet):
    """
    Chat de actividades y mensajes privados.

    SEGURIDAD (hotfix C5):
    - Solo el organizador y los participantes CONFIRMADOS leen/escriben en el chat de una actividad.
    - Los mensajes privados exigen amistad aceptada y ausencia de bloqueos.
    - Los mensajes no se pueden editar (PUT/PATCH); solo su autor (o un admin) puede borrarlos.
    """
    serializer_class = MensajeSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_throttles(self):
        # El tope aplica solo al enviar mensajes: leer y refrescar el chat no cuenta.
        if self.action == 'create':
            self.throttle_scope = 'chat_enviar'
            return [ScopedRateThrottle()]
        return super().get_throttles()

    @staticmethod
    def _puede_participar_en_chat(user, actividad):
        if user.is_staff or actividad.organizador_id == user.id:
            return True
        return Inscripcion.objects.filter(actividad=actividad, usuario=user, estado='CONFIRMADA').exists()

    def get_queryset(self):
        user = self.request.user
        qs = Mensaje.objects.all().select_related('usuario', 'receptor', 'actividad')

        actividad_id = self.request.query_params.get('actividad_id')
        amigo_id = self.request.query_params.get('amigo_id')

        if actividad_id:
            if not str(actividad_id).isdigit():
                return qs.none()
            actividad = Actividad.objects.filter(pk=int(actividad_id)).first()
            if actividad is None:
                return qs.none()
            if not self._puede_participar_en_chat(user, actividad):
                raise exceptions.PermissionDenied('Solo los participantes confirmados pueden ver este chat.')
            return qs.filter(actividad_id=actividad.id)

        if amigo_id:
            if not str(amigo_id).isdigit():
                return qs.none()
            return qs.filter(
                (Q(usuario=user, receptor_id=int(amigo_id)) | Q(usuario_id=int(amigo_id), receptor=user)),
                actividad__isnull=True
            )

        return qs.filter(Q(usuario=user) | Q(receptor=user))

    def list(self, request, *args, **kwargs):
        """Abrir un chat privado (amigo_id) deja como leídos los mensajes que esa persona te envió."""
        antes = timezone.now()
        respuesta = super().list(request, *args, **kwargs)
        amigo_id = request.query_params.get('amigo_id')
        actividad_id = request.query_params.get('actividad_id')
        if actividad_id and str(actividad_id).isdigit() and not amigo_id:
            # Abrir el chat de un partido avanza hasta dónde lo leíste (la hora de antes de
            # consultar: un mensaje que llegue mientras se responde sigue como sin leer).
            LecturaChatActividad.objects.filter(
                usuario=request.user, actividad_id=int(actividad_id)
            ).update(visto_hasta=antes)
        if amigo_id and str(amigo_id).isdigit() and not request.query_params.get('actividad_id'):
            Mensaje.objects.filter(
                usuario_id=int(amigo_id), receptor=request.user, actividad__isnull=True, leido=False
            ).update(leido=True)
        return respuesta

    @action(detail=False, methods=['get'], url_path='sin-leer')
    def sin_leer(self, request):
        """Mensajes sin leer: privados (total y por amigo, sin bloqueados ni ex amigos) y de chats de partidos."""
        user = request.user
        amigos = set()
        for solicitante, receptor in Amistad.objects.filter(
            Q(solicitante=user) | Q(receptor=user), estado='ACEPTADA'
        ).values_list('solicitante_id', 'receptor_id'):
            amigos.add(receptor if solicitante == user.id else solicitante)
        bloqueados = set(Bloqueo.objects.filter(bloqueador=user).values_list('bloqueado_id', flat=True))
        bloqueados |= set(Bloqueo.objects.filter(bloqueado=user).values_list('bloqueador_id', flat=True))
        filas = (
            Mensaje.objects.filter(receptor=user, actividad__isnull=True, leido=False)
            .filter(usuario_id__in=amigos - bloqueados)
            .values('usuario_id').annotate(n=Count('id'))
        )
        por_amigo = {str(f['usuario_id']): f['n'] for f in filas}

        # Chats de partidos: mensajes de otras personas posteriores a lo último que leíste, solo
        # en partidos abiertos o llenos que no terminaron hace más de un día.
        ahora = timezone.now()
        filas_chat = (
            Mensaje.objects.filter(
                actividad__lecturas_chat__usuario=user,
                fecha_envio__gt=F('actividad__lecturas_chat__visto_hasta'),
                actividad__estado__in=['ABIERTA', 'LLENA'],
                actividad__fecha_hora__gt=ahora - timedelta(hours=24),
            )
            .exclude(usuario=user)
            .values('actividad_id').annotate(n=Count('id'))
        )
        por_actividad = {str(f['actividad_id']): f['n'] for f in filas_chat}
        return Response({
            'total': sum(por_amigo.values()),
            'por_amigo': por_amigo,
            'total_actividades': sum(por_actividad.values()),
            'por_actividad': por_actividad,
        })

    def perform_destroy(self, instance):
        if instance.usuario_id != self.request.user.id and not self.request.user.is_staff:
            raise exceptions.PermissionDenied('Solo el autor puede eliminar este mensaje.')
        instance.delete()

    def _validar_destino(self, user, actividad, receptor):
        """Exactamente un destino y permisos sobre ese destino."""
        if bool(actividad) == bool(receptor):
            raise exceptions.ValidationError(
                {'detail': 'El mensaje debe dirigirse a una actividad o a un usuario, pero no a ambos.'}
            )
        if actividad:
            if not self._puede_participar_en_chat(user, actividad):
                raise exceptions.PermissionDenied('Solo los participantes confirmados pueden escribir en este chat.')
            if not actividad.chat_abierto:
                raise ChatCerrado()
            return
        if receptor.id == user.id:
            raise exceptions.ValidationError({'detail': 'No puedes enviarte mensajes a ti mismo.'})
        son_amigos = Amistad.objects.filter(
            Q(solicitante=user, receptor=receptor) | Q(solicitante=receptor, receptor=user),
            estado='ACEPTADA'
        ).exists()
        if not son_amigos:
            raise exceptions.PermissionDenied('Solo puedes enviar mensajes privados a tus amigos.')
        hay_bloqueo = Bloqueo.objects.filter(
            Q(bloqueador=user, bloqueado=receptor) | Q(bloqueador=receptor, bloqueado=user)
        ).exists()
        if hay_bloqueo:
            raise exceptions.PermissionDenied('No puedes enviar mensajes a este usuario.')

    @staticmethod
    def _avisar_mensaje(mensaje, autor):
        """Push a quien debe enterarse del mensaje aunque tenga la app en segundo plano."""
        texto = (mensaje.contenido or '')[:120]
        if mensaje.actividad_id:
            actividad = mensaje.actividad
            destinatarios = {actividad.organizador_id}
            destinatarios.update(
                Inscripcion.objects.filter(actividad=actividad, estado='CONFIRMADA')
                .values_list('usuario_id', flat=True)
            )
            destinatarios.discard(autor.id)
            for usuario in Usuario.objects.filter(id__in=destinatarios):
                push_al_confirmar(
                    usuario=usuario,
                    titulo=f"Chat: {actividad.titulo}",
                    cuerpo=f"{autor.username}: {texto}",
                    data={'actividad_id': str(actividad.id), 'tipo': 'MENSAJE_ACTIVIDAD'}
                )
        elif mensaje.receptor_id:
            push_al_confirmar(
                usuario=mensaje.receptor,
                titulo=f"Mensaje de {autor.username}",
                cuerpo=texto,
                data={'amigo_id': str(autor.id), 'amigo_nombre': autor.username, 'tipo': 'MENSAJE_PRIVADO'}
            )

    def perform_create(self, serializer):
        user = self.request.user
        self._validar_destino(
            user,
            serializer.validated_data.get('actividad'),
            serializer.validated_data.get('receptor'),
        )
        contenido = serializer.validated_data.get('contenido', '')
        texto_lower = contenido.lower()

        coincidencias = []
        for palabra in PALABRAS_RIESGO:
            patron = rf"\b{re.escape(palabra)}\b"
            if re.search(patron, texto_lower):
                coincidencias.append(palabra)

        es_sospechoso = len(coincidencias) > 0
        mensaje = serializer.save(usuario=user, sospechoso=es_sospechoso)

        self._avisar_mensaje(mensaje, user)

        if es_sospechoso:
            if mensaje.actividad:
                contexto = f"Actividad #{mensaje.actividad_id}"
            elif mensaje.receptor:
                contexto = f"Privado a {mensaje.receptor.username}"
            else:
                contexto = "Mensaje Privado"

            detalle_alerta = (
                f"[SEGURIDAD] Coincidencias: {', '.join(coincidencias)} | "
                f"Contexto: {contexto} | Mensaje: '{contenido}'"
            )

            reportante_usuario = mensaje.receptor if mensaje.receptor else user

            Reporte.objects.create(
                reportante=reportante_usuario,
                reportado=user,
                actividad=mensaje.actividad,
                motivo='OTRO',
                descripcion=detalle_alerta[:500],
                estado='PENDIENTE',
            )

            registrar_log(
                accion='MENSAJE_SOSPECHOSO_DETECTADO',
                descripcion=f'Usuario {user.username} envió mensaje con términos sensibles: {", ".join(coincidencias)}.',
                modulo='SEGURIDAD',
                nivel='WARNING',
                usuario=user,
                request=self.request
            )
