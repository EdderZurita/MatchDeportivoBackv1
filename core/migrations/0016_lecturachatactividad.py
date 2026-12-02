import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


def empezar_en_cero(apps, schema_editor):
    """Los mensajes que ya existen quedan como leídos: solo cuentan los que lleguen desde ahora."""
    Actividad = apps.get_model('core', 'Actividad')
    Inscripcion = apps.get_model('core', 'Inscripcion')
    Lectura = apps.get_model('core', 'LecturaChatActividad')
    ahora = timezone.now()
    pares = set(Actividad.objects.values_list('organizador_id', 'id'))
    pares |= set(Inscripcion.objects.filter(estado='CONFIRMADA').values_list('usuario_id', 'actividad_id'))
    Lectura.objects.bulk_create(
        [Lectura(usuario_id=u, actividad_id=a, visto_hasta=ahora) for u, a in pares],
        ignore_conflicts=True,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0015_resena_comentario_opcional'),
    ]

    operations = [
        migrations.CreateModel(
            name='LecturaChatActividad',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('visto_hasta', models.DateTimeField()),
                ('actividad', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lecturas_chat', to='core.actividad')),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lecturas_chat', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Lectura del chat de un partido',
                'verbose_name_plural': 'Lecturas de chats de partidos',
                'unique_together': {('usuario', 'actividad')},
            },
        ),
        migrations.RunPython(empezar_en_cero, migrations.RunPython.noop),
    ]
