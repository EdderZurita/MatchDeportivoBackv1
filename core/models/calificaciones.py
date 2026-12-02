"""Reputación y valoraciones (RF-18, RF-19, RF-27)."""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .actividades import Actividad


# ==========================================
# 6. ENTIDAD VALORACIÓN DE JUGADOR (RF-18, RF-19)
# ==========================================
class ValoracionJugador(models.Model):
    evaluador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='evaluaciones_realizadas'
    )
    evaluado = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='evaluaciones_recibidas'
    )
    actividad = models.ForeignKey(
        Actividad,
        on_delete=models.CASCADE,
        related_name='valoraciones_jugadores'
    )
    puntuacion = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="Puntaje de 1 a 5"
    )
    comentario = models.TextField(max_length=300, blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Valoración de Jugador"
        verbose_name_plural = "Valoraciones de Jugadores"
        unique_together = ('evaluador', 'evaluado', 'actividad')

    def __str__(self):
        return f"{self.evaluador.username} valoró a {self.evaluado.username} con {self.puntuacion}★"


# ==========================================
# 7. ENTIDAD RESEÑA DE ACTIVIDAD (RF-27)
# ==========================================
class ResenaActividad(models.Model):
    actividad = models.ForeignKey(
        Actividad,
        on_delete=models.CASCADE,
        related_name='resenas'
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='resenas_actividades'
    )
    puntuacion = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="Calificación de la actividad (1 a 5)"
    )
    comentario = models.TextField(max_length=500, blank=True, default='')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Reseña de Actividad"
        verbose_name_plural = "Reseñas de Actividades"
        unique_together = ('actividad', 'usuario')

    def __str__(self):
        return f"Reseña de {self.usuario.username} en {self.actividad.titulo}: {self.puntuacion}★"


# ----------------------------------------------------
# RF-18 y RF-19: CALIFICACIONES Y REPUTACIÓN DINÁMICA
# ----------------------------------------------------
class Calificacion(models.Model):
    evaluador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='calificaciones_emitidas'
    )
    evaluado = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='calificaciones_recibidas'
    )
    actividad = models.ForeignKey(
        'Actividad',
        on_delete=models.CASCADE,
        related_name='calificaciones'
    )
    puntuacion = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comentario = models.TextField(blank=True, null=True, max_length=300)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Un usuario solo puede calificar una vez al mismo compañero por partido
        unique_together = ('evaluador', 'evaluado', 'actividad')
        ordering = ['-creado_en']

    def __str__(self):
        return f"{self.evaluador.username} -> {self.evaluado.username} ({self.puntuacion}★)"
