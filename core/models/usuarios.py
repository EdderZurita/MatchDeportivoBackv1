"""Usuarios, recuperación de contraseña y dispositivos push (RF-1, RF-3, RF-5)."""
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone

# Prefijo del username de las cuentas eliminadas (anonimizadas). Ver core/cuenta.py.
PREFIJO_ELIMINADO = 'eliminado_'


# ==========================================
# 1. ENTIDAD USUARIO (RF-1, RF-3, RF-19, RF-26)
# ==========================================
class Usuario(AbstractUser):
    NIVEL_CHOICES = [
        ('PRINCIPIANTE', 'Principiante'),
        ('INTERMEDIO', 'Intermedio'),
        ('AVANZADO', 'Avanzado'),
    ]

    email = models.EmailField(unique=True)
    telefono = models.CharField(max_length=20, blank=True, null=True)
    comuna = models.CharField(max_length=100, blank=True, null=True)
    deporte_favorito = models.CharField(max_length=50, blank=True, null=True)
    nivel_habilidad = models.CharField(max_length=20, choices=NIVEL_CHOICES, default='PRINCIPIANTE')
    biografia = models.TextField(max_length=400, blank=True, null=True)
    foto_perfil = models.URLField(blank=True, null=True)

    # Datos demográficos. Todos opcionales para no afectar a cuentas existentes.
    GENERO_CHOICES = [
        ('HOMBRE', 'Hombre'),
        ('MUJER', 'Mujer'),
        ('OTRO', 'Otro'),
        ('NO_DECIR', 'Prefiero no decir'),
    ]
    # Dato sensible: opcional, privado por defecto y nunca se usa para filtrar.
    ORIENTACION_CHOICES = [
        ('HETERO', 'Heterosexual'),
        ('GAY', 'Gay'),
        ('LESBIANA', 'Lesbiana'),
        ('BI', 'Bisexual'),
        ('OTRA', 'Otra'),
        ('NO_DECIR', 'Prefiero no decir'),
    ]
    fecha_nacimiento = models.DateField(blank=True, null=True)
    genero = models.CharField(max_length=10, choices=GENERO_CHOICES, blank=True, null=True)
    orientacion = models.CharField(max_length=10, choices=ORIENTACION_CHOICES, blank=True, null=True)
    orientacion_visible = models.BooleanField(default=False)

    @property
    def edad(self):
        if not self.fecha_nacimiento:
            return None
        hoy = timezone.localdate()
        f = self.fecha_nacimiento
        return hoy.year - f.year - ((hoy.month, hoy.day) < (f.month, f.day))

    # Estados de negocio y reputación
    es_premium = models.BooleanField(default=False)

    # Se completa cuando la persona elimina su cuenta: los datos personales se borran y la
    # fila queda anonimizada para conservar el historial de partidos de los demás.
    eliminada_en = models.DateTimeField(blank=True, null=True)
    @property
    def reputacion_promedio(self):
        promedio = self.calificaciones_recibidas.aggregate(models.Avg('puntuacion'))['puntuacion__avg']
        return round(promedio, 2) if promedio is not None else 5.00 

    def __str__(self):
        return f"{self.username} ({self.get_full_name() or self.email})"


# 10. RECUPERACIÓN DE CONTRASEÑA (CÓDIGO OTP)
# ==========================================
class CodigoRecuperacion(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='codigos_recuperacion'
    )
    codigo = models.CharField(max_length=6)
    creado_en = models.DateTimeField(auto_now_add=True)
    usado = models.BooleanField(default=False)

    class Meta:
        verbose_name = 'Código de Recuperación'
        verbose_name_plural = 'Códigos de Recuperación'
        ordering = ['-creado_en']

    @classmethod
    def generar_codigo(cls, usuario):
        """Invalida códigos anteriores no usados y genera uno nuevo de 6 dígitos."""
        cls.objects.filter(usuario=usuario, usado=False).update(usado=True)
        nuevo_codigo = f'{secrets.randbelow(900000) + 100000}'
        return cls.objects.create(usuario=usuario, codigo=nuevo_codigo)

    def es_valido(self):
        """El código tiene 15 minutos de validez y solo puede ser usado una vez."""
        expira = self.creado_en + timedelta(minutes=15)
        return not self.usado and timezone.now() <= expira

    def __str__(self):
        return f"{self.usuario.username} - {self.codigo} (Usado: {self.usado})"


class DispositivoFCM(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='dispositivos_fcm'
    )
    token = models.CharField(max_length=255, unique=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.usuario.username} - {self.token[:15]}..."
