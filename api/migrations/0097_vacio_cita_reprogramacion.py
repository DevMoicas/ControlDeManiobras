"""Vacíos: la cita de la reprogramación (usuario, 2026-12-09).

Solo esquema: columna nueva `vacios.cita_reprogramacion` (timestamptz, NULL),
vacía en todas las filas. No toca ningún dato.

'vacios' es managed=False: el AddField solo mantiene el estado y la columna
real va en RunSQL (mismo patrón que la 0043 con fecha_reprogramacion). Los
GRANT del rol estándar sobre `vacios` son a nivel de tabla (0005): la columna
nueva queda cubierta. Nullable y sin DEFAULT: el backend viejo, que sigue
corriendo hasta el push, inserta vacíos sin ella y no falla.
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0096_notas_credito'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name='vacio',
                    name='cita_reprogramacion',
                    field=models.DateTimeField(blank=True, null=True),
                ),
            ],
            database_operations=[
                migrations.RunSQL(
                    sql="ALTER TABLE vacios ADD COLUMN IF NOT EXISTS cita_reprogramacion timestamptz;",
                    reverse_sql="ALTER TABLE vacios DROP COLUMN IF EXISTS cita_reprogramacion;",
                ),
            ],
        ),
    ]
