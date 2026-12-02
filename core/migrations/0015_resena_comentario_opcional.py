from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0014_mensaje_leido'),
    ]

    operations = [
        migrations.AlterField(
            model_name='resenaactividad',
            name='comentario',
            field=models.TextField(blank=True, default='', max_length=500),
        ),
    ]
