"""Usuarios: búsqueda, perfil propio y suspensión de cuentas."""
import logging

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as ErrorDeValidacion
from django.db.models import Q
from rest_framework import filters, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken

from ..errores import error_api
from ..cuenta import NoSePuedeEliminar
from ..cuenta import eliminar_cuenta as eliminar_cuenta_usuario
from ..models import (
    Actividad,
    Amistad,
    DispositivoFCM,
    Inscripcion,
    Usuario,
)
from ..serializers import (
    UsuarioSerializer,
)
from ..sesiones import cerrar_todas_las_sesiones
from ..utils import registrar_log

logger = logging.getLogger(__name__)


class EliminarCuentaThrottle(UserRateThrottle):
    """Tope por usuario (tasa `eliminar_cuenta` en settings): frena adivinar la contraseña."""
    scope = 'eliminar_cuenta'


class CambiarPasswordThrottle(UserRateThrottle):
    """Tope por usuario (tasa `cambiar_clave` en settings): frena adivinar la contraseña actual."""
    scope = 'cambiar_clave'


class UsuarioViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Búsqueda de usuarios (RF-5) y gestión del perfil deportivo propio (RF-3).
    """
    # Orden explícito: sin él la paginación puede repetir o saltar usuarios entre páginas.
    queryset = Usuario.objects.filter(eliminada_en__isnull=True).order_by('id')
    serializer_class = UsuarioSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [filters.SearchFilter]
    search_fields = ['username', 'first_name', 'last_name', 'comuna', 'deporte_favorito']

    def retrieve(self, request, *args, **kwargs):
        """Perfil de una persona, con su relación de amistad con quien lo mira.

        `estado_amistad` solo va en el detalle (en los listados costaría una consulta por fila):
        YO, AMIGOS, ENVIADA (le pedí amistad), RECIBIDA (me la pidió) o NINGUNA.
        """
        instancia = self.get_object()
        datos = dict(self.get_serializer(instancia).data)
        datos['estado_amistad'] = self._estado_amistad(request.user, instancia)
        return Response(datos)

    @staticmethod
    def _estado_amistad(mirando, otro):
        if mirando.pk == otro.pk:
            return 'YO'
        relacion = Amistad.objects.filter(
            Q(solicitante=mirando, receptor=otro) | Q(solicitante=otro, receptor=mirando)
        ).first()
        if relacion is None:
            return 'NINGUNA'
        if relacion.estado == 'ACEPTADA':
            return 'AMIGOS'
        if relacion.solicitante_id == mirando.pk:
            # Una solicitud rechazada se sigue viendo como enviada: no se le avisa a quien la hizo.
            return 'ENVIADA'
        return 'RECIBIDA' if relacion.estado == 'PENDIENTE' else 'NINGUNA'

    @action(detail=False, methods=['get', 'patch', 'put'], permission_classes=[permissions.IsAuthenticated])
    def mi_perfil(self, request):
        usuario = request.user
        if request.method == 'GET':
            serializer = self.get_serializer(usuario)
            return Response(serializer.data)

        serializer = self.get_serializer(usuario, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        registrar_log(
            accion='PERFIL_ACTUALIZADO',
            descripcion=f'El usuario {usuario.username} actualizó sus datos de perfil deportivo.',
            modulo='USUARIOS',
            nivel='INFO',
            usuario=usuario,
            request=request
        )
        return Response(serializer.data)

    @action(
        detail=False, methods=['post'], url_path='eliminar-cuenta',
        permission_classes=[permissions.IsAuthenticated],
        throttle_classes=[EliminarCuentaThrottle],
    )
    def eliminar_cuenta(self, request):
        """Elimina la cuenta de quien la pide (exigido por Google Play y la App Store).
        Pide la contraseña para que un token robado no pueda borrar la cuenta."""
        usuario = request.user
        if not usuario.check_password(request.data.get('password') or ''):
            registrar_log(
                accion='CUENTA_ELIMINACION_CLAVE_INCORRECTA',
                descripcion='Intento de eliminar la cuenta con contraseña incorrecta.',
                modulo='USUARIOS',
                nivel='WARNING',
                usuario=usuario,
                request=request,
            )
            return error_api('La contraseña no es correcta.', 'password_incorrecta', status.HTTP_400_BAD_REQUEST)
        try:
            eliminar_cuenta_usuario(usuario, request)
        except NoSePuedeEliminar as exc:
            return error_api(exc.mensaje, 'cuenta_no_eliminable', exc.estado)
        return Response({'detail': 'Tu cuenta fue eliminada.'}, status=status.HTTP_200_OK)

    @action(
        detail=False, methods=['post'], url_path='cambiar-password',
        permission_classes=[permissions.IsAuthenticated],
        throttle_classes=[CambiarPasswordThrottle],
    )
    def cambiar_password(self, request):
        """Cambia la contraseña de quien la pide. Exige la actual: un token robado no basta."""
        usuario = request.user
        actual = request.data.get('password_actual') or ''
        nueva = request.data.get('password_nueva') or ''
        if not usuario.check_password(actual):
            registrar_log(
                accion='PASSWORD_CAMBIO_CLAVE_ACTUAL_INCORRECTA',
                descripcion='Intento de cambiar la contraseña con la contraseña actual incorrecta.',
                modulo='USUARIOS',
                nivel='WARNING',
                usuario=usuario,
                request=request,
            )
            return error_api('La contraseña actual no es correcta.', 'password_incorrecta', status.HTTP_400_BAD_REQUEST)
        if not nueva:
            return error_api('Escribe la nueva contraseña.', 'password_requerida', status.HTTP_400_BAD_REQUEST)
        if nueva == actual:
            return Response(
                {'detail': 'La nueva contraseña debe ser distinta de la actual.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            validate_password(nueva, user=usuario)
        except ErrorDeValidacion as exc:
            return error_api(' '.join(exc.messages), 'password_invalida', status.HTTP_400_BAD_REQUEST)
        usuario.set_password(nueva)
        usuario.save(update_fields=['password'])
        # Las demás sesiones (otros teléfonos, un token robado) dejan de poder renovarse.
        # Este teléfono recibe tokens nuevos para seguir con la sesión abierta.
        cerrar_todas_las_sesiones(usuario)
        refresco = RefreshToken.for_user(usuario)
        registrar_log(
            accion='PASSWORD_CAMBIADO',
            descripcion=f'El usuario {usuario.username} cambió su contraseña desde su perfil.',
            modulo='USUARIOS',
            nivel='SUCCESS',
            usuario=usuario,
            request=request,
        )
        return Response(
            {
                'detail': 'Tu contraseña fue actualizada.',
                'access': str(refresco.access_token),
                'refresh': str(refresco),
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=['post'], url_path='registrar-fcm', permission_classes=[permissions.IsAuthenticated])
    def registrar_fcm(self, request):
        token = request.data.get('token')
        if not token:
            return error_api('Token FCM requerido.', 'token_requerido', status.HTTP_400_BAD_REQUEST)

        DispositivoFCM.objects.update_or_create(
            token=token,
            defaults={'usuario': request.user}
        )
        return Response({'detail': 'Token registrado exitosamente.'}, status=status.HTTP_200_OK)

    # ==========================================
    # RF-7: HISTORIAL DE PARTICIPACIÓN DEPORTIVA
    # ==========================================
    @action(detail=True, methods=['get'])
    def historial(self, request, pk=None):
        """RF-7: Retorna las actividades donde el usuario participó o fue organizador."""
        usuario = self.get_object()

        # 1. Partidos organizados por el usuario
        organizados = Actividad.objects.filter(organizador=usuario).order_by('-fecha_hora')

        # 2. Partidos donde se inscribió y confirmó asistencia
        inscripciones = Inscripcion.objects.filter(
            usuario=usuario,
            estado='CONFIRMADA'
        ).select_related('actividad').order_by('-actividad__fecha_hora')

        historial = []
        ids_vistos = set()

        for act in organizados:
            ids_vistos.add(act.id)
            historial.append({
                'id': act.id,
                'titulo': act.titulo,
                'deporte': act.get_deporte_display() if hasattr(act, 'get_deporte_display') else act.deporte,
                'fecha_hora': act.fecha_hora.isoformat(),
                'comuna': act.comuna,
                'direccion': act.direccion,
                'rol': 'ORGANIZADOR',
                'estado': act.estado,
            })

        for insc in inscripciones:
            act = insc.actividad
            if act.id not in ids_vistos:
                ids_vistos.add(act.id)
                historial.append({
                    'id': act.id,
                    'titulo': act.titulo,
                    'deporte': act.get_deporte_display() if hasattr(act, 'get_deporte_display') else act.deporte,
                    'fecha_hora': act.fecha_hora.isoformat(),
                    'comuna': act.comuna,
                    'direccion': act.direccion,
                    'rol': 'PARTICIPANTE',
                    'estado': act.estado,
                })

        historial.sort(key=lambda x: x['fecha_hora'], reverse=True)
        return Response(historial)

    @action(detail=True, methods=['post'], url_path='cambiar-estado-cuenta', permission_classes=[permissions.IsAdminUser])
    def cambiar_estado_cuenta(self, request, pk=None):
        """RF-26: Permite a un administrador suspender o reactivar una cuenta."""
        usuario = self.get_object()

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

        motivo = request.data.get('motivo', '').strip()
        if not motivo:
            motivo = 'Decisión administrativa / Infracción a normas comunitarias.'

        usuario.is_active = not usuario.is_active
        usuario.save()

        nuevo_estado_str = "ACTIVA" if usuario.is_active else "SUSPENDIDA"
        accion_log = "USUARIO_REACTIVADO" if usuario.is_active else "USUARIO_SUSPENDIDO"
        nivel_log = "INFO" if usuario.is_active else "WARNING"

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
