from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0016_lecturachatactividad'),
    ]

    operations = [
        migrations.AddField(
            model_name='actividad',
            name='fecha_fin',
            field=models.DateTimeField(blank=True, help_text='Hora de término del partido', null=True),
        ),
        migrations.AlterField(
            model_name='actividad',
            name='fecha_hora',
            field=models.DateTimeField(help_text='Hora de inicio del partido'),
        ),
    ]
