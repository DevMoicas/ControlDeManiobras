from django.db import migrations, models


class Migration(migrations.Migration):
    """El coordinador pasa del chofer a la unidad (usuario, 2026-12-03).

    `tractos` y `choferes` son managed=False: el DDL va en RunSQL y los
    Add/RemoveField solo llevan el estado, como la 0066.

    · tractos.coordinador: columna nueva, nullable y sin default (solo
      metadata en Postgres). Las unidades arrancan vacias (decision del
      usuario) y se asignan a mano en Catalogos > Tractos.
    · choferes.coordinador: sale del modelo pero la columna se QUEDA con lo
      que tenia, por si hay que consultarlo. Borrarla seria irreversible.
    """

    dependencies = [
        ('api', '0093_maniobra_folio_asignado_en'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name='tracto',
                    name='coordinador',
                    field=models.CharField(blank=True, max_length=255, null=True),
                ),
                migrations.RemoveField(model_name='chofer', name='coordinador'),
            ],
            database_operations=[
                migrations.RunSQL(
                    sql="ALTER TABLE tractos ADD COLUMN IF NOT EXISTS coordinador varchar(255);",
                    reverse_sql="ALTER TABLE tractos DROP COLUMN IF EXISTS coordinador;",
                ),
            ],
        ),
    ]
