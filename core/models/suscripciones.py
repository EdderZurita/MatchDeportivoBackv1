"""Suscripciones premium (RF-22 a RF-24)."""
from django.conf import settings
from django.db import models


# ==========================================
# 9. ENTIDAD SUSCRIPCIÓN PREMIUM (RF-22, RF-23, RF-24, RNF-6)
# ==========================================
class Suscripcion(models.Model):
    ESTADO_SUSCRIPCION = [
        ('PENDIENTE', 'Pendiente de activación'),
        ('ACTIVA', 'Activa'),
        ('CANCELADA', 'Cancelada por el usuario'),
        ('VENCIDA', 'Vencida / Impaga / Morosa'),
    ]

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='suscripcion'
    )
    # Identificadores de Flow PSP (Cumple estándar PCI-DSS al almacenar únicamente tokens y referencias)
    flow_customer_id = models.CharField(max_length=100, blank=True, null=True, unique=True)
    flow_subscription_id = models.CharField(max_length=100, blank=True, null=True, unique=True)

    # Token temporal de registro o transacción emitido por Flow para trazabilidad y conciliación
    flow_token = models.CharField(max_length=255, blank=True, null=True, db_index=True)

    estado = models.CharField(max_length=20, choices=ESTADO_SUSCRIPCION, default='PENDIENTE')
    fecha_inicio = models.DateTimeField(null=True, blank=True)
    fecha_vencimiento = models.DateTimeField(null=True, blank=True)
    
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Suscripción Premium"
        verbose_name_plural = "Suscripciones Premium"
        ordering = ['-creado_en']

    def __str__(self):
        return f"Suscripción de {self.usuario.username} [{self.estado}]"
