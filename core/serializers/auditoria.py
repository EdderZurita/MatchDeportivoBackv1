"""Auditoría del sistema (RF-25)."""
from rest_framework import serializers

from ..models import (
    RegistroActividad,
)


class RegistroActividadSerializer(serializers.ModelSerializer):
    usuario_username = serializers.ReadOnlyField(source='usuario.username')
    modulo_display = serializers.CharField(source='get_modulo_display', read_only=True)
    nivel_display = serializers.CharField(source='get_nivel_display', read_only=True)

    class Meta:
        model = RegistroActividad
        fields = [
            'id',
            'usuario',
            'usuario_username',
            'modulo',
            'modulo_display',
            'nivel',
            'nivel_display',
            'accion',
            'descripcion',
            'ip_origen',
            'fecha_hora',
        ]
        read_only_fields = [
            'id',
            'usuario',
            'modulo',
            'nivel',
            'accion',
            'descripcion',
            'ip_origen',
            'fecha_hora',
        ]
