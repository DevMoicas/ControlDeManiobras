"""La BITÁCORA (api/bitacora.py): el trigger apunta quién cambió qué, sin
secretos ni binarios, no deja editarla, y solo staff la consulta.

Los triggers los pone post_migrate también en la base de test, así que aquí se
prueba el mecanismo real. Uso: Manage.py test api.test_bitacora --settings=config.settings_test
"""
from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction
from django.test import RequestFactory, TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from api.bitacora import describir, marcar_usuario
from api.middleware import RoleRoutingMiddleware
from api.models import Bitacora, Factura, FotoRegistro


class BitacoraTests(TestCase):
    databases = {'default', 'standard'}

    def setUp(self):
        self.admin = get_user_model().objects.create_user('shellmtz', password='x', is_staff=True)
        marcar_usuario('standard', self.admin.id)

    def ultima(self, tabla):
        return Bitacora.objects.filter(tabla=tabla).first()

    def test_cancelar_una_factura_deja_quien_y_que(self):
        f = Factura.objects.create(serie='S', folio='1665', uuid='u-1665')
        alta = self.ultima('api_factura')
        self.assertEqual((alta.accion, alta.usuario, alta.registro), ('INSERT', 'shellmtz', str(f.pk)))

        f.estado = 'cancelada'
        f.save(update_fields=['estado', 'updated_at'])
        d = describir(self.ultima('api_factura'))
        self.assertEqual((d['accion'], d['referencia']), ('Cambio', 'S 1665'))
        self.assertEqual([(c['antes'], c['despues']) for c in d['cambios']], [('activa', 'cancelada')])

    def test_tocar_solo_updated_at_no_se_apunta(self):
        f = Factura.objects.create(serie='S', folio='1')
        antes = Bitacora.objects.count()
        f.save()  # auto_now cambia updated_at y nada más
        self.assertEqual(Bitacora.objects.count(), antes)

    def test_no_copia_contrasenas_ni_fotos(self):
        alta = self.ultima('auth_user')
        self.assertEqual(alta.despues['username'], 'shellmtz')
        self.assertNotIn('password', alta.despues)
        FotoRegistro.objects.create(tipo='gasto', registro_id=1, foto_1=b'\x89PNG' * 100)
        self.assertNotIn('foto_1', self.ultima('api_fotoregistro').despues)

    def test_sin_peticion_queda_el_rol_de_la_base(self):
        marcar_usuario('standard', None)
        Factura.objects.create(serie='S', folio='2')
        self.assertTrue(self.ultima('api_factura').usuario.startswith('bd:'))

    def test_filtra_por_anio_y_da_los_anios(self):
        Factura.objects.create(serie='S', folio='7')
        anio = Bitacora.objects.first().fecha.year
        cliente = APIClient()
        cliente.force_authenticate(self.admin)
        self.assertEqual(cliente.get('/api/bitacora/opciones/').data, {'anios': [anio]})
        self.assertGreater(cliente.get('/api/bitacora/', {'anio': anio}).data['count'], 0)
        self.assertEqual(cliente.get('/api/bitacora/', {'anio': anio - 1}).data['count'], 0)

    def test_el_codigo_de_verificacion_no_se_apunta(self):
        from django_otp.plugins.otp_totp.models import TOTPDevice
        d = TOTPDevice.objects.create(user=self.admin, name='tel')
        d.last_t = 59894350
        d.save()
        self.assertIsNone(self.ultima('otp_totp_totpdevice'))

    def test_no_se_edita_ni_se_borra(self):
        Factura.objects.create(serie='S', folio='3')
        for intento in (lambda: Bitacora.objects.update(usuario='otro'), lambda: Bitacora.objects.all().delete()):
            with self.assertRaises(DatabaseError), transaction.atomic(using='standard'):
                intento()

    def test_solo_staff_la_consulta_y_busca_en_la_fila_entera(self):
        f = Factura.objects.create(serie='S', folio='1665')
        f.estado = 'cancelada'
        f.save(update_fields=['estado'])
        cliente = APIClient()
        cliente.force_authenticate(get_user_model().objects.create_user('comercial', password='x'))
        self.assertEqual(cliente.get('/api/bitacora/').status_code, 403)

        cliente.force_authenticate(self.admin)
        r = cliente.get('/api/bitacora/', {'search': 'S 1665'})
        self.assertEqual(r.status_code, 200)
        # La cancelación solo cambia `estado` y aun así sale: se busca en la fila entera.
        self.assertEqual([x['accion'] for x in r.data['results']], ['Cambio', 'Alta'])

    def test_muestra_el_nombre_y_busca_por_el(self):
        self.admin.first_name, self.admin.last_name = 'Diana Shell', 'Martinez'
        self.admin.save(update_fields=['first_name', 'last_name'])
        Factura.objects.create(serie='S', folio='1666')
        cliente = APIClient()
        cliente.force_authenticate(self.admin)
        r = cliente.get('/api/bitacora/', {'search': 'Diana 1666'})
        self.assertEqual([x['usuario'] for x in r.data['results']], ['Diana Shell Martinez'])

    def test_el_middleware_pone_al_usuario_del_token_y_lo_quita_sin_token(self):
        visto = []

        def vista(request):
            from django.db import connections
            with connections['standard'].cursor() as c:
                c.execute("SELECT current_setting('app.usuario', true)")
                visto.append(c.fetchone()[0])
            return None

        mw, rf = RoleRoutingMiddleware(vista), RequestFactory()
        token = str(RefreshToken.for_user(self.admin).access_token)
        mw(rf.get('/api/maniobras/', HTTP_AUTHORIZATION=f'Bearer {token}'))
        mw(rf.post('/api/token/'))  # login: sin token, no hereda al anterior
        self.assertEqual(visto, ['shellmtz', ''])
