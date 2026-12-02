"""Usuarios y autenticación (RF-1, RF-3, RF-5)."""
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as ErrorDeValidacion
from django.utils import timezone
from rest_framework import serializers

from ..models import (
    Usuario,
)
from ..models.usuarios import PREFIJO_ELIMINADO

EDAD_MINIMA = 18


def validar_fecha_nacimiento(valor):
    if valor is None:
        return valor
    hoy = timezone.localdate()
    if valor > hoy:
        raise serializers.ValidationError('La fecha de nacimiento no puede ser futura.')
    edad = hoy.year - valor.year - ((hoy.month, hoy.day) < (valor.month, valor.day))
    if edad < EDAD_MINIMA:
        raise serializers.ValidationError(f'Debes tener al menos {EDAD_MINIMA} años.')
    if edad > 100:
        raise serializers.ValidationError('Revisa la fecha de nacimiento.')
    return valor


class UsuarioSerializer(serializers.ModelSerializer):
    reputacion_promedio = serializers.FloatField(read_only=True)
    edad = serializers.IntegerField(read_only=True)

    class Meta:
        model = Usuario
        fields = (
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'telefono',
            'comuna',
            'deporte_favorito',
            'nivel_habilidad',
            'biografia',
            'foto_perfil',
            'fecha_nacimiento',
            'edad',
            'genero',
            'orientacion',
            'orientacion_visible',
            'es_premium',
            'reputacion_promedio',
            'is_staff',      
            'is_superuser',
        )
        read_only_fields = ('id', 'es_premium', 'reputacion_promedio', 'is_staff', 'is_superuser')

    # Campos privados: solo los ve el propio usuario o un administrador (hotfix C6).
    CAMPOS_PRIVADOS = ('email', 'telefono', 'is_staff', 'is_superuser', 'fecha_nacimiento')

    def validate_fecha_nacimiento(self, valor):
        return validar_fecha_nacimiento(valor)

    def validate(self, attrs):
        # Sin orientación no tiene sentido mostrarla.
        if 'orientacion' in attrs and not attrs['orientacion']:
            attrs['orientacion'] = None
            attrs['orientacion_visible'] = False
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        solicitante = getattr(request, 'user', None)
        es_propio = bool(solicitante and getattr(solicitante, 'pk', None) == instance.pk)
        es_admin = bool(solicitante and getattr(solicitante, 'is_staff', False))
        if not (es_propio or es_admin):
            for campo in self.CAMPOS_PRIVADOS:
                data.pop(campo, None)
        # La orientación es un dato sensible: ni siquiera un administrador la ve.
        # Los demás solo la ven si la persona decidió mostrarla.
        if not es_propio:
            if not instance.orientacion_visible:
                data.pop('orientacion', None)
            data.pop('orientacion_visible', None)
        return data


class RegistroUsuarioSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = Usuario
        fields = (
            'id',
            'username',
            'email',
            'password',
            'first_name',
            'last_name',
            'comuna',
            'deporte_favorito',
            'nivel_habilidad',
            'fecha_nacimiento',
            'genero',
        )

    def validate_username(self, valor):
        if valor.lower().startswith(PREFIJO_ELIMINADO):
            raise serializers.ValidationError('Ese nombre de usuario no está disponible.')
        return valor

    def validate_fecha_nacimiento(self, valor):
        return validar_fecha_nacimiento(valor)

    def validate(self, datos):
        # Revisa la clave con las reglas de Django (comunes, solo números, parecida al usuario).
        usuario_tmp = Usuario(
            username=datos.get('username', ''),
            email=datos.get('email', ''),
            first_name=datos.get('first_name', ''),
            last_name=datos.get('last_name', ''),
        )
        try:
            validate_password(datos.get('password', ''), user=usuario_tmp)
        except ErrorDeValidacion as error:
            raise serializers.ValidationError({'password': list(error.messages)})
        return datos

    def create(self, validated_data):
        return Usuario.objects.create_user(
            username=validated_data['username'],
            email=validated_data['email'],
            password=validated_data['password'],
            first_name=validated_data.get('first_name', ''),
            last_name=validated_data.get('last_name', ''),
            comuna=validated_data.get('comuna', ''),
            deporte_favorito=validated_data.get('deporte_favorito', ''),
            nivel_habilidad=validated_data.get('nivel_habilidad', 'PRINCIPIANTE'),
            fecha_nacimiento=validated_data.get('fecha_nacimiento'),
            genero=validated_data.get('genero'),
        )
