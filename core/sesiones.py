"""Cierre de sesiones: invalida los tokens de renovación de una persona."""
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken


def cerrar_todas_las_sesiones(usuario):
    """Pone en la lista negra todos los tokens de renovación vigentes de `usuario`.

    Quien tenga la app abierta con uno de ellos no podrá renovar su acceso: cuando venza el
    token de acceso (15 minutos) se le pedirá volver a ingresar. Solo alcanza a los tokens
    emitidos con la lista negra ya activa.
    """
    pendientes = OutstandingToken.objects.filter(user=usuario, blacklistedtoken__isnull=True)
    BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token=token) for token in pendientes], ignore_conflicts=True
    )
