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
