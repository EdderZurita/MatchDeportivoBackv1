from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.utils import timezone
from .models import Inscripcion, Actividad, LecturaChatActividad


# ==========================================
# 1. CONTROL AUTOMÁTICO DE ESTADO Y CUPOS (RF-11, RF-12)
# ==========================================
@receiver([post_save, post_delete], sender=Inscripcion)
def actualizar_estado_cupos_actividad(sender, instance, **kwargs):
    """
    Recalcula el estado de la actividad ('ABIERTA' o 'LLENA')
    cada vez que una inscripción se crea, confirma, cancela o elimina.
    """
    actividad = instance.actividad

    # Si la actividad ya fue cancelada o finalizada por el creador, no se altera su estado
    if actividad.estado in ['CANCELADA', 'FINALIZADA']:
        return

    # Si se llenaron los cupos, se cierra automáticamente la convocatoria (RF-12)
    if actividad.cupos_disponibles <= 0:
        if actividad.estado != 'LLENA':
            actividad.estado = 'LLENA'
            actividad.save(update_fields=['estado'])
    else:
        # Si se liberó un cupo por abandono o expulsión, vuelve a abrirse (RF-11)
        if actividad.estado == 'LLENA':
            actividad.estado = 'ABIERTA'
            actividad.save(update_fields=['estado'])


# ==========================================
# 2. REPUTACIÓN (RF-18, RF-19)
# ==========================================
# La reputación ya no se guarda: Usuario.reputacion_promedio es una propiedad que
# calcula el promedio de las calificaciones recibidas al consultarla. Por eso se
# eliminó la señal que intentaba asignarla (provocaba AttributeError / error 500).


# ==========================================
# 3. LECTURA DEL CHAT DE CADA PARTIDO
# ==========================================
@receiver(post_save, sender=Inscripcion)
def marcar_chat_al_cambiar_inscripcion(sender, instance, **kwargs):
    """Al confirmarse, el chat empieza "al día" (lo anterior no cuenta); si deja de participar, se borra."""
    if instance.usuario_id == instance.actividad.organizador_id:
        return
    if instance.estado == 'CONFIRMADA':
        LecturaChatActividad.objects.get_or_create(
            usuario_id=instance.usuario_id, actividad_id=instance.actividad_id,
            defaults={'visto_hasta': timezone.now()},
        )
    else:
        LecturaChatActividad.objects.filter(
            usuario_id=instance.usuario_id, actividad_id=instance.actividad_id
        ).delete()


@receiver(post_delete, sender=Inscripcion)
def borrar_lectura_al_borrar_inscripcion(sender, instance, **kwargs):
    if instance.usuario_id == instance.actividad.organizador_id:
        return
    LecturaChatActividad.objects.filter(
        usuario_id=instance.usuario_id, actividad_id=instance.actividad_id
    ).delete()


@receiver(post_save, sender=Actividad)
def marcar_chat_del_organizador(sender, instance, created, **kwargs):
    if created:
        LecturaChatActividad.objects.get_or_create(
            usuario_id=instance.organizador_id, actividad_id=instance.id,
            defaults={'visto_hasta': timezone.now()},
        )
