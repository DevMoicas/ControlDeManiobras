"""Compensación: la hora del pago (usuario, 2026-12-09).

Solo esquema: columna nueva `api_pago.hora` (time, NULL), vacía en los pagos
ya guardados. No toca ningún dato. El rol estándar ya tiene INSERT sobre la
tabla (0087), que cubre la columna nueva; nullable: el backend viejo, que
sigue corriendo hasta el push, guarda pagos sin ella y no falla.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0097_vacio_cita_reprogramacion'),
    ]

    operations = [
        migrations.AddField(
            model_name='pago',
            name='hora',
            field=models.TimeField(blank=True, null=True),
        ),
    ]
