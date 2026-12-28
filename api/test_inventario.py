"""Inventario de piezas: salidas y ajustes (usuario, 2026-12-23).

Lo que rompe en silencio:
  · disponible = comprado (Stock) - usado (Mantenimiento) + ajustes.
  · Nunca en negativo, ni usando de mas ni tocando una compra ya gastada.
  · Ajustar: admin, mecanicos y coordinadores. Los demas, 403.

Solo corre con:  Manage.py test api --settings=config.settings_test
"""
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connections
from rest_framework.test import APIClient

from api.inventario import _CANDADO
from api.models import AjusteInventario, Empleado, Mantenimiento, PerfilUsuario
from api.test_gasto_mantenimiento import GASTO, MANT, Base
from api.views import MantenimientoViewSet

INVENTARIO = f'{GASTO}inventario/'


class InventarioTests(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with connections['standard'].schema_editor() as editor:
            editor.create_model(Empleado)

    @classmethod
    def tearDownClass(cls):
        with connections['standard'].schema_editor() as editor:
            editor.delete_model(Empleado)
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.compra = self.comprar(('Filtro de aceite', 6), ('Balata', 2)).data['id']

    # ── ayudas ──
    def comprar(self, *piezas, **cambios):
        r = self.cliente.post(GASTO, {
            'tipo': 'stock', 'fecha': '2026-12-20', 'proveedor': 'Refaccionaria X', 'monto': '100',
            'metodo_pago': 'efectivo', 'piezas': self.lista(piezas), **cambios}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        return r

    def lista(self, piezas):
        return [{'pieza': p, 'cantidad': c} for p, c in piezas]

    def usar(self, *piezas, **cambios):
        return self.cliente.post(MANT, {
            'unidad': 'ABC1234', 'que_cambio': 'Servicio', 'fecha': '2026-12-21', 'kilometraje': '1000',
            'preventivo': False, 'descripcion_pieza': 'Original', 'piezas': self.lista(piezas), **cambios},
            format='json')

    def hay(self):
        return {f['pieza']: f['cantidad'] for f in self.cliente.get(INVENTARIO).data}

    def con_cargo(self, nombre, cargo):
        u = get_user_model().objects.create_user(nombre, password='x')
        PerfilUsuario.objects.create(usuario=u, empleado=Empleado.objects.create(
            nombre_trabajador=nombre, cargo=cargo))
        c = APIClient()
        c.force_authenticate(user=u)
        return c

    def ajustar(self, cliente, **cambios):
        return cliente.post(f'{INVENTARIO}ajustar/', {
            'pieza': 'Balata', 'contada': 5, 'motivo': 'Conteo', **cambios}, format='json')

    # ── salidas ──
    def test_usar_resta_sin_importar_como_se_escriba(self):
        r = self.usar((' filtro  de ACEITE ', 2))
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.hay(), {'Filtro de aceite': 4, 'Balata': 2})

    def test_una_pieza_agotada_sigue_en_la_lista(self):
        self.usar(('Balata', 2))
        self.assertEqual(self.hay()['Balata'], 0)

    def test_la_lista_es_opcional(self):
        for piezas in ([], None):
            r = self.usar(piezas=piezas)
            self.assertEqual((r.status_code, r.data.get('piezas')), (201, []), r.data)
        self.assertEqual(self.hay()['Balata'], 2)

    def test_no_se_usa_mas_de_lo_que_hay(self):
        for piezas in ([('Balata', 3)], [('Balata', 1), ('balata', 2)]):   # tambien repartido en renglones
            r = self.usar(*piezas)
            self.assertEqual(r.status_code, 400, piezas)
            self.assertEqual(r.data['detail'], 'No alcanza «Balata»: quedan 2.')
        self.assertEqual(self.usar(('Bujía', 1)).data['detail'], '«Bujía» no está en el inventario.')
        self.assertEqual(Mantenimiento.objects.count(), 0)   # no se guardo nada
        self.assertEqual(self.hay()['Balata'], 2)

    def test_el_inventario_queda_bloqueado_mientras_se_guarda(self):
        # La transaccion del test sigue abierta: otra conexion no puede tomar el candado.
        self.usar(('Balata', 1))
        otra = connections['default'].copy()
        try:
            with otra.cursor() as c:
                c.execute('SELECT pg_try_advisory_xact_lock(%s)', [_CANDADO])
                self.assertFalse(c.fetchone()[0])
        finally:
            otra.close()

    def test_el_registro_se_lee_con_el_inventario_ya_bloqueado(self):
        # Leerlo antes dejaba guardar encima de lo que otro acababa de corregir.
        url = f"{MANT}{self.usar(('Balata', 1)).data['id']}/"
        for cliente, metodo in ((self.cliente, 'patch'), (self.admin, 'delete')):
            pasos = []
            leer = MantenimientoViewSet.get_object
            with patch('api.inventario._bloquear', side_effect=lambda: pasos.append('bloquear')), \
                    patch.object(MantenimientoViewSet, 'get_object', autospec=True,
                                 side_effect=lambda v: pasos.append('leer') or leer(v)):
                getattr(cliente, metodo)(url, {}, format='json')
            self.assertEqual(pasos[:2], ['bloquear', 'leer'], metodo)

    def test_piezas_mal_formadas(self):
        for piezas in ('Balata', [{'pieza': 'Balata'}], [{'pieza': 'Balata', 'cantidad': 0}],
                       [{'pieza': 'Bal\x00ata', 'cantidad': 1}], [{'pieza': 'Balata', 'cantidad': 1}] * 201):
            self.assertEqual(self.usar(piezas=piezas).status_code, 400, piezas)
        # Sustituto Unicode suelto: escapado, que es como llega por HTTP. Daba 500.
        cuerpo = json.dumps({'unidad': 'ABC1234', 'que_cambio': 'x', 'fecha': '2026-12-21', 'kilometraje': '1',
                             'piezas': [{'pieza': '\ud800', 'cantidad': 1}]})
        r = self.cliente.post(MANT, cuerpo, content_type='application/json')
        self.assertEqual((r.status_code, list(r.data)), (400, ['piezas']))

    def test_editar_no_cuenta_en_contra_lo_que_ya_usaba(self):
        url = f"{MANT}{self.usar(('Balata', 2)).data['id']}/"
        # Reenviar lo mismo con todo gastado se guarda.
        r = self.cliente.patch(url, {'piezas': self.lista([('Balata', 2)])}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        r = self.cliente.patch(url, {'piezas': self.lista([('Balata', 3)])}, format='json')
        self.assertEqual((r.status_code, r.data['detail']), (400, 'No alcanza «Balata»: quedan 2.'))
        self.cliente.patch(url, {'piezas': self.lista([('Balata', 1)])}, format='json')
        self.assertEqual(self.hay()['Balata'], 1)

    def test_un_patch_sin_piezas_no_las_borra(self):
        url = f"{MANT}{self.usar(('Balata', 1)).data['id']}/"
        r = self.cliente.patch(url, {'que_cambio': 'Otra cosa'}, format='json')
        self.assertEqual(r.data['piezas'], [{'pieza': 'Balata', 'cantidad': 1}])

    def test_borrar_el_mantenimiento_devuelve_las_piezas(self):
        id_ = self.usar(('Balata', 2)).data['id']
        self.assertEqual(self.admin.delete(f'{MANT}{id_}/').status_code, 204)
        self.assertEqual(self.hay()['Balata'], 2)

    # ── compras ya gastadas ──
    def test_no_se_toca_una_compra_ya_usada(self):
        self.usar(('Balata', 2))
        url = f'{GASTO}{self.compra}/'
        cambios = [
            {'piezas': self.lista([('Filtro de aceite', 6), ('Balata', 1)])},    # reducir
            {'piezas': self.lista([('Filtro de aceite', 6), ('Balatas', 2)])},   # renombrar
            {'tipo': 'reparacion', 'unidad': 'ABC1234', 'descripcion': 'x'},     # deja de ser stock
        ]
        for datos in cambios:
            r = self.cliente.patch(url, datos, format='json')
            self.assertEqual(r.status_code, 400, datos)
            self.assertIn('«Balata»', r.data['detail'])
        self.assertEqual(self.admin.delete(url).status_code, 400)
        self.assertEqual(self.hay(), {'Filtro de aceite': 6, 'Balata': 0})

    def test_lo_no_usado_de_una_compra_si_se_cambia(self):
        self.usar(('Balata', 1))
        r = self.cliente.patch(f'{GASTO}{self.compra}/', {'piezas': self.lista([('Balata', 1)])}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.hay(), {'Balata': 0})

    # ── ajustes ──
    def test_ajustar_guarda_la_diferencia_y_quien(self):
        r = self.ajustar(self.admin, pieza='balata', contada=5)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.hay()['Balata'], 5)
        self.ajustar(self.admin, contada=0, usuario='otro')
        self.assertEqual(self.hay()['Balata'], 0)
        self.assertEqual(list(AjusteInventario.objects.order_by('id').values_list('pieza', 'cantidad', 'usuario')),
                         [('Balata', 3, 'mant_admin'), ('Balata', -5, 'mant_admin')])

    def test_ajustar_da_de_alta_lo_que_ya_habia_en_el_almacen(self):
        self.assertEqual(self.ajustar(self.admin, pieza=' Bujía ', contada=8).status_code, 201)
        self.assertEqual(self.hay()['Bujía'], 8)
        self.assertEqual(self.usar(('Bujía', 1)).status_code, 201)

    def test_ajuste_no_valido(self):
        for malo in ({'motivo': '  '}, {'contada': -1}, {'contada': 1.5}, {'contada': None},
                     {'pieza': ''}, {'contada': 2}):   # 2 es lo que ya hay
            self.assertEqual(self.ajustar(self.admin, **malo).status_code, 400, malo)
        self.assertEqual(AjusteInventario.objects.count(), 0)

    def test_quien_puede_ajustar(self):
        for i, cargo in enumerate(('Mecánico', 'MECANICO', ' coordinador ', 'Coordinador nocturno')):
            c = self.con_cargo(f'si{i}', cargo)
            self.assertEqual(c.get(f'{INVENTARIO}acceso/').data, {'ajustar': True}, cargo)
            self.assertEqual(self.ajustar(c, contada=10 + i).status_code, 201, cargo)
        for c in (self.cliente, self.con_cargo('no', 'Comercial')):
            self.assertEqual(c.get(f'{INVENTARIO}acceso/').data, {'ajustar': False})
            self.assertEqual(self.ajustar(c).status_code, 403)
        self.assertEqual(self.ajustar(APIClient()).status_code, 401)

    # ── historial ──
    def test_historial_de_una_pieza(self):
        self.usar(('Balata', 1))
        self.ajustar(self.admin, contada=4, motivo='Había más')
        r = self.cliente.get(f'{INVENTARIO}historial/', {'pieza': 'BALATA'})
        self.assertEqual(r.status_code, 200)
        filas = [(f['movimiento'], f['cantidad'], f['detalle']) for f in r.data]
        self.assertCountEqual(filas, [('Compra', 2, 'Refaccionaria X'), ('Uso', -1, 'ABC1234'),
                                      ('Ajuste', 3, 'Había más · mant_admin')])
        # Compra 20/12 y uso 21/12: lo mas reciente primero.
        fechas = [str(f['fecha']) for f in r.data]
        self.assertEqual(fechas, sorted(fechas, reverse=True))
        self.assertEqual(self.cliente.get(f'{INVENTARIO}historial/', {'pieza': 'Nada'}).data, [])
        self.assertEqual(APIClient().get(f'{INVENTARIO}historial/').status_code, 401)
