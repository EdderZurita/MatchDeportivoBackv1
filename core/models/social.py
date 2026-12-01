"""Amistades, reportes y bloqueos (RF-6, RF-7, RF-20, RF-21)."""
from django.conf import settings
from django.db import models


# ==========================================
# 4. ENTIDAD AMISTAD Y RED SOCIAL (RF-5, RF-6, RF-7)
# ==========================================
class Amistad(models.Model):
    ESTADO_AMISTAD = [
        ('PENDIENTE', 'Pendiente'),
        ('ACEPTADA', 'Aceptada'),
        ('RECHAZADA', 'Rechazada'),
    ]

    solicitante = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='amistades_solicitadas'
    )
    receptor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='amistades_recibidas'
    )
    estado = models.CharField(max_length=20, choices=ESTADO_AMISTAD, default='PENDIENTE')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Amistad"
        verbose_name_plural = "Amistades"
        unique_together = ('solicitante', 'receptor')

    def __str__(self):
        return f"{self.solicitante.username} -> {self.receptor.username} ({self.estado})"


# ----------------------------------------------------
# RF-20: REPORTE DE CONDUCTA O CONTENIDO INAPROPIADO
# ----------------------------------------------------
class Reporte(models.Model):
    MOTIVOS = [
        ('CONDUCTA_ANTIDEPORTIVA', 'Conducta antideportiva o agresiva'),
        ('INASISTENCIA', 'No asistió al partido sin avisar'),
        ('LENGUAJE_INAPROPIADO', 'Acoso o insultos en el chat'),
        ('SPAM_FRAUDE', 'Spam o intento de estafa'),
        ('OTRO', 'Otro motivo'),
    ]

    ESTADOS = [
        ('PENDIENTE', 'Pendiente de revisión'),
        ('REVISADO', 'Revisado por moderación'),
        ('DESESTIMADO', 'Desestimado'),
    ]

    reportante = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='reportes_enviados'
    )
    reportado = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='reportes_recibidos'
    )
    actividad = models.ForeignKey(
        'Actividad',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reportes'
    )
    motivo = models.CharField(max_length=30, choices=MOTIVOS)
    descripcion = models.TextField(max_length=500)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='PENDIENTE')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado_en']

    def __str__(self):
        return f"Reporte: {self.reportante.username} contra {self.reportado.username} [{self.motivo}]"


# ----------------------------------------------------
# RF-21: BLOQUEO ENTRE USUARIOS
# ----------------------------------------------------
class Bloqueo(models.Model):
    bloqueador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='bloqueos_realizados'
    )
    bloqueado = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='bloqueos_sufridos'
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('bloqueador', 'bloqueado')
        ordering = ['-creado_en']

    def __str__(self):
        return f"{self.bloqueador.username} bloqueó a {self.bloqueado.username}"
