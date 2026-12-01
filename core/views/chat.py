"""Mensajería: chat grupal de partidos y chats privados."""
import logging
import re

from django.db.models import Q
from rest_framework import exceptions, permissions, viewsets

from ..models import (
    Actividad,
    Amistad,
    Bloqueo,
    Inscripcion,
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
                data={'amigo_id': str(autor.id), 'tipo': 'MENSAJE_PRIVADO'}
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
