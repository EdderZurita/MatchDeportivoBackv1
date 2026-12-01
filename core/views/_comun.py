"""Utilidades compartidas por las vistas de varios módulos."""
from django.db import transaction

from ..firebase_service import enviar_notificacion_push


def push_al_confirmar(**kwargs):
    """Envía el push recién cuando la transacción se confirma, sin retener los
    bloqueos de la base mientras se espera a Firebase (y sin avisar de lo que se revierta)."""
    transaction.on_commit(lambda: enviar_notificacion_push(**kwargs))
