"""Chat y mensajería (RF-16)."""
from rest_framework import serializers

from ..models import (
    Mensaje,
)


class MensajeSerializer(serializers.ModelSerializer):
    emisor_username = serializers.CharField(source='usuario.username', read_only=True)
    receptor_username = serializers.CharField(source='receptor.username', read_only=True)

    class Meta:
        model = Mensaje
        fields = [
            'id',
            'actividad',
            'usuario',
            'emisor_username',
            'receptor',
            'receptor_username',
            'contenido',
            'fecha_envio',
            'sospechoso',
            'leido',
        ]
        read_only_fields = ['id', 'usuario', 'fecha_envio', 'sospechoso', 'leido']
