"""Gastos TAG (usuario, 2026-11-26): cargar el CSV del TAG y ligar cada caseta
al viaje que le toca. Las reglas estan en el docstring de api/casetas_tag.py.

Lo que rompe en silencio:
  · Subir dos veces el mismo archivo duplica el gasto; Consecar solo no lo
    distingue: el proveedor lo reusa.
  · Una caseta de antes del dia de la maniobra abre el viaje equivocado.
  · San Marcos y Sayula no dicen sentido: solo son salida tras una pausa.
  · Un flete local (bodega, mismo puerto) se quedaria el viaje de otro.
  · El respaldo (no se cobro la salida) no puede robar la salida del otro puerto.
  · Full repartido: cada unidad con SU folio.
  · gasto_tag ya no se captura a mano: un PATCH no lo pisa.

Solo corre con:  Manage.py test api.test_casetas_tag --settings=config.settings_test
"""
from datetime import date, datetime, timezone
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections
from django.test import TestCase
from rest_framework.test import APIClient

from api.casetas_tag import ZONA, leer
from api.models import CasetaTag, Gasto, Maniobra, Tracto, Vacio

CABECERA = 'Tag,No.Economico,Fecha,Hora,Caseta,Carril,Clase,Importe,Saldo,Fecha Aplicacion,Hora Aplicacion,Consecar\n'
URL = '/api/gastos-tag/'


def csv(*filas):
    """filas: (placas, 'dd/mm/aaaa', 'hh:mm:ss', caseta, carril, importe, consecar)."""
    cuerpo = ''.join(f'IMDM1..,{u},{f},{h},{c},{k},1,"-${i}",$0.00,{f},{h},{n}\n' for u, f, h, c, k, i, n in filas)
    return (CABECERA + cuerpo).encode()


def hora(texto):
    return datetime.strptime(texto, '%d/%m/%Y %H:%M').replace(tzinfo=ZONA)


class Base(TestCase):
    databases = {'default', 'standard'}

    @classmethod
    def setUpClass(cls):
        # maniobras, vacios, gastos y tractos son managed=False: settings_test no las crea.
        super().setUpClass()
        with connections['standard'].schema_editor() as editor:
            for modelo in (Maniobra, Vacio, Gasto, Tracto):
                editor.create_model(modelo)

    @classmethod
    def tearDownClass(cls):
        with connections['standard'].schema_editor() as editor:
            for modelo in (Tracto, Gasto, Vacio, Maniobra):
                editor.delete_model(modelo)
        super().tearDownClass()

    def setUp(self):
        Usuario = get_user_model()
        self.cliente = APIClient()
        self.cliente.force_authenticate(user=Usuario.objects.create_user('tag_user', password='x'))
        self.admin = APIClient()
        self.admin.force_authenticate(user=Usuario.objects.create_user('tag_admin', password='x', is_staff=True))
        for i, placas in enumerate(('52BG9A', '88BK5H')):
            Tracto.objects.create(no_eco=f'0{i}', unidad='Kenworth', anio=2020, placas=placas, tipo='Tracto')

    def subir(self, contenido):
        r = self.cliente.post(f'{URL}cargar/', {'archivo': SimpleUploadedFile('tag.csv', contenido)},
                              format='multipart')
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def maniobra(self, **datos):
        m = Maniobra.objects.create(**{'unidad': '52BG9A', 'folio': 'A-1', **datos})
        Gasto.objects.create(maniobra=m)
        return m

    def ligadas(self, m):
        return sorted(c.caseta for c in CasetaTag.objects.filter(maniobra=m))


class LecturaYCargaTests(Base):
    def test_lee_importe_en_positivo_y_hora_sin_segundos(self):
        filas, errores = leer(csv(('52BG9A', '22/11/2026', '15:41', 'FELICIANO VIAPASS',
                                   'CARDENAS-FELICIANO', '1,511.00', '2691627')))
        self.assertEqual(errores, [])
        self.assertEqual(filas[0]['importe'], Decimal('1511.00'))
        self.assertEqual(filas[0]['fecha_hora'], hora('22/11/2026 15:41'))

    def test_sin_columnas_obligatorias_es_400(self):
        r = self.cliente.post(f'{URL}cargar/', {'archivo': SimpleUploadedFile('x.csv', b'Tag,Fecha\n1,2\n')},
                              format='multipart')
        self.assertEqual(r.status_code, 400)

    def test_ignora_ajenas_y_no_duplica_al_resubir(self):
        archivo = csv(('52BG9A', '22/11/2026', '15:41:00', 'LA PIEDAD', 'LA PIEDAD 3', '23.00', '111'),
                      ('52BG9A', '23/11/2026', '10:00:00', 'DOVALI', 'DOVALI 4', '40.00', '0'),
                      ('TER9999', '23/11/2026', '11:00:00', 'DOVALI', 'DOVALI 4', '40.00', '222'))
        r = self.subir(archivo)
        self.assertEqual((r['nuevas'], r['ajenas']), (2, ['TER9999']))
        # El repetido es el mismo TAG, fecha y hora, caseta, importe y Consecar.
        self.assertEqual(self.subir(archivo)['nuevas'], 0)
        self.assertEqual(CasetaTag.objects.count(), 2)

    def test_el_mismo_consecar_en_otro_cobro_no_es_repetido(self):
        # Del CSV del ano: el proveedor reusa Consecar, y un cobro doble real
        # (24 s despues, mismo Consecar) tambien se guarda.
        self.subir(csv(('52BG9A', '26/02/2026', '00:50:49', 'ECUANDUREO', 'ECUANDUREO VH 7', '90.00', '1504002'),
                       ('88BK5H', '26/02/2026', '00:50:25', 'ECUANDUREO', 'ECUANDUREO VH 7', '90.00', '1504002'),
                       ('52BG9A', '11/05/2026', '13:45:22', 'JALOSTOTITLAN', 'JALOSTOTITLAN 2', '210.00', '2288068'),
                       ('52BG9A', '11/05/2026', '13:45:46', 'JALOSTOTITLAN', 'JALOSTOTITLAN 2', '210.00', '2288068')))
        self.assertEqual(CasetaTag.objects.count(), 4)

    def test_la_unidad_sale_de_los_numeros_del_tag_pase_y_si_no_de_las_placas(self):
        # El TAG del CSV (csv() pone 'IMDM1..') es el del tracto 88BK5H aunque
        # No.Economico diga otra cosa; un TAG sin registrar usa las placas.
        Tracto.objects.filter(placas='88BK5H').update(tag='IMDM 1')
        self.subir(csv(('52BG9A', '22/11/2026', '15:41:00', 'LA PIEDAD', 'LA PIEDAD 3', '23.00', '111')))
        self.assertEqual(CasetaTag.objects.get().unidad, '88BK5H')
        Tracto.objects.filter(placas='88BK5H').update(tag='IMDM2')
        self.subir(csv(('52BG9A', '23/11/2026', '15:41:00', 'LA PIEDAD', 'LA PIEDAD 3', '23.00', '112')))
        self.assertEqual(CasetaTag.objects.get(consecar='112').unidad, '52BG9A')


class LigadoTests(Base):
    def test_lazaro_se_queda_todo_hasta_la_siguiente_salida_y_vuelca_al_gasto(self):
        # Sale de Cardenas y regresa por Manzanillo; sin otro viaje, sigue sumando.
        m = self.maniobra(origen='LAZARO C', destino='CD HIDALGO', tipo_servicio='carga_suelta',
                          fecha_pis=date(2026, 11, 10))
        self.subir(csv(('52BG9A', '09/11/2026', '10:00:00', 'LA PIEDAD', 'LA PIEDAD 3', '23.00', '1'),
                       ('52BG9A', '10/11/2026', '23:47:40', 'FELICIANO VIAPASS', 'CARDENAS-FELICIANO', '511.00', '2'),
                       ('52BG9A', '11/11/2026', '01:00:03', 'LAS CAÑAS VIAPASS', 'CARDENAS-ITALIA', '342.00', '3'),
                       ('52BG9A', '19/11/2026', '05:16:41', 'SAN MARCOS II', 'SAN MARCOS II 3', '316.00', '4'),
                       ('52BG9A', '20/11/2026', '09:00:00', 'DOVALI', 'DOVALI 4', '40.00', '5')))
        self.assertEqual(self.ligadas(m), ['DOVALI', 'FELICIANO VIAPASS', 'LAS CAÑAS VIAPASS', 'SAN MARCOS II'])
        self.assertEqual(Gasto.objects.get(maniobra=m).gasto_tag, Decimal('1209.00'))
        self.assertEqual(CasetaTag.objects.filter(maniobra__isnull=True).count(), 1)

    def test_san_marcos_tras_una_pausa_es_la_salida_del_siguiente(self):
        lazaro = self.maniobra(origen='LAZARO C', destino='CD HIDALGO', tipo_servicio='carga_suelta',
                               fecha_pis=date(2026, 11, 10))
        manz = self.maniobra(origen='MANZANILLO', destino='QUERETARO', tipo_servicio='carga_suelta',
                             fecha_pis=date(2026, 11, 18), folio='F-2')
        self.subir(csv(('52BG9A', '10/11/2026', '23:47:40', 'FELICIANO VIAPASS', 'CARDENAS-FELICIANO', '511.00', '2'),
                       ('52BG9A', '19/11/2026', '05:16:41', 'SAN MARCOS II', 'SAN MARCOS II 3', '316.00', '4'),
                       ('52BG9A', '19/11/2026', '22:16:34', 'LA PIEDAD', 'LA PIEDAD 3', '23.00', '5')))
        self.assertEqual(self.ligadas(lazaro), ['FELICIANO VIAPASS'])
        self.assertEqual(self.ligadas(manz), ['LA PIEDAD', 'SAN MARCOS II'])

    def test_sayula_de_regreso_sin_pausa_no_abre_viaje(self):
        # Sale por Sayula Remota (no cobro San Marcos); regresa Sayula -> San Marcos
        # sin pausa: no es salida. El siguiente sale tras la pausa en el puerto.
        m = self.maniobra(origen='MANZANILLO', destino='SILAO', tipo_servicio='carga_suelta',
                          fecha_pis=date(2026, 11, 4))
        sig = self.maniobra(origen='MANZANILLO', destino='MORELOS', tipo_servicio='carga_suelta',
                            fecha_pis=date(2026, 11, 5), folio='F-2')
        self.subir(csv(('52BG9A', '04/11/2026', '17:11:00', 'SAYULA REMOTA', 'SAYULA REMOTA 13', '57.00', '1'),
                       ('52BG9A', '05/11/2026', '09:04:00', 'LEON', 'SAN FRANCISCO 10', '102.00', '2'),
                       ('52BG9A', '05/11/2026', '15:00:00', 'OCOTLAN', 'OCOTLAN 13', '11.00', '3'),
                       ('52BG9A', '05/11/2026', '17:05:00', 'SAYULA REMOTA', 'SAYULA REMOTA 14', '57.00', '4'),
                       ('52BG9A', '05/11/2026', '18:05:00', 'SAN MARCOS II', 'SAN MARCOS II 3', '316.00', '5'),
                       ('52BG9A', '07/11/2026', '03:43:00', 'SAYULA', 'SAYULA 1', '57.00', '6')))
        self.assertEqual(self.ligadas(m), ['LEON', 'OCOTLAN', 'SAN MARCOS II', 'SAYULA REMOTA', 'SAYULA REMOTA'])
        self.assertEqual(self.ligadas(sig), ['SAYULA'])

    def test_fletes_locales_no_se_ligan_y_colima_sale_por_manzanillo(self):
        local = self.maniobra(origen='LAZARO C', destino='BODEGA RS', tipo_servicio='carga_suelta',
                              fecha_pis=date(2026, 11, 10))
        mismo = self.maniobra(origen='LAZARO CARDENAS', destino='LAZARO CARDENAS', tipo_servicio='carga_suelta',
                              fecha_pis=date(2026, 11, 10), folio='A-2')
        real = self.maniobra(origen='LAZARO C', destino='CD HIDALGO', tipo_servicio='carga_suelta',
                             fecha_pis=date(2026, 11, 10), folio='A-3')
        colima = self.maniobra(origen='COLIMA', destino='GUADALAJARA', tipo_servicio='carga_suelta',
                               fecha_pis=date(2026, 11, 20), folio='A-4')
        self.subir(csv(('52BG9A', '10/11/2026', '23:47:40', 'FELICIANO VIAPASS', 'CARDENAS-FELICIANO', '511.00', '1'),
                       ('52BG9A', '20/11/2026', '08:34:00', 'SAN MARCOS II', 'SAN MARCOS II 1', '316.00', '2')))
        self.assertEqual((self.ligadas(local), self.ligadas(mismo)), ([], []))
        self.assertEqual(self.ligadas(real), ['FELICIANO VIAPASS'])
        self.assertEqual(self.ligadas(colima), ['SAN MARCOS II'])

    def test_sin_salida_cobrada_empieza_tras_la_pausa_sin_robar_la_del_otro_puerto(self):
        # Lazaro sin FELICIANO ni LAS CANAS: empieza en STA CASILDA. El de
        # Manzanillo no cobro nada: no se queda la salida de Lazaro ni lo de despues.
        sin_feliciano = self.maniobra(origen='LAZARO C', destino='DURANGO', tipo_servicio='carga_suelta',
                                      fecha_pis=date(2026, 7, 17))
        manz = self.maniobra(origen='MANZANILLO', destino='QUERETARO', tipo_servicio='carga_suelta',
                             fecha_pis=date(2026, 8, 25), folio='A-2')
        lazaro = self.maniobra(origen='LAZARO C', destino='DURANGO', tipo_servicio='carga_suelta',
                               fecha_pis=date(2026, 8, 27), folio='A-3')
        self.subir(csv(('52BG9A', '17/07/2026', '15:51:00', 'STA CASILDA VIAPAS', 'CAJONES-4 CAMINOS', '182.00', '1'),
                       ('52BG9A', '27/08/2026', '16:02:00', 'FELICIANO VIAPASS', 'CARDENAS-FELICIANO', '511.00', '2'),
                       ('52BG9A', '28/08/2026', '18:19:00', 'M. CH. FRESNILLO', 'M. CH. FRESNILLO 6', '109.00', '3')))
        self.assertEqual(self.ligadas(sin_feliciano), ['STA CASILDA VIAPAS'])
        self.assertEqual(self.ligadas(manz), [])
        self.assertEqual(self.ligadas(lazaro), ['FELICIANO VIAPASS', 'M. CH. FRESNILLO'])

    def test_el_respaldo_no_toma_el_regreso_de_un_viaje_en_ruta(self):
        # Sale de Lazaro el 18/02 sin maniobra; el de Manzanillo del 19 no cobro
        # salida y la pausa en Arriaga es a media ruta: no es suya.
        manz = self.maniobra(origen='MANZANILLO', destino='NUEVO REFUGIO', tipo_servicio='sencillo',
                             fecha_pis=date(2026, 2, 19))
        self.subir(csv(('52BG9A', '18/02/2026', '10:54:00', 'FELICIANO VIAPASS', 'CARDENAS-FELICIANO', '511.00', '1'),
                       ('52BG9A', '19/02/2026', '14:04:00', 'ARRIAGA VIAP', 'ARRIAGA VIAP 2', '100.00', '2'),
                       ('52BG9A', '20/02/2026', '14:51:00', 'ARRIAGA VIAP', 'ARRIAGA 4B', '100.00', '3')))
        self.assertEqual(self.ligadas(manz), [])

    def test_inicio_nunca_antes_del_dia_ni_despues_de_tres_dias(self):
        m = self.maniobra(origen='MANZANILLO', destino='SILAO', tipo_servicio='full',
                          ruta_inicio=datetime(2026, 11, 5, 18, 0, tzinfo=timezone.utc))  # UTC: 12:00 del 5 en Mexico
        self.subir(csv(('52BG9A', '04/11/2026', '20:00:00', 'ARMERIA VIAPASS', 'MANZANILLO-ARMERIA', '100.00', '1'),
                       ('52BG9A', '04/11/2026', '23:00:00', 'ARMERIA VIAPASS', 'ARMERIA-MANZANILLO', '100.00', '2')))
        self.assertEqual(self.ligadas(m), [])
        self.subir(csv(('52BG9A', '08/11/2026', '23:00:00', 'ARMERIA VIAPASS', 'MANZANILLO-ARMERIA', '100.00', '3'),
                       ('52BG9A', '09/11/2026', '10:00:00', 'SAYULA REMOTA', 'SAYULA 1', '57.00', '4'),
                       ('52BG9A', '10/11/2026', '10:00:00', 'ARMERIA VIAPASS', 'ARMERIA-MANZANILLO', '100.00', '5')))
        self.assertEqual(len(self.ligadas(m)), 3)

    def test_fuera_de_los_tres_dias_no_se_liga(self):
        m = self.maniobra(origen='MANZANILLO', destino='SILAO', tipo_servicio='carga_suelta',
                          fecha_pis=date(2026, 11, 5))
        self.subir(csv(('52BG9A', '09/11/2026', '00:30:00', 'ARMERIA VIAPASS', 'MANZANILLO-ARMERIA', '100.00', '1')))
        self.assertEqual(self.ligadas(m), [])

    def test_en_ruta_suma_lo_que_hay_y_la_siguiente_carga_completa(self):
        m = self.maniobra(origen='MANZANILLO', destino='SILAO', tipo_servicio='sencillo', fecha_pis=date(2026, 11, 5))
        self.subir(csv(('52BG9A', '05/11/2026', '08:00:00', 'SAN MARCOS II', 'SAN MARCOS II 1', '316.00', '1'),
                       ('52BG9A', '05/11/2026', '12:00:00', 'LEON', 'LEON 2', '339.00', '2')))
        self.assertEqual(Gasto.objects.get(maniobra=m).gasto_tag, Decimal('655.00'))
        self.subir(csv(('52BG9A', '07/11/2026', '08:00:00', 'SAN MARCOS II', 'SAN MARCOS II 2', '316.00', '3'),
                       ('52BG9A', '08/11/2026', '08:00:00', 'LEON', 'LEON 2', '339.00', '4')))
        self.assertEqual(Gasto.objects.get(maniobra=m).gasto_tag, Decimal('1310.00'))

    def test_full_repartido_liga_cada_unidad_con_su_folio(self):
        m = self.maniobra(origen='MANZANILLO', destino='SILAO', tipo_servicio='full', fecha_pis=date(2026, 11, 5),
                          unidad_2='88BK5H', folio_2='N-2')
        self.subir(csv(('52BG9A', '05/11/2026', '08:00:00', 'ARMERIA VIAPASS', 'MANZANILLO-ARMERIA', '100.00', '1'),
                       ('88BK5H', '05/11/2026', '09:00:00', 'ARMERIA VIAPASS', 'MANZANILLO-ARMERIA', '100.00', '2')))
        self.assertEqual(dict(CasetaTag.objects.values_list('unidad', 'folio')), {'52BG9A': 'A-1', '88BK5H': 'N-2'})
        self.assertEqual(Gasto.objects.get(maniobra=m).gasto_tag, Decimal('200.00'))

    def test_sin_tipo_de_servicio_no_se_liga(self):
        self.maniobra(origen='MANZANILLO', destino='SILAO', fecha_pis=date(2026, 11, 5))
        self.subir(csv(('52BG9A', '05/11/2026', '08:00:00', 'SAN MARCOS II', 'SAN MARCOS II 1', '316.00', '1')))
        self.assertFalse(CasetaTag.objects.filter(maniobra__isnull=False).exists())


class PermisosTests(Base):
    def test_gasto_tag_no_se_captura_a_mano_y_borrar_es_de_admin(self):
        m = self.maniobra(origen='MANZANILLO', destino='SILAO', tipo_servicio='sencillo', fecha_pis=date(2026, 11, 5))
        self.subir(csv(('52BG9A', '05/11/2026', '08:00:00', 'SAN MARCOS II', 'SAN MARCOS II 1', '316.00', '1')))
        gasto = Gasto.objects.get(maniobra=m)
        self.cliente.patch(f'/api/gastos/{gasto.pk}/', {'gasto_tag': '1'}, format='json')
        self.assertEqual(Gasto.objects.get(pk=gasto.pk).gasto_tag, Decimal('316.00'))
        caseta = CasetaTag.objects.get()
        self.assertEqual(self.cliente.delete(f'{URL}{caseta.pk}/').status_code, 403)
        self.assertEqual(self.admin.delete(f'{URL}{caseta.pk}/').status_code, 204)
        self.assertIsNone(Gasto.objects.get(pk=gasto.pk).gasto_tag)


class DashboardsTests(Base):
    """Ningun peso se pierde ni se cuenta dos veces (usuario, 2026-11-26)."""

    def test_ligada_con_gasto_por_gasto_tag_sin_gasto_al_costo_y_sin_viaje_por_mes(self):
        from api.dashboards import casetas_sin_viaje, costos_de, costos_por_concepto
        con_gasto = self.maniobra(origen='MANZANILLO', destino='SILAO', tipo_servicio='sencillo',
                                  fecha_pis=date(2026, 11, 5))
        sin_gasto = Maniobra.objects.create(unidad='88BK5H', folio='B-1', origen='MANZANILLO', destino='SILAO',
                                            tipo_servicio='sencillo', fecha_pis=date(2026, 11, 5))
        self.subir(csv(('52BG9A', '05/11/2026', '08:00:00', 'SAN MARCOS II', 'SAN MARCOS II 1', '316.00', '1'),
                       ('88BK5H', '05/11/2026', '08:00:00', 'SAN MARCOS II', 'SAN MARCOS II 1', '200.00', '2'),
                       ('52BG9A', '07/11/2026', '08:00:00', 'SAN MARCOS II', 'SAN MARCOS II 2', '316.00', '4'),
                       # Sin viaje (antes de la salida): el 31/10 a las 20:00 en Mexico ya es noviembre en UTC.
                       ('52BG9A', '31/10/2026', '20:00:00', 'DOVALI', 'DOVALI 4', '40.00', '3')))
        costos = costos_de([con_gasto, sin_gasto])
        self.assertEqual(costos, {con_gasto.pk: Decimal('632.00'), sin_gasto.pk: Decimal('200.00')})
        self.assertEqual(costos_por_concepto([sin_gasto])[sin_gasto.pk]['casetas'], Decimal('200.00'))
        self.assertEqual(dict(casetas_sin_viaje(date(2026, 10, 1), date(2026, 11, 30))),
                         {'2026-10': Decimal('40.00')})
        self.assertEqual(dict(casetas_sin_viaje(date(2026, 10, 1), date(2026, 11, 30), '88BK5H')), {})
