"""Eliminación de cuenta por la propia persona.

Se anonimiza en vez de borrar la fila: casi todas las relaciones del usuario son CASCADE,
así que borrarlo arrastraría los partidos que organizó (con las inscripciones, el chat y las
calificaciones de los demás jugadores). Lo que se borra es lo personal; lo que se conserva
queda sin identidad (username `eliminado_<id>`).

Se borra: datos del perfil, contraseña (queda inutilizable), tokens push, códigos de
recuperación, amistades, bloqueos y mensajes privados; el correo y el username salen de los
registros de auditoría de la persona; y el cliente en Flow.
Se conserva, sin identidad: partidos pasados, mensajes de chat de partidos, calificaciones y
reseñas, reportes (moderación) y el registro de auditoría (IP incluida), la suscripción
(trazabilidad de pagos, sin el cliente de Flow).
"""
import logging
import re

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .flow_service import FlowService
from .models import (
    Actividad,
    Amistad,
    Bloqueo,
    CodigoRecuperacion,
    DispositivoFCM,
    Inscripcion,
    Mensaje,
    RegistroActividad,
    Suscripcion,
)
from .models.usuarios import PREFIJO_ELIMINADO
from .textos import texto_de_actividad
from .utils import registrar_log

logger = logging.getLogger(__name__)


class NoSePuedeEliminar(Exception):
    """La cuenta no se eliminó. `mensaje` se muestra a la persona; `estado` es el HTTP."""

    def __init__(self, mensaje, estado=400):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.estado = estado


def _flow_fallo(respuesta):
    """Flow responde con `code` y `message` cuando hay un error; FlowService agrega
    `error_conexion` si no respondió y `text` si la respuesta no era JSON."""
    return (
        not isinstance(respuesta, dict)
        or 'code' in respuesta
        or 'text' in respuesta
        or 'error_conexion' in respuesta
    )


def _cerrar_partidos(usuario, ahora):
    from .views._comun import (
        push_al_confirmar,  # import tardío: evita un ciclo con core.views
    )

    futuras = Actividad.objects.filter(
        organizador=usuario, fecha_hora__gt=ahora, estado__in=['ABIERTA', 'LLENA']
    )
    for actividad in futuras:
        inscritos = list(
            Inscripcion.objects.filter(actividad=actividad, estado__in=['CONFIRMADA', 'PENDIENTE'])
            .exclude(usuario=usuario)
            .select_related('usuario')
        )
        actividad.estado = 'CANCELADA'
        actividad.save()
        for inscripcion in inscritos:
            push_al_confirmar(
                usuario=inscripcion.usuario,
                titulo=f'{texto_de_actividad(actividad).nombre.capitalize()} {texto_de_actividad(actividad).cancelado}: {actividad.titulo}',
                cuerpo='El organizador eliminó su cuenta y la convocatoria se canceló.',
                data={'actividad_id': str(actividad.id), 'tipo': 'ACTIVIDAD_CANCELADA'},
            )

    # Sus lugares en partidos ajenos que aún no se juegan: se liberan (las señales reabren
    # el partido si estaba lleno). Se guarda uno a uno para que esas señales se ejecuten.
    ajenas = (
        Inscripcion.objects.filter(
            usuario=usuario,
            actividad__fecha_hora__gt=ahora,
            estado__in=['CONFIRMADA', 'PENDIENTE', 'EN_ESPERA'],
        )
        .exclude(actividad__organizador=usuario)
        .select_related('actividad')
    )
    for inscripcion in ajenas:
        inscripcion.estado = 'CANCELADA'
        inscripcion.save()


def _borrar_vinculos(usuario):
    DispositivoFCM.objects.filter(usuario=usuario).delete()
    CodigoRecuperacion.objects.filter(usuario=usuario).delete()
    Amistad.objects.filter(Q(solicitante=usuario) | Q(receptor=usuario)).delete()
    Bloqueo.objects.filter(Q(bloqueador=usuario) | Q(bloqueado=usuario)).delete()
    Mensaje.objects.filter(receptor__isnull=False).filter(
        Q(usuario=usuario) | Q(receptor=usuario)
    ).delete()


def _cerrar_suscripcion(suscripcion, ahora):
    if suscripcion is None:
        return
    if suscripcion.estado in ('ACTIVA', 'CANCELADA'):
        suscripcion.estado = 'CANCELADA'
        suscripcion.fecha_vencimiento = ahora
    suscripcion.flow_customer_id = None
    suscripcion.flow_token = None
    suscripcion.save()


def _quitar_datos_de_los_logs(usuario, username, email):
    cambiados = []
    for registro in RegistroActividad.objects.filter(usuario=usuario).iterator():
        texto = registro.descripcion
        if email:
            texto = texto.replace(email, '[correo eliminado]')
        if username:
            texto = re.sub(rf'(?<!\w){re.escape(username)}(?!\w)', '[usuario eliminado]', texto)
        if texto != registro.descripcion:
            registro.descripcion = texto
            cambiados.append(registro)
    RegistroActividad.objects.bulk_update(cambiados, ['descripcion'], batch_size=500)


def _anonimizar(usuario, ahora):
    usuario.username = f'{PREFIJO_ELIMINADO}{usuario.id}'
    usuario.email = f'{PREFIJO_ELIMINADO}{usuario.id}@eliminado.invalid'
    usuario.first_name = ''
    usuario.last_name = ''
    usuario.telefono = None
    usuario.comuna = None
    usuario.deporte_favorito = None
    usuario.biografia = None
    usuario.foto_perfil = None
    usuario.fecha_nacimiento = None
    usuario.genero = None
    usuario.orientacion = None
    usuario.orientacion_visible = False
    usuario.es_premium = False
    usuario.is_active = False
    usuario.set_unusable_password()
    usuario.eliminada_en = ahora
    usuario.save()


def eliminar_cuenta(usuario, request=None):
    """Elimina (anonimiza) la cuenta de `usuario`. Lanza NoSePuedeEliminar si no se pudo."""
    if usuario.is_staff or usuario.is_superuser:
        raise NoSePuedeEliminar(
            'Las cuentas de administración no se eliminan desde la app. '
            'Pide a otra persona administradora que te quite el permiso primero.',
            403,
        )

    suscripcion = Suscripcion.objects.filter(usuario=usuario).first()
    customer_id = suscripcion.flow_customer_id if suscripcion else None

    # Con Premium activo, primero se detiene el cobro. Si Flow falla no se borra nada:
    # no se puede dejar cobrando a alguien que ya no tiene cuenta.
    if suscripcion and suscripcion.estado == 'ACTIVA' and suscripcion.flow_subscription_id:
        respuesta = FlowService.cancelar_suscripcion(
            suscripcion.flow_subscription_id, al_final_del_periodo=False
        )
        if _flow_fallo(respuesta):
            logger.warning('flow: no se pudo cancelar la suscripcion al eliminar la cuenta %s', usuario.id)
            registrar_log(
                accion='CUENTA_ELIMINACION_BLOQUEADA',
                descripcion='No se eliminó la cuenta: Flow no pudo cancelar la suscripción Premium.',
                modulo='PAGOS',
                nivel='ERROR',
                usuario=usuario,
                request=request,
            )
            raise NoSePuedeEliminar(
                'No pudimos cancelar tu suscripción Premium en Flow, así que tu cuenta no se eliminó. '
                'Inténtalo de nuevo en unos minutos.',
                502,
            )

    username, email = usuario.username, usuario.email
    ahora = timezone.now()
    with transaction.atomic():
        _cerrar_partidos(usuario, ahora)
        _borrar_vinculos(usuario)
        _cerrar_suscripcion(suscripcion, ahora)
        _quitar_datos_de_los_logs(usuario, username, email)
        _anonimizar(usuario, ahora)
        registrar_log(
            accion='CUENTA_ELIMINADA',
            descripcion=f'Cuenta #{usuario.id} eliminada: datos personales borrados.',
            modulo='USUARIOS',
            nivel='INFO',
            usuario=usuario,
            request=request,
        )

    # Fuera de la transacción: es una llamada externa. Si falla, la cuenta ya está
    # anonimizada y solo queda un cliente huérfano en Flow.
    if customer_id:
        respuesta = FlowService.eliminar_cliente(customer_id)
        if _flow_fallo(respuesta):
            logger.warning('flow: no se pudo eliminar el cliente de la cuenta %s', usuario.id)
