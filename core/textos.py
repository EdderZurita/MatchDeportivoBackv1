"""Cómo llamar a una actividad en los avisos según su deporte (igual que en la app).

Fútbol, básquetbol, pádel, tenis y vóleibol son partidos; el running es una carrera;
cualquier otro deporte (u "Otro") se llama simplemente actividad.
"""
from collections import namedtuple

TextoActividad = namedtuple('TextoActividad', 'nombre el del_ cancelado actualizado')

_PARTIDO = TextoActividad('partido', 'el', 'del', 'cancelado', 'actualizado')
_CARRERA = TextoActividad('carrera', 'la', 'de la', 'cancelada', 'actualizada')
_ACTIVIDAD = TextoActividad('actividad', 'la', 'de la', 'cancelada', 'actualizada')

_DE_PARTIDO = {'FUTBOL', 'BASKETBOL', 'PADEL', 'TENIS', 'VOLEIBOL'}


def texto_de_actividad(actividad):
    deporte = (getattr(actividad, 'deporte', '') or '').upper()
    if deporte == 'RUNNING':
        return _CARRERA
    if deporte in _DE_PARTIDO:
        return _PARTIDO
    return _ACTIVIDAD
