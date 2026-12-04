"""Fecha de asignación de cada folio de la maniobra: el selector de folios
ordena por ella (el último asignado, arriba) en vez de por el id de la maniobra,
que es cuándo se CREÓ y no cuándo recibió el folio.

`maniobras` es managed=False: la columna real va en RunSQL y el AddField solo
mantiene el estado. Los GRANT del rol estándar son de tabla: cubren las columnas.

Respaldo de los folios ya asignados (decisión del usuario, 2026-12-03): la fecha
aproximada sale de lo que nace AL asignar el folio. Folio 1: su gasto
(gastos.created_at) o su reporte de viaje (reportes_viaje.creado_en), el más
antiguo. Folio 2: su reporte de viaje (el gasto es de la maniobra, no del folio).
Sin ninguno de los dos queda NULL y va al final del selector.
"""
from django.db import migrations, models


SQL = """
ALTER TABLE maniobras ADD COLUMN IF NOT EXISTS folio_asignado_en timestamptz NULL;
ALTER TABLE maniobras ADD COLUMN IF NOT EXISTS folio_2_asignado_en timestamptz NULL;

UPDATE maniobras m SET folio_asignado_en = LEAST(
    (SELECT g.created_at FROM gastos g WHERE g.maniobra_id = m.id),
    (SELECT r.creado_en FROM {reportes} r WHERE r.folio = TRIM(m.folio)))
WHERE m.folio_asignado_en IS NULL AND COALESCE(TRIM(m.folio), '') <> '';

UPDATE maniobras m SET folio_2_asignado_en =
    (SELECT r.creado_en FROM {reportes} r WHERE r.folio = TRIM(m.folio_2))
WHERE m.folio_2_asignado_en IS NULL AND COALESCE(TRIM(m.folio_2), '') <> '';
"""

REVERSE = """
ALTER TABLE maniobras DROP COLUMN IF EXISTS folio_2_asignado_en;
ALTER TABLE maniobras DROP COLUMN IF EXISTS folio_asignado_en;
"""


def aplicar(apps, schema_editor):
    reportes = apps.get_model('api', 'ReporteViaje')._meta.db_table
    schema_editor.execute(SQL.format(reportes=schema_editor.quote_name(reportes)))


def revertir(apps, schema_editor):
    schema_editor.execute(REVERSE)


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0092_caseta_tag_cobro_unico'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name='maniobra',
                    name=campo,
                    field=models.DateTimeField(blank=True, editable=False, null=True),
                )
                for campo in ('folio_asignado_en', 'folio_2_asignado_en')
            ],
            database_operations=[migrations.RunPython(aplicar, revertir)],
        ),
    ]
