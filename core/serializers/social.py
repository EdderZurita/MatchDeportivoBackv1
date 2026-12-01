"""Amistades, reportes y bloqueos (RF-6, RF-7, RF-20, RF-21)."""
from rest_framework import serializers

from ..models import (
    Amistad,
    Bloqueo,
    Reporte,
)


class AmistadSerializer(serializers.ModelSerializer):
    solicitante_username = serializers.ReadOnlyField(source='solicitante.username')
    receptor_username = serializers.ReadOnlyField(source='receptor.username')

    class Meta:
        model = Amistad
        fields = '__all__'
        read_only_fields = ('solicitante', 'creado_en')


class ReporteSerializer(serializers.ModelSerializer):
    reportante_nombre = serializers.ReadOnlyField(source='reportante.username')
    reportado_nombre = serializers.ReadOnlyField(source='reportado.username')

    class Meta:
        model = Reporte
        fields = [
            'id',
            'reportante',
            'reportante_nombre',
            'reportado',
            'reportado_nombre',
            'actividad',
            'motivo',
            'descripcion',
            'estado',
            'creado_en',
        ]
        read_only_fields = ['reportante', 'estado', 'creado_en']


class BloqueoSerializer(serializers.ModelSerializer):
    bloqueador_nombre = serializers.ReadOnlyField(source='bloqueador.username')
    bloqueado_nombre = serializers.ReadOnlyField(source='bloqueado.username')

    class Meta:
        model = Bloqueo
        fields = ['id', 'bloqueador', 'bloqueador_nombre', 'bloqueado', 'bloqueado_nombre', 'creado_en']
        read_only_fields = ['bloqueador', 'creado_en']
