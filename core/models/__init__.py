"""Modelos de la app, divididos por dominio.

Se reexportan aquí: Django los registra al importar `core.models` y el resto del
proyecto sigue usando `from core.models import X`.

- usuarios.py: Usuarios, recuperación de contraseña y dispositivos push (RF-1, RF-3, RF-5).
- actividades.py: Actividades e inscripciones (RF-8 a RF-15).
- social.py: Amistades, reportes y bloqueos (RF-6, RF-7, RF-20, RF-21).
- chat.py: Chat y mensajería (RF-16).
- calificaciones.py: Reputación y valoraciones (RF-18, RF-19, RF-27).
- suscripciones.py: Suscripciones premium (RF-22 a RF-24).
- auditoria.py: Auditoría del sistema (RF-25).
"""
from .actividades import (  # noqa: F401
    CUPOS_DEL_ORGANIZADOR,
    DURACION_MAXIMA_HORAS,
    DURACION_PREDETERMINADA_HORAS,
    DURACION_SUGERIDA_MINUTOS,
    Actividad,
    Inscripcion,
)
from .auditoria import (  # noqa: F401
    RegistroActividad,
)
from .calificaciones import (  # noqa: F401
    Calificacion,
    ResenaActividad,
    ValoracionJugador,
)
from .chat import (  # noqa: F401
    LecturaChatActividad,
    Mensaje,
)
from .social import (  # noqa: F401
    Amistad,
    Bloqueo,
    Reporte,
)
from .suscripciones import (  # noqa: F401
    Suscripcion,
)
from .usuarios import (  # noqa: F401
    CodigoRecuperacion,
    DispositivoFCM,
    Usuario,
)
