"""El HISTORIAL DE EMPLEADOS (api/historial_empleados.py): cada ingreso y salida
se guarda para siempre, aunque el empleado reingrese, se borre o se vuelva a dar
de alta, y solo staff lo consulta.

Uso: Manage.py test api.test_historial_empleados --settings=config.settings_test
"""
from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TestCase
from rest_framework.test import APIClient

from api.historial_empleados import TRIGGER
from api.models import Empleado

URL = '/api/historial-empleados/'


class HistorialEmpleadosTests(TestCase):
    databases = {'default', 'standard'}

    @classmethod
    def setUpClass(cls):
        # `empleados` es managed=False: settings_test no la crea. Y como el modelo
        # miente sobre fecha_ingreso (CharField), se pasa a `date`, que es lo real.
        super().setUpClass()
        with connections['standard'].schema_editor() as editor:
            editor.create_model(Empleado)
            editor.execute('ALTER TABLE empleados ALTER COLUMN fecha_ingreso '
                           'TYPE date USING fecha_ingreso::date')
            editor.execute(TRIGGER, params=None)  # sin params: lleva %ROWTYPE

    @classmethod
    def tearDownClass(cls):
        with connections['standard'].schema_editor() as editor:
            editor.delete_model(Empleado)
        super().tearDownClass()

    def setUp(self):
        self.cliente = APIClient()
        self.cliente.force_authenticate(
            get_user_model().objects.create_user('jefa', password='x', is_staff=True))

    def alta(self, nombre='JUAN PEREZ', ingreso='2025-02-03', salida=None):
        r = self.cliente.post('/api/empleados/', {
            'nombre_trabajador': nombre, 'cargo': 'Operador',
            'fecha_ingreso': ingreso, 'fecha_salida': salida}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        return r.data['id']

    def editar(self, pk, **campos):
        r = self.cliente.patch(f'/api/empleados/{pk}/', campos, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def historial(self):
        r = self.cliente.get(URL)
        self.assertEqual(r.status_code, 200)
        return [(e['nombre'], e['estado'],
                 [(str(p['ingreso'] or ''), str(p['salida'] or '')) for p in e['periodos']])
                for e in r.data]

    def test_alta_y_salida_son_un_solo_periodo(self):
        pk = self.alta()
        self.assertEqual(self.historial(), [('JUAN PEREZ', 'activo', [('2025-02-03', '')])])
        self.editar(pk, fecha_salida='2025-11-15')
        self.assertEqual(self.historial(), [('JUAN PEREZ', 'salio', [('2025-02-03', '2025-11-15')])])

    def test_reingreso_abre_periodo_y_quita_la_salida_del_empleado(self):
        pk = self.alta(salida='2025-11-15')
        # El formulario manda la fila entera: la salida vieja va en la petición.
        datos = self.editar(pk, fecha_ingreso='2026-08-10', fecha_salida='2025-11-15')
        self.assertIsNone(datos['fecha_salida'])
        self.assertEqual(self.historial(), [
            ('JUAN PEREZ', 'activo', [('2026-08-10', ''), ('2025-02-03', '2025-11-15')])])

    def test_reingreso_quitando_la_salida_en_el_mismo_guardado(self):
        pk = self.alta(salida='2025-11-15')
        self.editar(pk, fecha_ingreso='2026-08-10', fecha_salida=None)
        self.assertEqual(self.historial()[0][2],
                         [('2026-08-10', ''), ('2025-02-03', '2025-11-15')])

    def test_reingreso_en_dos_guardados_no_pierde_la_salida(self):
        pk = self.alta(salida='2025-11-15')
        self.editar(pk, fecha_salida=None)
        self.assertEqual(self.historial()[0][1:], ('activo', [('2025-02-03', '')]))
        self.editar(pk, fecha_ingreso='2026-08-10')
        self.assertEqual(self.historial()[0][2],
                         [('2026-08-10', ''), ('2025-02-03', '2025-11-15')])

    def test_reingreso_el_mismo_dia_de_la_salida(self):
        pk = self.alta(salida='2025-11-15')
        datos = self.editar(pk, fecha_ingreso='2025-11-15', fecha_salida='2025-11-15')
        self.assertIsNone(datos['fecha_salida'])
        self.assertEqual(self.historial()[0][1:], (
            'activo', [('2025-11-15', ''), ('2025-02-03', '2025-11-15')]))

    def test_corregir_una_fecha_no_es_un_reingreso(self):
        pk = self.alta()
        self.editar(pk, fecha_ingreso='2025-02-05')
        self.editar(pk, fecha_salida='2025-11-15')
        self.editar(pk, fecha_salida='2025-11-16')
        self.editar(pk, telefono='3141234567')
        self.assertEqual(self.historial()[0][2], [('2025-02-05', '2025-11-16')])

    def test_borrar_al_empleado_conserva_su_historial(self):
        pk = self.alta(salida='2025-11-15')
        self.assertEqual(self.cliente.delete(f'/api/empleados/{pk}/').status_code, 204)
        self.assertEqual(self.historial(),
                         [('JUAN PEREZ', 'eliminado', [('2025-02-03', '2025-11-15')])])

    def test_borrado_y_vuelto_a_dar_de_alta_se_une_por_nombre(self):
        pk = self.alta(salida='2025-11-15')
        self.cliente.delete(f'/api/empleados/{pk}/')
        self.alta(nombre=' juan  Perez ', ingreso='2026-08-10')
        self.assertEqual([h[1:] for h in self.historial()], [
            ('activo', [('2026-08-10', ''), ('2025-02-03', '2025-11-15')])])

    def test_borrado_sin_capturar_salida_no_pierde_el_ingreso_anterior(self):
        pk = self.alta()
        self.cliente.delete(f'/api/empleados/{pk}/')
        self.alta(ingreso='2026-08-10')
        self.assertEqual(self.historial()[0][2], [('2026-08-10', ''), ('2025-02-03', '')])

    def test_un_homonimo_que_sigue_en_el_catalogo_no_se_mezcla(self):
        self.alta()
        self.alta(ingreso='2026-01-01')
        self.assertEqual([len(h[2]) for h in self.historial()], [1, 1])

    def test_cambiar_el_nombre_se_ve_en_todo_el_historial(self):
        pk = self.alta()
        self.editar(pk, nombre_trabajador='JUAN PEREZ SOTO')
        self.assertEqual(self.historial()[0][0], 'JUAN PEREZ SOTO')

    def test_una_salida_anterior_al_ingreso_se_rechaza(self):
        pk = self.alta()
        r = self.cliente.patch(f'/api/empleados/{pk}/', {'fecha_salida': '2024-01-01'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('anterior a la de ingreso', str(r.data['detail']))
        r = self.cliente.post('/api/empleados/', {
            'nombre_trabajador': 'X', 'cargo': 'Operador',
            'fecha_ingreso': '2025-02-03', 'fecha_salida': '2024-01-01'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_solo_administradores_y_solo_lectura(self):
        self.assertEqual(self.cliente.post(URL, {}).status_code, 405)
        normal = APIClient()
        self.assertEqual(normal.get(URL).status_code, 401)
        normal.force_authenticate(get_user_model().objects.create_user('ana', password='x'))
        self.assertEqual(normal.get(URL).status_code, 403)
