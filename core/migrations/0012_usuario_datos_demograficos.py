from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0011_suscripcion_flow_token'),
    ]

    operations = [
        migrations.AddField(
            model_name='usuario',
            name='fecha_nacimiento',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='usuario',
            name='genero',
            field=models.CharField(blank=True, choices=[('HOMBRE', 'Hombre'), ('MUJER', 'Mujer'), ('OTRO', 'Otro'), ('NO_DECIR', 'Prefiero no decir')], max_length=10, null=True),
        ),
        migrations.AddField(
            model_name='usuario',
            name='orientacion',
            field=models.CharField(blank=True, choices=[('HETERO', 'Heterosexual'), ('GAY', 'Gay'), ('LESBIANA', 'Lesbiana'), ('BI', 'Bisexual'), ('OTRA', 'Otra'), ('NO_DECIR', 'Prefiero no decir')], max_length=10, null=True),
        ),
        migrations.AddField(
            model_name='usuario',
            name='orientacion_visible',
            field=models.BooleanField(default=False),
        ),
    ]
