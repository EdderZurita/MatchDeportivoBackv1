"""Actividades e inscripciones (RF-8 a RF-15)."""
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from .usuarios import Usuario

# ==========================================
# 2. ENTIDAD ACTIVIDAD / PARTIDO (RF-8, RF-9, RF-12, RF-13, RF-15)
# ==========================================
# El organizador juega su propio partido: ocupa 1 de los `cupos_totales`.
CUPOS_DEL_ORGANIZADOR = 1
# Horas después del partido en que el chat grupal sigue abierto; luego queda solo de lectura.
VENTANA_CHAT_HORAS = 24

# Duración que se asume para los partidos creados antes de existir la hora de término, y
# la que se propone al crear uno nuevo si el cliente no manda `fecha_fin`.
DURACION_PREDETERMINADA_HORAS = 2
DURACION_SUGERIDA_MINUTOS = 90
DURACION_MAXIMA_HORAS = 12


class Actividad(models.Model):
    DEPORTE_CHOICES = [
        ('FUTBOL', 'Fútbol / Pichanga'),
        ('BASKETBOL', 'Básquetbol'),
        ('PADEL', 'Pádel'),
        ('TENIS', 'Tenis'),
        ('VOLEIBOL', 'Voleibol'),
        ('RUNNING', 'Running'),
        ('OTRO', 'Otro'),
    ]

    ESTADO_CHOICES = [
        ('ABIERTA', 'Abierta'),
        ('LLENA', 'Llena'),
        ('FINALIZADA', 'Finalizada'),
        ('CANCELADA', 'Cancelada'),
    ]

    organizador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='actividades_creadas'
    )
    titulo = models.CharField(max_length=150)
    descripcion = models.TextField(blank=True, null=True)
    deporte = models.CharField(max_length=30, choices=DEPORTE_CHOICES, default='FUTBOL')
    nivel_esperado = models.CharField(
        max_length=20,
        choices=Usuario.NIVEL_CHOICES,
        default='INTERMEDIO'
    )
    fecha_hora = models.DateTimeField(help_text="Hora de inicio del partido")
    # Hora de término. Vacía en las actividades creadas antes de este campo: ver `fin_efectivo`.
    fecha_fin = models.DateTimeField(null=True, blank=True, help_text="Hora de término del partido")

    # Ubicación para el mapa interactivo (MapTiler / OpenStreetMap)
    direccion = models.CharField(max_length=255, help_text="Dirección o nombre del recinto deportivo")
    comuna = models.CharField(max_length=100)
    latitud = models.DecimalField(max_digits=9, decimal_places=6)
    longitud = models.DecimalField(max_digits=9, decimal_places=6)

    # Control de aforo y estado
    cupos_totales = models.PositiveIntegerField(default=10)
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='ABIERTA')

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Actividad"
        verbose_name_plural = "Actividades"
        ordering = ['-fecha_hora']

    def __str__(self):
        return f"{self.titulo} - {self.get_deporte_display()} ({self.fecha_hora.strftime('%d/%m %H:%M')})"

    @property
    def fin_efectivo(self):
        """Cuándo termina el partido: `fecha_fin`, o inicio + 2 h si es una actividad anterior a ese campo."""
        return self.fecha_fin or self.fecha_hora + timedelta(hours=DURACION_PREDETERMINADA_HORAS)

    @property
    def chat_cierra_en(self):
        """Hasta cuándo se puede escribir en el chat: VENTANA_CHAT_HORAS después del término."""
        return self.fin_efectivo + timedelta(hours=VENTANA_CHAT_HORAS)

    @property
    def chat_abierto(self):
        """El chat se cierra (solo lectura) al cancelar la actividad o pasada la ventana tras el partido."""
        if self.estado == 'CANCELADA':
            return False
        return timezone.now() <= self.chat_cierra_en

    @property
    def cupos_disponibles(self):
        """Calcula las vacantes libres descontando inscripciones confirmadas.

        Los listados traen el conteo ya calculado (`confirmados_anotados`, ver
        `con_cupos_calculados` en views.py) para no hacer una consulta por partido.
        Si el objeto no lo trae, se cuenta aquí como siempre.
        """
        confirmados = getattr(self, 'confirmados_anotados', None)
        if confirmados is None:
            confirmados = self.inscripciones.filter(estado='CONFIRMADA').count()
        return max(0, self.cupos_totales - CUPOS_DEL_ORGANIZADOR - confirmados)


# ==========================================
# 3. ENTIDAD INSCRIPCIÓN (RF-10, RF-11, RF-12, RF-14)
# ==========================================
class Inscripcion(models.Model):
    ESTADO_INSCRIPCION = [
        ('CONFIRMADA', 'Confirmada'),
        ('PENDIENTE', 'Pendiente de Aprobación'),
        ('RECHAZADA', 'Rechazada'),
        ('EN_ESPERA', 'En Lista de Espera'),
        ('CANCELADA', 'Cancelada / Abandonada'),
        ('EXPULSADA', 'Expulsado por Organizador'),
    ]

    actividad = models.ForeignKey(
        Actividad,
        on_delete=models.CASCADE,
        related_name='inscripciones'
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='mis_inscripciones'
    )
    estado = models.CharField(max_length=20, choices=ESTADO_INSCRIPCION, default='CONFIRMADA')
    fecha_inscripcion = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Inscripción"
        verbose_name_plural = "Inscripciones"
        unique_together = ('actividad', 'usuario')

    def __str__(self):
        return f"{self.usuario.username} -> {self.actividad.titulo} [{self.estado}]"
