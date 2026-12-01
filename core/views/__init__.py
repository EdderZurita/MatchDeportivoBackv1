"""Vistas de la API, repartidas por tema.

Cada módulo agrupa un dominio (autenticación, partidos, social, pagos...).
Este archivo solo los reexporta para que `core/urls.py` y los tests sigan
importando desde `core.views` sin cambios.

Mapa:
  _comun.py          utilidades compartidas (push al confirmar la transacción)
  auth.py            registro y recuperación de contraseña (código OTP)
  admin.py           auditoría del sistema (solo staff)
  usuarios.py        búsqueda, perfil propio y suspensión de cuentas
  actividades.py     partidos: creación, listados, matchmaking, organizador
  inscripciones.py   lectura de inscripciones
  social.py          amistades, reportes y bloqueos
  chat.py            mensajería de partidos y privada
  calificaciones.py  valoraciones, reseñas y calificaciones
  suscripciones.py   Premium: alta con Flow, retorno, estado y cancelación
"""

from ._comun import push_al_confirmar  # noqa: F401
from .actividades import (  # noqa: F401
    _normalizar_texto,
    _calcular_afinidad_partido,
    LIMITE_MIS_LISTADOS,
    con_cupos_calculados,
    ActividadViewSet,
)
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
from .inscripciones import (  # noqa: F401
    InscripcionViewSet,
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
from .usuarios import (  # noqa: F401
    UsuarioViewSet,
)
