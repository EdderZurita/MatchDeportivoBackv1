"""Serializers de la API, divididos por dominio.

Se reexportan aquí para que `from core.serializers import X` siga funcionando.

- usuarios.py: Usuarios y autenticación (RF-1, RF-3, RF-5).
- actividades.py: Actividades e inscripciones (RF-8 a RF-15).
- social.py: Amistades, reportes y bloqueos (RF-6, RF-7, RF-20, RF-21).
- chat.py: Chat y mensajería (RF-16).
- calificaciones.py: Reputación y valoraciones (RF-18, RF-19, RF-27).
- suscripciones.py: Suscripciones premium (RF-22 a RF-24).
- auditoria.py: Auditoría del sistema (RF-25).
"""
from .actividades import (  # noqa: F401
    ActividadSerializer,
    InscripcionSerializer,
)
from .auditoria import (  # noqa: F401
    RegistroActividadSerializer,
)
from .calificaciones import (  # noqa: F401
    CalificacionSerializer,
    ResenaActividadSerializer,
    ValoracionJugadorSerializer,
)
from .chat import (  # noqa: F401
    MensajeSerializer,
)
from .social import (  # noqa: F401
    AmistadSerializer,
    BloqueoSerializer,
    ReporteSerializer,
)
from .suscripciones import (  # noqa: F401
    SuscripcionSerializer,
)
from .usuarios import (  # noqa: F401
    EDAD_MINIMA,
    RegistroUsuarioSerializer,
    UsuarioSerializer,
    validar_fecha_nacimiento,
)
