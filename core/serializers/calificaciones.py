"""Reputación y valoraciones (RF-18, RF-19, RF-27)."""
from rest_framework import serializers

from ..models import (
    Calificacion,
    ResenaActividad,
    ValoracionJugador,
)


class ValoracionJugadorSerializer(serializers.ModelSerializer):
    evaluador_nombre = serializers.ReadOnlyField(source='evaluador.username')
    evaluado_nombre = serializers.ReadOnlyField(source='evaluado.username')

    class Meta:
        model = ValoracionJugador
        fields = '__all__'
        read_only_fields = ('evaluador', 'creado_en')


class ResenaActividadSerializer(serializers.ModelSerializer):
    usuario_nombre = serializers.ReadOnlyField(source='usuario.username')

    class Meta:
        model = ResenaActividad
        fields = '__all__'
        read_only_fields = ('usuario', 'creado_en')


class CalificacionSerializer(serializers.ModelSerializer):
    evaluador_nombre = serializers.ReadOnlyField(source='evaluador.username')
    evaluado_nombre = serializers.ReadOnlyField(source='evaluado.username')

    class Meta:
        model = Calificacion
        fields = [
            'id',
            'evaluador',
            'evaluador_nombre',
            'evaluado',
            'evaluado_nombre',
            'actividad',
            'puntuacion',
            'comentario',
            'creado_en',
        ]
        read_only_fields = ['evaluador', 'creado_en']
