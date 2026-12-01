"""Auditoría del sistema (RF-25)."""
from django.conf import settings
from django.db import models


class RegistroActividad(models.Model):
    NIVELES = [
        ('INFO', 'Información'),
        ('SUCCESS', 'Éxito'),
        ('WARNING', 'Advertencia'),
        ('ERROR', 'Error Crítico'),
    ]

    MODULOS = [
        ('PAGOS', 'Pasarela de Pagos / Flow'),
        ('ACTIVIDADES', 'Partidos y Convocatorias'),
        ('USUARIOS', 'Cuentas y Autenticación'),
        ('AMISTADES', 'Red Social y Contactos'),
        ('SISTEMA', 'Operaciones del Sistema'),
    ]

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='logs_generados'
    )
    modulo = models.CharField(max_length=20, choices=MODULOS, default='SISTEMA')
    nivel = models.CharField(max_length=10, choices=NIVELES, default='INFO')
    accion = models.CharField(max_length=120)  # Ej: 'SUSCRIPCION_ACTIVADA', 'INTENTO_LIMITE_GRATIS'
    descripcion = models.TextField()
    ip_origen = models.GenericIPAddressField(null=True, blank=True)
    fecha_hora = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Registro de Auditoría'
        verbose_name_plural = 'Registros de Auditoría (Logs)'
        ordering = ['-fecha_hora']

    def __str__(self):
        user_str = self.usuario.username if self.usuario else 'Sistema'
        return f"[{self.fecha_hora.strftime('%d/%m/%Y %H:%M')}] [{self.nivel}] {user_str} - {self.accion}"
