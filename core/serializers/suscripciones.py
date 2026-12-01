"""Suscripciones premium (RF-22 a RF-24)."""
from rest_framework import serializers

from ..models import (
    Suscripcion,
)


class SuscripcionSerializer(serializers.ModelSerializer):
    usuario_nombre = serializers.ReadOnlyField(source='usuario.username')
    estado_display = serializers.ReadOnlyField(source='get_estado_display')

    class Meta:
        model = Suscripcion
        fields = [
            'id',
            'usuario',
            'usuario_nombre',
            'flow_token',
            'flow_customer_id',
            'flow_subscription_id',
            'estado',
            'estado_display',
            'fecha_inicio',
            'fecha_vencimiento',
            'creado_en',
            'actualizado_en',
        ]
        read_only_fields = (
            'id',
            'usuario',
            'flow_token',
            'flow_customer_id',
            'flow_subscription_id',
            'creado_en',
            'actualizado_en',
        )
