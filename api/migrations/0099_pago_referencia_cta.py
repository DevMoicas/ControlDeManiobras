"""Compensación: referencia y cuenta ordenante del pago; Monex → BMONEX
(usuario, 2026-12-10).

Esquema: columnas nuevas `api_pago.referencia` y `api_pago.cta_ordenante`
(varchar, '' por defecto), vacías en los pagos ya guardados. El rol estándar ya
tiene INSERT sobre la tabla (0087). Con default en BD: el backend viejo, que
sigue corriendo hasta el push, guarda pagos sin ellas y no falla.
Datos: renombra el banco 'Monex' a 'BMONEX' (reversible). No toca pagos.
"""

from django.db import migrations, models


def renombrar(apps, schema_editor, de, a):
    apps.get_model('api', 'Banco').objects.using(schema_editor.connection.alias).filter(
        nombre=de).update(nombre=a)


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0098_pago_hora'),
    ]

    operations = [
        migrations.AddField(
            model_name='pago',
            name='referencia',
            field=models.CharField(blank=True, default='', max_length=40, db_default=''),
        ),
        migrations.AddField(
            model_name='pago',
            name='cta_ordenante',
            field=models.CharField(blank=True, default='', max_length=20, db_default=''),
        ),
        migrations.RunPython(lambda a, s: renombrar(a, s, 'Monex', 'BMONEX'),
                             lambda a, s: renombrar(a, s, 'BMONEX', 'Monex')),
    ]
