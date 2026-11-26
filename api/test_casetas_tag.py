"""Gastos TAG (usuario, 2026-11-26): cargar el CSV del TAG y ligar cada caseta
al viaje que le toca. Las reglas estan en el docstring de api/casetas_tag.py.

Lo que rompe en silencio:
  · Subir dos veces el mismo archivo duplica el gasto (Consecar, o todo lo
    demas cuando Consecar viene en 0).
  · Una caseta de antes del dia de la maniobra abre el viaje equivocado.
  · Carga suelta puede acabar en el OTRO puerto; sencillo y full, no.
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
        # Consecar 0: el repetido se reconoce por placas, fecha, hora, caseta e importe.
        self.assertEqual(self.subir(archivo)['nuevas'], 0)
        self.assertEqual(CasetaTag.objects.count(), 2)


class LigadoTests(Base):
    def test_lazaro_carga_suelta_acaba_en_san_marcos_y_vuelca_al_gasto(self):
        # El caso del CSV de ejemplo: sale de Cardenas y regresa por Manzanillo.
        m = self.maniobra(origen='LAZARO C', destino='CD HIDALGO', tipo_servicio='carga_suelta',
                          fecha_pis=date(2026, 11, 10))
        self.subir(csv(('52BG9A', '09/11/2026', '10:00:00', 'LA PIEDAD', 'LA PIEDAD 3', '23.00', '1'),
                       ('52BG9A', '10/11/2026', '23:47:40', 'FELICIANO VIAPASS', 'CARDENAS-FELICIANO', '511.00', '2'),
                       ('52BG9A', '11/11/2026', '01:00:03', 'LAS CAÑAS VIAPASS', 'CARDENAS-ITALIA', '342.00', '3'),
                       ('52BG9A', '19/11/2026', '05:16:41', 'SAN MARCOS II', 'SAN MARCOS II 3', '316.00', '4'),
                       ('52BG9A', '20/11/2026', '09:00:00', 'DOVALI', 'DOVALI 4', '40.00', '5')))
        self.assertEqual(self.ligadas(m), ['FELICIANO VIAPASS', 'LAS CAÑAS VIAPASS', 'SAN MARCOS II'])
        self.assertEqual(Gasto.objects.get(maniobra=m).gasto_tag, Decimal('1169.00'))
        self.assertEqual(CasetaTag.objects.filter(maniobra__isnull=True).count(), 2)

    def test_un_cruce_de_san_marcos_no_cierra_un_viaje_y_abre_otro(self):
        # Llega a Manzanillo el 19 (cierra el de Lazaro); el de Manzanillo del 18
        # necesita OTRO cruce para salir, y aqui no lo hay: queda sin ligar.
        lazaro = self.maniobra(origen='LAZARO C', destino='CD HIDALGO', tipo_servicio='carga_suelta',
                               fecha_pis=date(2026, 11, 10))
        manz = self.maniobra(origen='MANZANILLO', destino='QUERETARO', tipo_servicio='carga_suelta',
                             fecha_pis=date(2026, 11, 18), folio='F-2')
        self.subir(csv(('52BG9A', '10/11/2026', '23:47:40', 'FELICIANO VIAPASS', 'CARDENAS-FELICIANO', '511.00', '2'),
                       ('52BG9A', '19/11/2026', '05:16:41', 'SAN MARCOS II', 'SAN MARCOS II 3', '316.00', '4'),
                       ('52BG9A', '19/11/2026', '22:16:34', 'LA PIEDAD', 'LA PIEDAD 3', '23.00', '5')))
        self.assertEqual(self.ligadas(lazaro), ['FELICIANO VIAPASS', 'SAN MARCOS II'])
        self.assertEqual(self.ligadas(manz), [])

    def test_redondo_no_acaba_en_el_otro_puerto(self):
        # Sencillo desde Lazaro: San Marcos II no lo cierra, sigue abierto.
        m = self.maniobra(origen='LAZARO CARDENAS', destino='DURANGO', tipo_servicio='sencillo',
                          fecha_pis=date(2026, 11, 10))
        self.subir(csv(('52BG9A', '10/11/2026', '23:47:40', 'FELICIANO VIAPASS', 'CARDENAS+FELICIANO', '511.00', '2'),
                       ('52BG9A', '19/11/2026', '05:16:41', 'SAN MARCOS II', 'SAN MARCOS II 3', '316.00', '4'),
                       ('52BG9A', '21/11/2026', '05:00:00', 'FELICIANO VIAPASS', 'FELICIANO+CARDENAS', '511.00', '6'),
                       ('52BG9A', '22/11/2026', '05:00:00', 'DOVALI', 'DOVALI 4', '40.00', '7')))
        self.assertEqual(len(self.ligadas(m)), 3)

    def test_inicio_nunca_antes_del_dia_ni_despues_de_dos_dias(self):
        m = self.maniobra(origen='MANZANILLO', destino='SILAO', tipo_servicio='full',
                          ruta_inicio=datetime(2026, 11, 5, 18, 0, tzinfo=timezone.utc))  # UTC: 12:00 del 5 en Mexico
        self.subir(csv(('52BG9A', '04/11/2026', '20:00:00', 'ARMERIA VIAPASS', 'MANZANILLO-ARMERIA', '100.00', '1'),
                       ('52BG9A', '04/11/2026', '23:00:00', 'ARMERIA VIAPASS', 'ARMERIA-MANZANILLO', '100.00', '2')))
        self.assertEqual(self.ligadas(m), [])
        self.subir(csv(('52BG9A', '07/11/2026', '23:00:00', 'ARMERIA VIAPASS', 'MANZANILLO-ARMERIA', '100.00', '3'),
                       ('52BG9A', '08/11/2026', '10:00:00', 'SAYULA REMOTA', 'SAYULA 1', '57.00', '4'),
                       ('52BG9A', '09/11/2026', '10:00:00', 'ARMERIA VIAPASS', 'ARMERIA-MANZANILLO', '100.00', '5')))
        self.assertEqual(len(self.ligadas(m)), 3)

    def test_fuera_de_los_dos_dias_no_se_liga(self):
        m = self.maniobra(origen='MANZANILLO', destino='SILAO', tipo_servicio='full', fecha_pis=date(2026, 11, 5))
        self.subir(csv(('52BG9A', '08/11/2026', '00:30:00', 'ARMERIA VIAPASS', 'MANZANILLO-ARMERIA', '100.00', '1')))
        self.assertEqual(self.ligadas(m), [])

    def test_en_ruta_suma_lo_que_hay_y_la_siguiente_carga_completa(self):
        m = self.maniobra(origen='MANZANILLO', destino='SILAO', tipo_servicio='sencillo', fecha_pis=date(2026, 11, 5))
        self.subir(csv(('52BG9A', '05/11/2026', '08:00:00', 'SAN MARCOS II', 'SAN MARCOS II 1', '316.00', '1'),
                       ('52BG9A', '05/11/2026', '12:00:00', 'LEON', 'LEON 2', '339.00', '2')))
        self.assertEqual(Gasto.objects.get(maniobra=m).gasto_tag, Decimal('655.00'))
        self.subir(csv(('52BG9A', '07/11/2026', '08:00:00', 'SAN MARCOS II', 'SAN MARCOS II 2', '316.00', '3'),
                       ('52BG9A', '08/11/2026', '08:00:00', 'LEON', 'LEON 2', '339.00', '4')))
        self.assertEqual(Gasto.objects.get(maniobra=m).gasto_tag, Decimal('971.00'))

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
                       # Sin viaje: el 30/11 a las 20:00 en Mexico ya es diciembre en UTC.
                       ('52BG9A', '30/11/2026', '20:00:00', 'DOVALI', 'DOVALI 4', '40.00', '3')))
        costos = costos_de([con_gasto, sin_gasto])
        self.assertEqual(costos, {con_gasto.pk: Decimal('632.00'), sin_gasto.pk: Decimal('200.00')})
        self.assertEqual(costos_por_concepto([sin_gasto])[sin_gasto.pk]['casetas'], Decimal('200.00'))
        self.assertEqual(dict(casetas_sin_viaje(date(2026, 11, 1), date(2026, 12, 31))),
                         {'2026-11': Decimal('40.00')})
        self.assertEqual(dict(casetas_sin_viaje(date(2026, 11, 1), date(2026, 11, 30), '88BK5H')), {})
