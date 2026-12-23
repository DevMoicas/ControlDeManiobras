from django.db import migrations, models

TABLA = 'api_ajusteinventario'


# Rol estandar: leer y anadir. Sin UPDATE ni DELETE: un ajuste no se edita ni se
# borra, se corrige con otro. Mismo montaje que la 0090: GRANT + RLS.
def grant(apps, schema_editor):
    ex = schema_editor.execute
    ex(f"GRANT SELECT, INSERT ON TABLE {TABLA} TO django_standard_role;")
    ex(f"GRANT USAGE, SELECT ON SEQUENCE {TABLA}_id_seq TO django_standard_role;")
    ex(f"ALTER TABLE {TABLA} ENABLE ROW LEVEL SECURITY;")
    ex(f"CREATE POLICY std_select_{TABLA} ON {TABLA} FOR SELECT TO django_standard_role USING (true);")
    ex(f"CREATE POLICY std_insert_{TABLA} ON {TABLA} FOR INSERT TO django_standard_role WITH CHECK (true);")


def revoke(apps, schema_editor):
    ex = schema_editor.execute
    for op in ('select', 'insert'):
        ex(f"DROP POLICY IF EXISTS std_{op}_{TABLA} ON {TABLA};")
    ex(f"REVOKE ALL PRIVILEGES ON TABLE {TABLA} FROM django_standard_role;")
    ex(f"REVOKE ALL PRIVILEGES ON SEQUENCE {TABLA}_id_seq FROM django_standard_role;")


# Inventario (usuario, 2026-12-23): las piezas usadas en cada mantenimiento y los
# ajustes a mano. Solo esquema: lo ya registrado queda con piezas en NULL y no
# resta nada, y el backend viejo inserta sin la columna y no falla. El GRANT de
# api_mantenimiento es de tabla (0090) y cubre la columna nueva.
class Migration(migrations.Migration):

    dependencies = [
        ('api', '0102_gasto_mantenimiento_stock'),
    ]

    operations = [
        migrations.AddField(
            model_name='mantenimiento',
            name='piezas',
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='AjusteInventario',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('pieza', models.CharField(max_length=255)),
                ('cantidad', models.IntegerField()),
                ('motivo', models.CharField(max_length=255)),
                ('usuario', models.CharField(max_length=150)),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'ordering': ['-id'],
                'managed': True,
            },
        ),
        migrations.RunPython(grant, reverse_code=revoke),
    ]
