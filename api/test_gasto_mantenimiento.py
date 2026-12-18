"""Mantenimiento, Gastos mantenimiento y No. Eco del remolque (usuario, 2026-11-25).

Lo que rompe en silencio:
  · Solo unidades PROPIAS (catalogo `tractos`) o remolques del catalogo, y
    exactamente uno de los dos: el selector lo limita, el POST/PATCH lo exige.
  · El apiClient del frontend manda null en vez de '' para el que no se eligio.
  · Editar: todos. Borrar: solo admin (is_staff).
  · No. Eco es opcional y UNICO: dos remolques sin numero no pueden chocar.

Solo corre con:  Manage.py test api --settings=config.settings_test
"""
from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TestCase
from rest_framework.test import APIClient

from api.models import Tracto, Remolque

MANT = '/api/mantenimientos/'
GASTO = '/api/gastos-mantenimiento/'


class Base(TestCase):
    databases = {'default', 'standard'}

    @classmethod
    def setUpClass(cls):
        # `tractos` y `remolques` son managed=False: settings_test no las crea.
        super().setUpClass()
        with connections['standard'].schema_editor() as editor:
            editor.create_model(Tracto)
            editor.create_model(Remolque)

    @classmethod
    def tearDownClass(cls):
        with connections['standard'].schema_editor() as editor:
            editor.delete_model(Remolque)
            editor.delete_model(Tracto)
        super().tearDownClass()

    def setUp(self):
        Usuario = get_user_model()
        self.cliente = APIClient()
        self.cliente.force_authenticate(user=Usuario.objects.create_user('mant_user', password='x'))
        self.admin = APIClient()
        self.admin.force_authenticate(user=Usuario.objects.create_user('mant_admin', password='x', is_staff=True))
        Tracto.objects.create(no_eco='01', unidad='Kenworth', anio=2020, placas='ABC1234', tipo='Tracto')
        Remolque.objects.create(no_eco='R-01', color='Rojo', tipo='Caja', placas='REM123')


class MantenimientoTests(Base):
    def datos(self, **cambios):
        return {'unidad': 'ABC1234', 'remolque': None, 'que_cambio': 'Balatas',
                'fecha': '2026-11-25', 'kilometraje': '123456.1234567891',
                'descripcion_pieza': 'Original', **cambios}

    def test_la_pieza_es_opcional_solo_en_el_preventivo(self):
        for vacia in (None, '', '  '):
            r = self.cliente.post(MANT, self.datos(preventivo=True, descripcion_pieza=vacia), format='json')
            self.assertEqual((r.status_code, r.data.get('descripcion_pieza')), (201, ''), r.data)
            mala = self.cliente.post(MANT, self.datos(preventivo=False, descripcion_pieza=vacia), format='json')
            self.assertEqual(mala.status_code, 400)
        # Pasar a reparación un preventivo sin pieza también la exige.
        url = f"{MANT}{r.data['id']}/"
        self.assertEqual(self.cliente.patch(url, {'preventivo': False}, format='json').status_code, 400)
        self.assertEqual(self.cliente.patch(
            url, {'preventivo': False, 'descripcion_pieza': 'Original'}, format='json').status_code, 200)

    def test_registra_y_conserva_decimales(self):
        r = self.cliente.post(MANT, self.datos(), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['kilometraje'], '123456.1234567891')
        self.assertEqual(r.data['remolque'], '')

    def test_rechaza_unidad_ajena_y_remolque_fuera_del_catalogo(self):
        self.assertEqual(self.cliente.post(MANT, self.datos(unidad='TER9999'), format='json').status_code, 400)
        r = self.cliente.post(MANT, self.datos(unidad=None, remolque='NOEXISTE'), format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('remolque', r.data)

    def test_uno_u_otro_nunca_ambos_ni_ninguno(self):
        self.assertEqual(self.cliente.post(MANT, self.datos(unidad=None, remolque='REM123'), format='json').status_code, 201)
        for unidad, remolque in (('ABC1234', 'REM123'), (None, None)):
            r = self.cliente.post(MANT, self.datos(unidad=unidad, remolque=remolque), format='json')
            self.assertEqual(r.status_code, 400, (unidad, remolque))

    def test_editar_todos_borrar_solo_admin(self):
        id_ = self.cliente.post(MANT, self.datos(), format='json').data['id']
        r = self.cliente.patch(f'{MANT}{id_}/', {'que_cambio': 'Llantas'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        # Cambiar a remolque: el vehiculo se vacia en el mismo PATCH.
        r = self.cliente.patch(f'{MANT}{id_}/', {'unidad': None, 'remolque': 'REM123'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        # Un PATCH que dejaria los dos puestos se rechaza.
        self.assertEqual(self.cliente.patch(f'{MANT}{id_}/', {'unidad': 'ABC1234'}, format='json').status_code, 400)
        self.assertEqual(self.cliente.delete(f'{MANT}{id_}/').status_code, 403)
        self.assertEqual(self.admin.delete(f'{MANT}{id_}/').status_code, 204)

    def test_filtra_por_unidad(self):
        # Filtro de las paginas (usuario, 2026-11-26): solo los de esa unidad.
        self.cliente.post(MANT, self.datos(), format='json')
        self.cliente.post(MANT, self.datos(unidad=None, remolque='REM123'), format='json')
        for url in (MANT, GASTO):
            r = self.cliente.get(f'{url}?unidad=ABC1234')
            self.assertEqual(r.status_code, 200)
        filas = self.cliente.get(f'{MANT}?unidad=ABC1234').data['results']
        self.assertEqual([f['unidad'] for f in filas], ['ABC1234'])
        filas = self.cliente.get(f'{MANT}?remolque=REM123').data['results']
        self.assertEqual([f['remolque'] for f in filas], ['REM123'])


class GastoMantenimientoTests(Base):
    def datos(self, **cambios):
        return {'unidad': None, 'remolque': 'REM123', 'descripcion': 'Cambio de balatas',
                'monto': '1500.50', 'metodo_pago': 'tdc', 'fecha': '2026-11-25', **cambios}

    def test_registra_editar_y_borrar(self):
        r = self.cliente.post(GASTO, self.datos(), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        id_ = r.data['id']
        r = self.cliente.patch(f'{GASTO}{id_}/', {'metodo_pago': 'efectivo'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.cliente.delete(f'{GASTO}{id_}/').status_code, 403)
        self.assertEqual(self.admin.delete(f'{GASTO}{id_}/').status_code, 204)

    def test_valida_metodo_y_uno_u_otro(self):
        self.assertEqual(self.cliente.post(GASTO, self.datos(metodo_pago='cheque'), format='json').status_code, 400)
        self.assertEqual(self.cliente.post(GASTO, self.datos(unidad='ABC1234'), format='json').status_code, 400)
        self.assertEqual(self.cliente.post(GASTO, self.datos(monto='-1'), format='json').status_code, 400)
        self.assertEqual(self.cliente.post(GASTO, self.datos(fecha=None), format='json').status_code, 400)

    def test_proveedor_y_factura_opcionales(self):
        r = self.cliente.post(GASTO, self.datos(proveedor=None, no_factura=None), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data['proveedor'], r.data['no_factura']), ('', ''))
        r = self.cliente.post(GASTO, self.datos(proveedor=' Refaccionaria X '), format='json')
        self.assertEqual(r.data['proveedor'], 'Refaccionaria X')

    def test_transferencia(self):
        # Metodo nuevo (usuario, 2026-12-18), en reparacion y en stock.
        r = self.cliente.post(GASTO, self.datos(metodo_pago='transferencia'), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['tipo'], 'reparacion')   # sin tipo: como antes

    # Stock (usuario, 2026-12-18): piezas compradas para el inventario, sin
    # vehiculo ni remolque y con la lista de piezas en vez de la descripcion.
    def stock(self, **cambios):
        return self.datos(**{'tipo': 'stock', 'remolque': None, 'descripcion': None,
                             'piezas': [{'pieza': ' Filtro de aceite ', 'cantidad': 4},
                                        {'pieza': 'Balata', 'cantidad': 2}], **cambios})

    def test_stock_sin_vehiculo_con_piezas(self):
        r = self.cliente.post(GASTO, self.stock(metodo_pago='transferencia'), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data['unidad'], r.data['remolque'], r.data['descripcion']), ('', '', ''))
        self.assertEqual(r.data['piezas'], [{'pieza': 'Filtro de aceite', 'cantidad': 4},
                                            {'pieza': 'Balata', 'cantidad': 2}])
        # Cuerpo tal cual lo manda el frontend (postAnidado, sin sanitizar):
        # opcionales en '' y sin descripcion.
        cuerpo = {'tipo': 'stock', 'fecha': '2026-12-18', 'proveedor': '', 'no_factura': '',
                  'monto': '850.00', 'metodo_pago': 'efectivo', 'unidad': '', 'remolque': '',
                  'piezas': [{'pieza': 'Filtro', 'cantidad': 2}, {'pieza': 'Balata', 'cantidad': 4}]}
        r = self.cliente.post(GASTO, cuerpo, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(len(r.data['piezas']), 2)
        r = self.cliente.patch(f"{GASTO}{r.data['id']}/", {**cuerpo, 'piezas': [{'pieza': 'Filtro', 'cantidad': 3}]}, format='json')
        self.assertEqual((r.status_code, r.data['piezas']), (200, [{'pieza': 'Filtro', 'cantidad': 3}]))

    def test_stock_valida_piezas_y_sin_vehiculo(self):
        malos = [
            self.stock(remolque='REM123'),                          # stock no lleva remolque
            self.stock(piezas=[]),                                  # al menos una pieza
            self.stock(piezas=[{'pieza': '', 'cantidad': 1}]),      # sin nombre
            self.stock(piezas=[{'pieza': 'Balata', 'cantidad': 0}]),
            self.stock(piezas=[{'pieza': 'Balata', 'cantidad': 1.5}]),
            self.stock(piezas=[{'pieza': 'Balata'}]),
            self.stock(piezas='Balata'),
            self.stock(tipo='otro'),
            self.stock(piezas=[{'pieza': 'Balata', 'cantidad': 1}] * 201),   # tope de renglones
        ]
        for datos in malos:
            self.assertEqual(self.cliente.post(GASTO, datos, format='json').status_code, 400, datos)

    def test_filtra_por_tipo(self):
        # Dos vistas en la pagina (usuario, 2026-12-18): reparaciones y stock.
        self.cliente.post(GASTO, self.datos(), format='json')
        self.cliente.post(GASTO, self.stock(), format='json')
        for tipo in ('reparacion', 'stock'):
            filas = self.cliente.get(f'{GASTO}?tipo={tipo}').data['results']
            self.assertEqual([f['tipo'] for f in filas], [tipo])

    def test_inventario_suma_el_stock(self):
        # Pestana Inventario (usuario, 2026-12-18): cada pieza con lo comprado en
        # stock. Mismo nombre sin importar mayusculas ni espacios; la reparacion no cuenta.
        self.cliente.post(GASTO, self.stock(), format='json')     # Filtro de aceite 4, Balata 2
        self.cliente.post(GASTO, self.stock(piezas=[{'pieza': 'balata ', 'cantidad': 3},
                                                    {'pieza': 'Bujía', 'cantidad': 1}]), format='json')
        self.cliente.post(GASTO, self.datos(), format='json')
        r = self.cliente.get(f'{GASTO}inventario/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, [{'pieza': 'Balata', 'cantidad': 5},
                                  {'pieza': 'Bujía', 'cantidad': 1},
                                  {'pieza': 'Filtro de aceite', 'cantidad': 4}])
        self.assertEqual(APIClient().get(f'{GASTO}inventario/').status_code, 401)

    def test_reparacion_sigue_igual(self):
        # La reparacion sigue pidiendo descripcion y vehiculo o remolque, y no guarda piezas.
        self.assertEqual(self.cliente.post(GASTO, self.datos(descripcion=''), format='json').status_code, 400)
        self.assertEqual(self.cliente.post(GASTO, self.datos(remolque=None), format='json').status_code, 400)
        r = self.cliente.post(GASTO, self.datos(piezas=[{'pieza': 'Balata', 'cantidad': 1}]), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['piezas'], [])


class NoEcoRemolqueTests(Base):
    def test_no_eco_vacio_no_choca_y_repetido_si(self):
        for placas in ('REM200', 'REM201'):
            r = self.cliente.post('/api/remolques/', {'no_eco': '', 'color': 'Azul', 'tipo': 'Caja', 'placas': placas}, format='json')
            self.assertEqual(r.status_code, 201, r.data)
            self.assertIsNone(r.data['no_eco'])
        r = self.cliente.post('/api/remolques/', {'no_eco': 'R-01', 'color': 'Azul', 'tipo': 'Caja', 'placas': 'REM202'}, format='json')
        self.assertEqual(r.status_code, 400)
