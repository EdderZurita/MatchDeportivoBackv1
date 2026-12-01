from django.db import migrations, models


def marcar_antiguos_como_leidos(apps, schema_editor):
    # Los mensajes que ya existen no deben aparecer como "nuevos" al estrenar el contador.
    apps.get_model('core', 'Mensaje').objects.all().update(leido=True)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0013_usuario_eliminada_en'),
    ]

    operations = [
        migrations.AddField(
            model_name='mensaje',
            name='leido',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(marcar_antiguos_como_leidos, migrations.RunPython.noop),
        migrations.AddIndex(
            model_name='mensaje',
            index=models.Index(fields=['receptor', 'leido'], name='mensaje_receptor_leido_idx'),
        ),
    ]
