"""Chat y mensajería (RF-16)."""
from django.conf import settings
from django.db import models

from .actividades import Actividad


# ==========================================
# 5. ENTIDAD MENSAJE / CHAT UNIFICADO (RF-16)
# ==========================================
class Mensaje(models.Model):
    # Chat Grupal por Actividad (opcional)
    actividad = models.ForeignKey(
        Actividad,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='mensajes'
    )
    # Emisor del mensaje
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='mensajes_enviados'
    )
    # Receptor en chat 1 a 1 (opcional)
    receptor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='mensajes_recibidos'
    )

    contenido = models.TextField(max_length=500)
    fecha_envio = models.DateTimeField(auto_now_add=True)

    # Marca de auditoría de seguridad
    sospechoso = models.BooleanField(default=False)

    # Solo tiene sentido en chats 1 a 1: False hasta que el receptor abre la conversación
    leido = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Mensaje"
        verbose_name_plural = "Mensajes"
        ordering = ['fecha_envio']
        indexes = [models.Index(fields=['receptor', 'leido'], name='mensaje_receptor_leido_idx')]

    def __str__(self):
        if self.actividad:
            return f"[{self.actividad.titulo}] {self.usuario.username}: {self.contenido[:25]}"
        destino = self.receptor.username if self.receptor else 'Privado'
        return f"[1 a 1 -> {destino}] {self.usuario.username}: {self.contenido[:25]}"


class LecturaChatActividad(models.Model):
    """Hasta cuándo leyó cada participante el chat de un partido.

    Los mensajes de otras personas posteriores a `visto_hasta` son los "sin leer". Se crea
    al confirmarse la inscripción (o al crear el partido, para el organizador), se avanza al
    abrir el chat y se borra si la persona deja de participar.
    """
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='lecturas_chat'
    )
    actividad = models.ForeignKey(Actividad, on_delete=models.CASCADE, related_name='lecturas_chat')
    visto_hasta = models.DateTimeField()

    class Meta:
        verbose_name = "Lectura del chat de un partido"
        verbose_name_plural = "Lecturas de chats de partidos"
        unique_together = ('usuario', 'actividad')

    def __str__(self):
        return f"{self.usuario_id} leyó {self.actividad_id} hasta {self.visto_hasta:%d/%m %H:%M}"
