"""Notas de crédito (usuario, 2026-12-09): CFDI de egreso en api_factura.

Solo esquema: columnas nuevas con valor por defecto EN LA BASE (db_default),
porque el migrate va antes que el despliegue y el backend viejo sigue
insertando facturas sin ellas. No toca ningún dato.

El rol estándar (los cargos de Finanzas suben el XML con él) ya tiene INSERT
sobre la tabla; recibe UPDATE de `aplica_a_id` (ligar una nota que llegó antes
que su factura) y `notas` (lo que la nota le resta a la factura).
"""

import django.db.models.deletion
from django.db import migrations, models


COLUMNAS = 'aplica_a_id, notas'


def grant(apps, schema_editor):
    schema_editor.execute(f"GRANT UPDATE ({COLUMNAS}) ON TABLE api_factura TO django_standard_role;")


def revoke(apps, schema_editor):
    schema_editor.execute(f"REVOKE UPDATE ({COLUMNAS}) ON TABLE api_factura FROM django_standard_role;")


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0095_bitacora'),
    ]

    operations = [
        migrations.AddField(
            model_name='factura',
            name='aplica_a',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='notas_credito', to='api.factura'),
        ),
        migrations.AddField(
            model_name='factura',
            name='notas',
            field=models.DecimalField(db_default=0, decimal_places=2, default=0, max_digits=14),
        ),
        migrations.AddField(
            model_name='factura',
            name='tipo',
            field=models.CharField(choices=[('I', 'Factura'), ('E', 'Nota de crédito')], db_default='I', default='I', max_length=1),
        ),
        migrations.AddField(
            model_name='factura',
            name='uuid_relacionado',
            field=models.CharField(blank=True, db_default='', default='', max_length=36),
        ),
        migrations.RunPython(grant, revoke),
    ]
