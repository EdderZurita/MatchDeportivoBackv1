import logging
import unicodedata
from datetime import timedelta
import unicodedata

from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Avg, Count, F, Q
from django.utils import timezone
from rest_framework import exceptions, filters, permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ..firebase_service import enviar_notificacion_push
from ..models import (
    CUPOS_DEL_ORGANIZADOR,
    Actividad,
    Bloqueo,
    Calificacion,
    DispositivoFCM,
    Inscripcion,
    Usuario,
)
from ..serializers import (
    ActividadSerializer,
    InscripcionSerializer,
    UsuarioSerializer,
)
from ..utils import registrar_log

# --- reexports de los módulos extraídos (urls.py y los tests siguen importando desde core.views) ---
from ._comun import push_al_confirmar  # noqa: F401
from .admin import (  # noqa: F401
    AdminLogsListView,
)
from .auth import (  # noqa: F401
    RegistroUsuarioView,
    SolicitarRecuperacionView,
    RestablecerPasswordView,
)
from .calificaciones import (  # noqa: F401
    ValoracionJugadorViewSet,
    ResenaActividadViewSet,
    CalificacionViewSet,
)
from .chat import (  # noqa: F401
    PALABRAS_RIESGO,
    MensajeViewSet,
)
from .social import (  # noqa: F401
    AmistadViewSet,
    ReporteViewSet,
    BloqueoViewSet,
)
from .suscripciones import (  # noqa: F401
    SuscripcionViewSet,
    IniciarSuscripcionView,
    RetornoRegistroTarjetaView,
    EstadoSuscripcionView,
    CancelarSuscripcionView,
)

logger = logging.getLogger(__name__)


class UsuarioViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Búsqueda de usuarios (RF-5) y gestión del perfil deportivo propio (RF-3).
    """
    # Orden explícito: sin él la paginación puede repetir o saltar usuarios entre páginas.
    queryset = Usuario.objects.all().order_by('id')
    serializer_class = UsuarioSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [filters.SearchFilter]
    search_fields = ['username', 'first_name', 'last_name', 'comuna', 'deporte_favorito']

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

    @action(detail=False, methods=['post'], url_path='registrar-fcm', permission_classes=[permissions.IsAuthenticated])
    def registrar_fcm(self, request):
        token = request.data.get('token')
        if not token:
            return Response({'detail': 'Token FCM requerido.'}, status=status.HTTP_400_BAD_REQUEST)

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


# ==========================================
# 2. ACTIVIDADES Y PARTIDOS (RF-8 a RF-15, RF-17, RF-22)
# ==========================================

import unicodedata


def _normalizar_texto(texto):
    """Convierte a minúsculas, quita tildes y homologa basquet/basket."""
    if not texto:
        return ''
    texto = str(texto).lower().strip()
    # Elimina tildes (Básquetbol -> Basquetbol)
    texto = ''.join(c for c in unicodedata.normalize('NFD', texto) if unicodedata.category(c) != 'Mn')
    # Homologa ortografía (basketbol -> basquetbol)
    return texto.replace('basket', 'basquet')


def _calcular_afinidad_partido(act, deporte_user, comuna_user, val_nivel_user, escala_nivel, rep_org=None):
    # 1. Deporte (35 pts) - Cruza 'Básquetbol' con 'BASKETBOL'
    dep_act = _normalizar_texto(act.deporte)
    dep_usr = _normalizar_texto(deporte_user)

    if dep_usr and dep_act:
        score_deporte = 35 if (dep_act in dep_usr or dep_usr in dep_act) else 5
    else:
        score_deporte = 20

    # 2. Comuna (25 pts) - Cruza 'La Pintana' con 'La Pintana'
    com_act = _normalizar_texto(act.comuna)
    com_usr = _normalizar_texto(comuna_user)

    if com_usr and com_act:
        score_ubicacion = 25 if com_usr == com_act else 10
    else:
        score_ubicacion = 15

    # 3. Nivel (25 pts) - Lee 'nivel_esperado' de core_actividad
    nivel_act_raw = getattr(act, 'nivel_esperado', 'INTERMEDIO') or 'INTERMEDIO'
    val_nivel_act = escala_nivel.get(str(nivel_act_raw).strip().upper(), 2)
    diferencia = abs(val_nivel_user - val_nivel_act)
    score_nivel = 25 if diferencia == 0 else (15 if diferencia == 1 else 5)

    # 4. Reputación Organizador (15 pts)
    if rep_org is None:
        rep_org = getattr(act.organizador, 'reputacion_promedio', 5.0)
    rep_org = rep_org or 5.0
    score_reputacion = (float(rep_org) / 5.0) * 15

    score_total = int(round(score_deporte + score_ubicacion + score_nivel + score_reputacion))
    return max(10, min(score_total, 100))


# Máximo de partidos que devuelven "mis actividades" y "mis inscripciones" (los más recientes).
LIMITE_MIS_LISTADOS = 200


def con_cupos_calculados(queryset):
    """Agrega a cada partido la cantidad de inscripciones CONFIRMADAS en la misma consulta.

    `Actividad.cupos_disponibles` usa ese dato y evita una consulta por partido.
    """
    return queryset.annotate(
        confirmados_anotados=Count('inscripciones', filter=Q(inscripciones__estado='CONFIRMADA'))
    )


class ActividadViewSet(viewsets.ModelViewSet):
    """
    Gestión de partidos, filtros de búsqueda, coordenadas para el mapa,
    inscripciones, límite de convocatorias según membresía, motor de matchmaking y notificaciones push.
    """
    serializer_class = ActividadSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    filter_backends = [filters.SearchFilter]
    search_fields = ['titulo', 'descripcion', 'direccion', 'comuna']

    def get_queryset(self):
        # Cierre automático de actividades cuya fecha/hora ya transcurrió
        Actividad.objects.filter(
            fecha_hora__lte=timezone.now(),
            estado__in=['ABIERTA', 'LLENA']
        ).update(estado='FINALIZADA')

        queryset = Actividad.objects.all().select_related('organizador')
        if self.action in ('list', 'retrieve'):
            queryset = con_cupos_calculados(queryset)
        deporte = self.request.query_params.get('deporte')
        comuna = self.request.query_params.get('comuna')
        estado = self.request.query_params.get('estado')
        organizador = self.request.query_params.get('organizador')

        if deporte:
            queryset = queryset.filter(deporte=deporte)
        if comuna:
            queryset = queryset.filter(comuna__icontains=comuna)
        if estado:
            queryset = queryset.filter(estado=estado)

        if organizador is not None:
            organizador_limpio = organizador.strip()
            if not organizador_limpio:
                return queryset.none()
            if organizador_limpio.isdigit():
                queryset = queryset.filter(organizador_id=int(organizador_limpio))
            else:
                queryset = queryset.filter(organizador__username__iexact=organizador_limpio)

        # El annotate con Count agrupa y Django ignora Meta.ordering: se fija el orden aquí.
        # Mismo orden de siempre (más reciente primero) más desempate por id.
        return queryset.order_by('-fecha_hora', 'id')

    def perform_create(self, serializer):
        """
        RF-8 / RF-22: Creación de partidos con validación de membresía y auditoría.
        """
        usuario = self.request.user

        if not getattr(usuario, 'es_premium', False):
            hoy = timezone.localdate()  # fecha local (Chile), igual que creado_en__date
            actividades_hoy = Actividad.objects.filter(
                organizador=usuario,
                creado_en__date=hoy
            ).exclude(estado='CANCELADA').count()

            if actividades_hoy >= 1:
                registrar_log(
                    accion='LIMITE_DIARIO_BLOQUEADO',
                    descripcion=f'El usuario {usuario.username} intentó publicar un segundo partido sin suscripción Premium.',
                    modulo='ACTIVIDADES',
                    nivel='WARNING',
                    usuario=usuario,
                    request=self.request
                )
                raise exceptions.PermissionDenied(
                    'Has alcanzado el límite diario de 1 partido para el Plan Gratuito. '
                    'Pásate a MatchDeportivo Premium para organizar actividades ilimitadas.'
                )

        actividad = serializer.save(organizador=usuario)

        registrar_log(
            accion='PARTIDO_CREADO',
            descripcion=f'{usuario.username} publicó el partido "{actividad.titulo}" ({actividad.deporte}) en {actividad.comuna}.',
            modulo='ACTIVIDADES',
            nivel='SUCCESS',
            usuario=usuario,
            request=self.request
        )

    def perform_update(self, serializer):
        """
        Bloquea la edición si no es el creador o si la actividad ya ocurrió.
        RF-13 / RF-17: Notifica vía push a todos los inscritos ante cualquier modificación.
        """
        actividad_anterior = self.get_object()

        if actividad_anterior.organizador != self.request.user and not self.request.user.is_staff:
            raise exceptions.PermissionDenied('Solo el organizador puede editar esta actividad.')

        if actividad_anterior.fecha_hora <= timezone.now() or actividad_anterior.estado == 'FINALIZADA':
            raise serializers.ValidationError(
                {'detail': 'Esta actividad ya finalizó y forma parte del histórico; no se puede editar.'}
            )

        # Capturar valores previos para detectar qué modificó el organizador
        titulo_anterior = actividad_anterior.titulo
        fecha_antigua = actividad_anterior.fecha_hora
        direccion_anterior = actividad_anterior.direccion
        comuna_anterior = actividad_anterior.comuna
        cupos_anteriores = actividad_anterior.cupos_totales
        nivel_anterior = actividad_anterior.nivel_esperado
        descripcion_anterior = actividad_anterior.descripcion

        actividad_guardada = serializer.save()

        # Identificar cambios realizados
        cambios = []
        if fecha_antigua != actividad_guardada.fecha_hora:
            fecha_local = timezone.localtime(actividad_guardada.fecha_hora)
            cambios.append(f"horario ({fecha_local.strftime('%d/%m a las %H:%M')} hrs)")

        if direccion_anterior != actividad_guardada.direccion or comuna_anterior != actividad_guardada.comuna:
            cambios.append(f"ubicación ({actividad_guardada.direccion}, {actividad_guardada.comuna})")

        if titulo_anterior != actividad_guardada.titulo:
            cambios.append("título")

        if (
            cupos_anteriores != actividad_guardada.cupos_totales
            or nivel_anterior != actividad_guardada.nivel_esperado
            or descripcion_anterior != actividad_guardada.descripcion
        ):
            cambios.append("detalles del encuentro")

        # Enviar notificación push a inscritos confirmados y pendientes
        if cambios:
            resumen_cambios = ", ".join(cambios)
            inscritos = Inscripcion.objects.filter(
                actividad=actividad_guardada,
                estado__in=['CONFIRMADA', 'PENDIENTE']
            ).exclude(usuario=self.request.user).select_related('usuario')

            for insc in inscritos:
                enviar_notificacion_push(
                    usuario=insc.usuario,
                    titulo=f"Partido actualizado: {actividad_guardada.titulo}",
                    cuerpo=f"El organizador modificó: {resumen_cambios}.",
                    data={
                        'actividad_id': str(actividad_guardada.id),
                        'tipo': 'ACTIVIDAD_EDITADA'
                    }
                )

            registrar_log(
                accion='PARTIDO_EDITADO',
                descripcion=(
                    f'El organizador {self.request.user.username} editó el partido '
                    f'"{actividad_guardada.titulo}" (cambios: {resumen_cambios}).'
                ),
                modulo='ACTIVIDADES',
                nivel='INFO',
                usuario=self.request.user,
                request=self.request
            )

    def perform_destroy(self, instance):
        """RF-13 / RF-17: Cancelación lógica por parte del organizador con notificación push y auditoría."""
        if instance.organizador != self.request.user and not self.request.user.is_staff:
            registrar_log(
                accion='CANCELACION_NO_AUTORIZADA',
                descripcion=f'{self.request.user.username} intentó cancelar la actividad #{instance.id} de otro organizador.',
                modulo='SEGURIDAD',
                nivel='ERROR',
                usuario=self.request.user,
                request=self.request
            )
            raise exceptions.PermissionDenied('Solo el organizador puede cancelar o eliminar la actividad.')

        if instance.fecha_hora <= timezone.now() or instance.estado == 'FINALIZADA':
            raise serializers.ValidationError(
                {'detail': 'No se puede cancelar una actividad que ya finalizó.'}
            )

        instance.estado = 'CANCELADA'
        instance.save()

        inscritos = Inscripcion.objects.filter(
            actividad=instance,
            estado__in=['CONFIRMADA', 'PENDIENTE']
        ).exclude(usuario=self.request.user).select_related('usuario')

        for insc in inscritos:
            enviar_notificacion_push(
                usuario=insc.usuario,
                titulo=f"Partido cancelado: {instance.titulo}",
                cuerpo="El organizador ha cancelado esta convocatoria deportiva.",
                data={
                    'actividad_id': str(instance.id),
                    'tipo': 'ACTIVIDAD_CANCELADA'
                }
            )

        registrar_log(
            accion='PARTIDO_CANCELADO',
            descripcion=f'{self.request.user.username} canceló la convocatoria "{instance.titulo}" (ID #{instance.id}).',
            modulo='ACTIVIDADES',
            nivel='INFO',
            usuario=self.request.user,
            request=self.request
        )

    # ==========================================
    # MOTOR DE MATCHMAKING (AFINIDAD DEPORTIVA)
    # ==========================================
    @action(detail=False, methods=['get'], url_path='recomendadas', permission_classes=[permissions.IsAuthenticated])
    def recomendadas(self, request):
        usuario = request.user
        ahora = timezone.now()
        if not getattr(usuario, 'es_premium', False):
            return Response(
                {
                    'detail': 'El algoritmo de Matchmaking por afinidad es exclusivo para miembros Premium.',
                    'codigo': 403
                },
                status=status.HTTP_403_FORBIDDEN
            )

        ahora = timezone.now()
        # 1. Filtro en BD sin 'cupos_disponibles' (solo campos reales)
        candidatas = con_cupos_calculados(Actividad.objects.filter(
            estado='ABIERTA',
            fecha_hora__gt=ahora,
        ).exclude(organizador=usuario).select_related('organizador'))

        # Excluir partidos donde ya está inscrito o en espera
        inscrito_ids = Inscripcion.objects.filter(
            usuario=usuario,
            estado__in=['CONFIRMADA', 'PENDIENTE', 'EXPULSADA']
        ).values_list('actividad_id', flat=True)
        candidatas = candidatas.exclude(id__in=inscrito_ids)

        # Excluir usuarios bloqueados
        bloqueos = set(Bloqueo.objects.filter(bloqueador=usuario).values_list('bloqueado_id', flat=True))
        bloqueos.update(Bloqueo.objects.filter(bloqueado=usuario).values_list('bloqueador_id', flat=True))
        if bloqueos:
            candidatas = candidatas.exclude(organizador_id__in=bloqueos)

        # 2. Solo partidos con cupo libre, resuelto en la misma consulta
        candidatas_con_cupo = list(candidatas.filter(confirmados_anotados__lt=F('cupos_totales') - CUPOS_DEL_ORGANIZADOR))

        # 3. Datos del usuario
        deporte_user = usuario.deporte_favorito
        comuna_user = usuario.comuna
        nivel_user = usuario.nivel_habilidad

        escala_nivel = {'PRINCIPIANTE': 1, 'INTERMEDIO': 2, 'AVANZADO': 3}
        val_nivel_user = escala_nivel.get(str(nivel_user).strip().upper(), 2)

        # Reputación de todos los organizadores en una sola consulta (en vez de una por partido)
        promedios = dict(
            Calificacion.objects.filter(
                evaluado_id__in={act.organizador_id for act in candidatas_con_cupo}
            ).order_by().values_list('evaluado_id').annotate(promedio=Avg('puntuacion'))
        )

        # 4. Cálculo de afinidad
        partidos_puntuados = [
            {
                'actividad': act,
                'afinidad': _calcular_afinidad_partido(
                    act, deporte_user, comuna_user, val_nivel_user, escala_nivel,
                    rep_org=round(promedios[act.organizador_id], 2) if act.organizador_id in promedios else 5.0,
                )
            }
            for act in candidatas_con_cupo
        ]

        partidos_puntuados.sort(key=lambda x: x['afinidad'], reverse=True)

        resultados = []
        for item in partidos_puntuados[:25]:
            data = self.get_serializer(item['actividad']).data
            data['porcentaje_match'] = item['afinidad']
            resultados.append(data)

        return Response(resultados, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='mis-actividades', permission_classes=[permissions.IsAuthenticated])
    def mis_actividades(self, request):
        propias = con_cupos_calculados(
            Actividad.objects.filter(organizador=request.user).select_related('organizador')
        ).order_by('-fecha_hora')[:LIMITE_MIS_LISTADOS]
        serializer = self.get_serializer(propias, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='mis-inscripciones', permission_classes=[permissions.IsAuthenticated])
    def mis_inscripciones(self, request):
        inscripciones = Inscripcion.objects.filter(
            usuario=request.user,
            estado__in=['CONFIRMADA', 'PENDIENTE']
        ).select_related('actividad', 'actividad__organizador').order_by('-actividad__fecha_hora')[:LIMITE_MIS_LISTADOS]
        inscripciones = list(inscripciones)

        # Cupos de todos esos partidos en una sola consulta (en vez de una por partido)
        confirmados = dict(
            Inscripcion.objects.filter(
                actividad_id__in=[i.actividad_id for i in inscripciones],
                estado='CONFIRMADA',
            ).values_list('actividad_id').annotate(total=Count('id'))
        )

        data = []
        for insc in inscripciones:
            insc.actividad.confirmados_anotados = confirmados.get(insc.actividad_id, 0)
            item = ActividadSerializer(insc.actividad).data
            item['mi_estado_inscripcion'] = insc.estado
            data.append(item)

        return Response(data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def inscribirse(self, request, pk=None):
        try:
            with transaction.atomic():
                actividad = Actividad.objects.select_for_update().get(pk=pk)

                if actividad.estado != 'ABIERTA':
                    return Response(
                        {'detail': f'La actividad no está abierta a postulaciones (Estado: {actividad.estado}).'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                if actividad.organizador == request.user:
                    return Response(
                        {'detail': 'Eres el organizador de este partido.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                if actividad.cupos_disponibles <= 0:
                    return Response(
                        {'detail': 'No quedan cupos disponibles en este partido.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                inscripcion_existente = Inscripcion.objects.filter(
                    actividad=actividad,
                    usuario=request.user
                ).first()

                if inscripcion_existente:
                    if inscripcion_existente.estado == 'EXPULSADA':
                        return Response(
                            {'detail': 'Fuiste retirado de esta convocatoria y no puedes volver a solicitar cupo.'},
                            status=status.HTTP_400_BAD_REQUEST
                        )
                    if inscripcion_existente.estado == 'CONFIRMADA':
                        return Response(
                            {'detail': 'Ya estás confirmado en este partido.'},
                            status=status.HTTP_400_BAD_REQUEST
                        )
                    if inscripcion_existente.estado == 'PENDIENTE':
                        return Response(
                            {'detail': 'Ya tienes una solicitud pendiente de aprobación para este partido.'},
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    inscripcion_existente.estado = 'PENDIENTE'
                    inscripcion_existente.save()
                else:
                    Inscripcion.objects.create(
                        actividad=actividad,
                        usuario=request.user,
                        estado='PENDIENTE'
                    )

                registrar_log(
                    accion='SOLICITUD_INSCRIPCION',
                    descripcion=f'{request.user.username} solicitó unirse al partido "{actividad.titulo}".',
                    modulo='ACTIVIDADES',
                    nivel='INFO',
                    usuario=request.user,
                    request=request
                )

                push_al_confirmar(
                    usuario=actividad.organizador,
                    titulo="Nueva solicitud para tu partido",
                    cuerpo=f"{request.user.username} quiere unirse a '{actividad.titulo}'.",
                    data={'actividad_id': str(actividad.id), 'tipo': 'SOLICITUD_RECIBIDA'}
                )

                return Response(
                    {
                        'detail': 'Solicitud enviada con éxito. Esperando aprobación del organizador.',
                        'estado': 'PENDIENTE'
                    },
                    status=status.HTTP_201_CREATED
                )
        except Actividad.DoesNotExist:
            return Response({'detail': 'Partido no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def abandonar(self, request, pk=None):
        try:
            with transaction.atomic():
                actividad = Actividad.objects.select_for_update().get(pk=pk)
                inscripcion = Inscripcion.objects.filter(
                    actividad=actividad,
                    usuario=request.user
                ).first()

                if not inscripcion or inscripcion.estado not in ['CONFIRMADA', 'PENDIENTE']:
                    return Response(
                        {'detail': 'No tienes una inscripción o solicitud activa en este partido.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # CU-05 E1: no se puede abandonar una actividad que ya comenzó o terminó.
                ahora = timezone.now()
                if actividad.estado in ('FINALIZADA', 'CANCELADA') or actividad.fecha_hora <= ahora:
                    return Response(
                        {'detail': 'No puedes abandonar una actividad que ya comenzó o terminó.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # CU-05 A1/A2: con 2 horas o menos de anticipación queda registrada
                # como cancelación tardía (el cupo se libera en ambos casos).
                es_tardia = (actividad.fecha_hora - ahora) <= timedelta(hours=2)

                estaba_confirmada = (inscripcion.estado == 'CONFIRMADA')
                inscripcion.estado = 'CANCELADA'
                inscripcion.save()

                if estaba_confirmada and actividad.estado == 'LLENA':
                    actividad.estado = 'ABIERTA'
                    actividad.save()

                if es_tardia:
                    registrar_log(
                        accion='CANCELACION_TARDIA',
                        descripcion=(
                            f'{request.user.username} abandonó "{actividad.titulo}" '
                            f'con 2 horas o menos de anticipación (actividad #{actividad.id}).'
                        ),
                        modulo='ACTIVIDADES',
                        nivel='WARNING',
                        usuario=request.user,
                        request=request
                    )

                registrar_log(
                    accion='PARTICIPANTE_ABANDONO',
                    descripcion=f'{request.user.username} canceló su inscripción en "{actividad.titulo}".',
                    modulo='ACTIVIDADES',
                    nivel='INFO',
                    usuario=request.user,
                    request=request
                )

                push_al_confirmar(
                    usuario=actividad.organizador,
                    titulo="Se liberó un cupo" if not es_tardia else "Cancelación de último minuto",
                    cuerpo=f"{request.user.username} dejó el partido '{actividad.titulo}'.",
                    data={'actividad_id': str(actividad.id), 'tipo': 'PARTICIPANTE_ABANDONO'}
                )

                return Response(
                    {
                        'detail': 'Has cancelado tu participación en este partido.',
                        'cancelacion_tardia': es_tardia,
                    },
                    status=status.HTTP_200_OK
                )
        except Actividad.DoesNotExist:
            return Response({'detail': 'Partido no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def gestionar_participante(self, request, pk=None):
        try:
            with transaction.atomic():
                actividad = Actividad.objects.select_for_update().get(pk=pk)

                if actividad.organizador != request.user and not request.user.is_staff:
                    return Response(
                        {'detail': 'Solo el organizador puede gestionar participantes.'},
                        status=status.HTTP_403_FORBIDDEN
                    )

                usuario_id = request.data.get('usuario_id')
                nuevo_estado = request.data.get('estado')

                if not usuario_id or not nuevo_estado:
                    return Response(
                        {'detail': 'Debe proveer usuario_id y estado.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                estados_validos = ['CONFIRMADA', 'RECHAZADA', 'EXPULSADA', 'CANCELADA']
                if nuevo_estado not in estados_validos:
                    return Response(
                        {'detail': f'Estado {nuevo_estado} no es válido. Opciones: {estados_validos}'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                inscripcion = Inscripcion.objects.filter(
                    actividad=actividad,
                    usuario_id=usuario_id
                ).select_related('usuario').first()

                if not inscripcion:
                    return Response(
                        {'detail': 'Inscripción no encontrada.'},
                        status=status.HTTP_404_NOT_FOUND
                    )

                if nuevo_estado == 'CONFIRMADA' and inscripcion.estado != 'CONFIRMADA':
                    if actividad.cupos_disponibles <= 0:
                        return Response(
                            {'detail': 'No quedan cupos libres para confirmar a este jugador.'},
                            status=status.HTTP_400_BAD_REQUEST
                        )

                inscripcion.estado = nuevo_estado
                inscripcion.save()

                if actividad.cupos_disponibles <= 0:
                    actividad.estado = 'LLENA'
                    actividad.save()
                elif actividad.estado == 'LLENA' and actividad.cupos_disponibles > 0:
                    actividad.estado = 'ABIERTA'
                    actividad.save()

                if nuevo_estado == 'CONFIRMADA':
                    enviar_notificacion_push(
                        usuario=inscripcion.usuario,
                        titulo="¡Solicitud Aceptada!",
                        cuerpo=f"Fuiste confirmado en el partido '{actividad.titulo}'.",
                        data={'actividad_id': str(actividad.id), 'tipo': 'SOLICITUD_ACEPTADA'}
                    )
                elif nuevo_estado == 'RECHAZADA':
                    enviar_notificacion_push(
                        usuario=inscripcion.usuario,
                        titulo="Solicitud no admitida",
                        cuerpo=f"Tu solicitud para el partido '{actividad.titulo}' no fue aceptada.",
                        data={'actividad_id': str(actividad.id), 'tipo': 'SOLICITUD_RECHAZADA'}
                    )
                elif nuevo_estado == 'EXPULSADA':
                    enviar_notificacion_push(
                        usuario=inscripcion.usuario,
                        titulo="Convocatoria actualizada",
                        cuerpo=f"Has sido retirado del partido '{actividad.titulo}'.",
                        data={'actividad_id': str(actividad.id), 'tipo': 'EXPULSION'}
                    )

                registrar_log(
                    accion=f'PARTICIPANTE_{nuevo_estado}',
                    descripcion=f'{request.user.username} cambió el estado de {inscripcion.usuario.username} a {nuevo_estado} en "{actividad.titulo}".',
                    modulo='ACTIVIDADES',
                    nivel='INFO',
                    usuario=request.user,
                    request=request
                )

                mensajes = {
                    'CONFIRMADA': 'Participante aceptado con éxito en el partido.',
                    'RECHAZADA': 'Solicitud de inscripción rechazada.',
                    'EXPULSADA': 'Participante expulsado de la convocatoria.',
                    'CANCELADA': 'Inscripción cancelada.',
                }

                return Response(
                    {
                        'detail': mensajes.get(nuevo_estado, f'Estado actualizado a {nuevo_estado}.'),
                        'estado': nuevo_estado
                    },
                    status=status.HTTP_200_OK
                )
        except Actividad.DoesNotExist:
            return Response({'detail': 'Partido no encontrado.'}, status=status.HTTP_404_NOT_FOUND)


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


