"""Actividades e inscripciones (RF-8 a RF-15)."""
from datetime import timedelta

from django.db.models import Avg
from django.utils import timezone
from rest_framework import serializers

from ..models import (
    CUPOS_DEL_ORGANIZADOR,
    DURACION_MAXIMA_HORAS,
    DURACION_SUGERIDA_MINUTOS,
    Actividad,
    Inscripcion,
)


class ActividadSerializer(serializers.ModelSerializer):
    organizador_nombre = serializers.ReadOnlyField(source='organizador.username')
    organizador_es_premium = serializers.BooleanField(source='organizador.es_premium', read_only=True)
    deporte_display = serializers.ReadOnlyField(source='get_deporte_display')
    cupos_disponibles = serializers.ReadOnlyField()
    chat_abierto = serializers.ReadOnlyField()
    chat_cierra_en = serializers.ReadOnlyField()
    fecha_fin_efectiva = serializers.DateTimeField(source='fin_efectivo', read_only=True)
    resenas_total = serializers.SerializerMethodField()
    resenas_promedio = serializers.SerializerMethodField()

    class Meta:
        model = Actividad
        fields = '__all__'
        # El estado lo cambia solo el servidor (cancelar, llenarse, finalizar):
        # si el cliente pudiera enviarlo, reabriría actividades canceladas o finalizadas.
        read_only_fields = ('organizador', 'estado', 'creado_en', 'actualizado_en')

    def get_resenas_total(self, obj):
        total = getattr(obj, 'resenas_total_anotado', None)
        return obj.resenas.count() if total is None else total

    def get_resenas_promedio(self, obj):
        """Promedio de las opiniones del partido con un decimal, o None si aún no hay."""
        if hasattr(obj, 'resenas_promedio_anotado'):
            promedio = obj.resenas_promedio_anotado
        else:
            promedio = obj.resenas.aggregate(promedio=Avg('puntuacion'))['promedio']
        return None if promedio is None else round(float(promedio), 1)

    def validate_latitud(self, value):
        if not -90 <= value <= 90:
            raise serializers.ValidationError('La latitud debe estar entre -90 y 90.')
        return value

    def validate_longitud(self, value):
        if not -180 <= value <= 180:
            raise serializers.ValidationError('La longitud debe estar entre -180 y 180.')
        return value

    def validate_fecha_hora(self, value):
        if value < timezone.now():
            raise serializers.ValidationError("La fecha y hora del partido no puede ser en el pasado.")
        return value

    def validate(self, datos):
        """Hora de término: posterior al inicio y de hasta 12 horas de duración.

        Si el cliente no la manda (la app anterior), al crear se propone inicio + 1 h 30 min, y al
        cambiar el inicio de un partido se corre el término manteniendo la duración.
        """
        datos = super().validate(datos)
        previa = self.instance
        inicio = datos.get('fecha_hora', getattr(previa, 'fecha_hora', None))
        if 'fecha_fin' in datos:
            fin = datos['fecha_fin']
        elif previa is None:
            fin = None
        elif previa.fecha_fin and 'fecha_hora' in datos:
            fin = datos['fecha_hora'] + (previa.fecha_fin - previa.fecha_hora)
        else:
            return datos
        if inicio is None:
            return datos
        if fin is None:
            fin = inicio + timedelta(minutes=DURACION_SUGERIDA_MINUTOS)
        if fin <= inicio:
            raise serializers.ValidationError({'fecha_fin': 'La hora de término debe ser posterior al inicio.'})
        if fin - inicio > timedelta(hours=DURACION_MAXIMA_HORAS):
            raise serializers.ValidationError(
                {'fecha_fin': f'El partido no puede durar más de {DURACION_MAXIMA_HORAS} horas.'})
        datos['fecha_fin'] = fin
        return datos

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
