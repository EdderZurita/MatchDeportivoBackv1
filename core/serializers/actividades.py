"""Actividades e inscripciones (RF-8 a RF-15)."""
from django.utils import timezone
from rest_framework import serializers

from ..models import (
    CUPOS_DEL_ORGANIZADOR,
    Actividad,
    Inscripcion,
)


class ActividadSerializer(serializers.ModelSerializer):
    organizador_nombre = serializers.ReadOnlyField(source='organizador.username')
    organizador_es_premium = serializers.BooleanField(source='organizador.es_premium', read_only=True)
    deporte_display = serializers.ReadOnlyField(source='get_deporte_display')
    cupos_disponibles = serializers.ReadOnlyField()

    class Meta:
        model = Actividad
        fields = '__all__'
        read_only_fields = ('organizador', 'creado_en', 'actualizado_en')

    def validate_fecha_hora(self, value):
        if value < timezone.now():
            raise serializers.ValidationError("La fecha y hora del partido no puede ser en el pasado.")
        return value

    def validate_cupos_totales(self, value):
        # El organizador ocupa uno de los cupos: hace falta al menos un lugar más.
        minimo = CUPOS_DEL_ORGANIZADOR + 1
        if value < minimo:
            raise serializers.ValidationError(
                f"El partido necesita al menos {minimo} cupos en total (contándote a ti como organizador)."
            )
        if self.instance is not None:
            confirmados = self.instance.inscripciones.filter(estado='CONFIRMADA').count()
            if value < confirmados + CUPOS_DEL_ORGANIZADOR:
                raise serializers.ValidationError(
                    "No puedes dejar menos cupos que los jugadores ya confirmados más tú como organizador "
                    f"({confirmados + CUPOS_DEL_ORGANIZADOR})."
                )
        return value


class InscripcionSerializer(serializers.ModelSerializer):
    usuario_nombre = serializers.ReadOnlyField(source='usuario.username')
    actividad_titulo = serializers.ReadOnlyField(source='actividad.titulo')

    class Meta:
        model = Inscripcion
        fields = '__all__'
        read_only_fields = ('usuario', 'fecha_inscripcion')
