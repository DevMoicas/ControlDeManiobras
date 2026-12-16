"""MANTENIMIENTO PREVENTIVO por kilometraje (api/mantenimiento_preventivo.py):
los límites de cada tipo de unidad, las fronteras de los colores y que una lectura
de odómetro mal capturada no dispare ni esconda un aviso.

Uso: Manage.py test api.test_mantenimiento_preventivo --settings=config.settings_test
"""
from datetime import date

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from api.mantenimiento_preventivo import color, limites
from api.models import Mantenimiento, ReporteViaje, Tracto

URL = '/api/mantenimiento-preventivo/'


class ColorTests(SimpleTestCase):
    def test_fronteras_de_cada_tipo(self):
        # (tipo, límite, fin del verde, fin del naranja) que dictó el usuario.
        for tipo, limite, verde, naranja in (
                ('trailer', 22000, 24000, 26000), ('Thorton', 15000, 16500, 18000),
                ('rabón', 12000, 13500, 15000), ('1 ton', 10000, 10500, 11000),
                ('1-2 TON', 10000, 10500, 11000)):
            with self.subTest(tipo=tipo):
                par = limites(tipo)
                self.assertEqual(color(limite - 1, *par), 'en_orden')
                self.assertEqual(color(limite, *par), 'verde')
                self.assertEqual(color(verde, *par), 'verde')
                self.assertEqual(color(verde + 1, *par), 'naranja')
                self.assertEqual(color(naranja, *par), 'naranja')
                self.assertEqual(color(naranja + 1, *par), 'rojo')

    def test_un_tipo_desconocido_no_tiene_limite(self):
        self.assertIsNone(limites('grúa'))
        self.assertIsNone(limites(None))


class PreventivoTests(TestCase):
    databases = {'default', 'standard'}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()  # `tractos` es managed=False: settings_test no la crea
        with connections['standard'].schema_editor() as editor:
            editor.create_model(Tracto)

    @classmethod
    def tearDownClass(cls):
        with connections['standard'].schema_editor() as editor:
            editor.delete_model(Tracto)
        super().tearDownClass()

    def setUp(self):
        self.cliente = APIClient()
        self.cliente.force_authenticate(get_user_model().objects.create_user('ana', password='x'))
        Tracto.objects.create(no_eco='NO.08', unidad='KENWORTH', anio=2020, placas='19BD1B', tipo='trailer')
        self.n = 0

    def viaje(self, inicial, final, unidad='19BD1B'):
        self.n += 1
        # bulk_create: sin el save(), que sincroniza tablas que aquí no existen.
        ReporteViaje.objects.bulk_create([ReporteViaje(
            folio=f'A-{self.n}', unidad=unidad, km_inicial=inicial, km_final=final)])

    def mantenimiento(self, km, dia=date(2026, 11, 1), preventivo=True):
        Mantenimiento.objects.create(unidad='19BD1B', que_cambio='Aceite', fecha=dia, kilometraje=km,
                                     descripcion_pieza='-', preventivo=preventivo)

    def fila(self):
        r = self.cliente.get(URL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data), 1)
        return r.data[0]

    def test_cuenta_desde_el_mantenimiento_hasta_la_ultima_lectura(self):
        """Por odómetro y no sumando viajes: los km entre un reporte y otro también cuentan."""
        self.mantenimiento(1000000)
        self.viaje(1001000, 1002000)
        self.viaje(1020000, 1023000)
        f = self.fila()
        self.assertEqual((f['km_actual'], f['recorrido'], f['estado']), (1023000, 23000, 'verde'))
        self.assertEqual((f['no_eco'], f['placas'], f['limite'], f['margen']), ('NO.08', '19BD1B', 22000, 4000))

    def test_una_reparacion_no_reinicia_la_cuenta(self):
        self.mantenimiento(1000000)
        self.mantenimiento(1020000, date(2026, 12, 1), preventivo=False)
        self.viaje(1020000, 1027000)
        self.assertEqual((self.fila()['recorrido'], self.fila()['estado']), (27000, 'rojo'))

    def test_manda_el_preventivo_mas_reciente(self):
        self.viaje(1000000, 1027000)
        self.mantenimiento(1026000, date(2026, 12, 1))
        self.mantenimiento(1000000, date(2026, 11, 1))
        self.assertEqual((self.fila()['recorrido'], self.fila()['estado']), (1000, 'en_orden'))

    def test_un_dedazo_no_cuenta_y_se_señala(self):
        self.mantenimiento(937000)
        self.viaje(938000, 940000)
        self.viaje(9401000, 940500)
        f = self.fila()
        self.assertEqual((f['km_actual'], f['estado']), (940500, 'en_orden'))
        self.assertEqual(f['revisar'], ['A-2'])

    def test_un_dedazo_hacia_abajo_no_estorba(self):
        self.mantenimiento(937000)
        self.viaje(93800, 960000)
        f = self.fila()
        self.assertEqual((f['recorrido'], f['estado'], f['revisar']), (23000, 'verde', []))

    def test_si_el_mantenimiento_no_cuadra_con_los_viajes_no_inventa_color(self):
        self.mantenimiento(100000)
        self.viaje(937000, 940000)
        f = self.fila()
        self.assertEqual((f['estado'], f['recorrido']), ('revisar', None))

    def test_recien_hecho_el_mantenimiento_va_en_cero(self):
        self.viaje(937000, 940000)
        self.mantenimiento(940200)
        self.assertEqual((self.fila()['recorrido'], self.fila()['estado']), (0, 'en_orden'))

    def test_sin_mantenimiento_enseña_el_km_pero_no_color(self):
        self.viaje(937000, 940000)
        f = self.fila()
        self.assertEqual((f['estado'], f['km_actual'], f['recorrido']), ('sin_registro', 940000, None))

    def test_un_km_en_cero_no_es_una_lectura(self):
        self.viaje(0, 940000)
        self.viaje(0, None)
        self.assertEqual(self.fila()['km_actual'], 940000)

    def test_unidad_sin_reportes_ni_mantenimiento(self):
        self.assertEqual((self.fila()['estado'], self.fila()['km_actual']), ('sin_registro', None))

    def test_tipo_sin_limite(self):
        Tracto.objects.update(tipo='grúa')
        self.mantenimiento(1000000)
        self.viaje(1001000, 1090000)
        self.assertEqual(self.fila()['estado'], 'sin_limite')

    def test_pide_sesion_y_es_de_solo_lectura(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)
        self.assertEqual(self.cliente.post(URL, {}).status_code, 405)
