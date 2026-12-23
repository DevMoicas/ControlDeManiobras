from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView, TokenBlacklistView


from .bitacora import BitacoraViewSet
from .historial_empleados import HistorialEmpleadosView
from .inventario import InventarioViewSet
from .mantenimiento_preventivo import MantenimientoPreventivoView
from .casetas_tag import CasetaTagViewSet
from .dashboards import DashboardViewSet
from .facturacion import AbonoViewSet, FacturaExcelViewSet, FacturaViewSet, PagoViewSet
from .finanzas import (CapturaMensualViewSet, CuentaPorPagarViewSet, FinanzasCambiosView,
                       GastoFijoViewSet)
from .views import (
    TractoViewSet,
    TorreControlViewSet,
    TorreFolioViewSet,
    RemolqueViewSet,
    GastoMantenimientoViewSet,
    MantenimientoViewSet,
    ChoferViewSet,
    EmpleadoViewSet,
    ManiobraViewSet,
    GastoViewSet,
    VacioViewSet,
    PatioViewSet,
    ClienteViewSet,
    ClientePrincipalViewSet,
    OrigenViewSet,
    DestinoViewSet,
    FotoRegistroViewSet,
    DocumentoBitacoraSuenoView,
    DocumentoCtaPortView,
    DocumentoCtaPortTercerosView,
    DocumentoBitacoraGastosView,
    DocumentoReporteVaciosView,
    DocumentoEstadoCuentaView,
    CustomTokenObtainPairView,   # ← nueva, del mismo Views.py
    MovimientoLocalViewSet,
    AlertasVencimientoView,
    TransportistaViewSet,
    CargoViewSet,
    UnidadTerceroViewSet,
    OperadorTerceroViewSet,
    DispositivoConfianzaViewSet,
    FolioViewSet,
    CostoExtraViewSet,
    PendienteViewSet,
    ReporteViajeViewSet,
    NominaViewSet,
    VacacionDiaViewSet,
)
 
router = DefaultRouter()
router.register(r'tractos',   TractoViewSet,   basename='tractos')
router.register(r'remolques', RemolqueViewSet, basename='remolques')
# Antes que gastos-mantenimiento: si no, su detalle tomaria 'inventario' por un id.
router.register(r'gastos-mantenimiento/inventario', InventarioViewSet, basename='inventario')
router.register(r'gastos-mantenimiento', GastoMantenimientoViewSet, basename='gastos-mantenimiento')
router.register(r'mantenimientos', MantenimientoViewSet, basename='mantenimientos')
router.register(r'gastos-tag', CasetaTagViewSet, basename='gastos-tag')
router.register(r'choferes',  ChoferViewSet,   basename='choferes')
router.register(r'maniobras', ManiobraViewSet, basename='maniobras')
router.register(r'gastos', GastoViewSet, basename='gastos')
router.register(r'vacios', VacioViewSet, basename='vacios')
router.register(r'empleados', EmpleadoViewSet, basename='empleados')
router.register(r'patios', PatioViewSet, basename='patios')
router.register(r'clientes',  ClienteViewSet,  basename='clientes')
router.register(r'clientes-principales', ClientePrincipalViewSet, basename='clientes-principales')
router.register(r'origenes',  OrigenViewSet,   basename='origenes')
router.register(r'destinos',  DestinoViewSet,  basename='destinos')
router.register(r'fotos',     FotoRegistroViewSet, basename='fotos')
router.register(r'movimientos-locales', MovimientoLocalViewSet, basename='movimientos-locales')
router.register(r'transportistas', TransportistaViewSet, basename='transportistas')
router.register(r'cargos',         CargoViewSet,         basename='cargos')
router.register(r'unidades-terceros',  UnidadTerceroViewSet,   basename='unidades-terceros')
router.register(r'operadores-terceros', OperadorTerceroViewSet, basename='operadores-terceros')
router.register(r'dispositivos-confianza', DispositivoConfianzaViewSet, basename='dispositivos-confianza')
router.register(r'folios', FolioViewSet, basename='folios')
router.register(r'costos-extra', CostoExtraViewSet, basename='costos-extra')
router.register(r'nomina', NominaViewSet, basename='nomina')
router.register(r'vacaciones', VacacionDiaViewSet, basename='vacaciones')
router.register(r'pendientes', PendienteViewSet, basename='pendientes')
router.register(r'reportes-viaje', ReporteViajeViewSet, basename='reportes-viaje')
router.register(r'torre-control', TorreControlViewSet, basename='torre-control')
router.register(r'torre-folios', TorreFolioViewSet, basename='torre-folios')
router.register(r'facturas', FacturaViewSet, basename='facturas')
router.register(r'bitacora', BitacoraViewSet, basename='bitacora')
router.register(r'facturas-excel', FacturaExcelViewSet, basename='facturas-excel')
router.register(r'pagos', PagoViewSet, basename='pagos')
router.register(r'abonos', AbonoViewSet, basename='abonos')
router.register(r'cuentas-por-pagar', CuentaPorPagarViewSet, basename='cuentas-por-pagar')
router.register(r'gastos-fijos', GastoFijoViewSet, basename='gastos-fijos')
router.register(r'capturas-mensuales', CapturaMensualViewSet, basename='capturas-mensuales')
router.register(r'dashboards', DashboardViewSet, basename='dashboards')

urlpatterns = [
    path('', include(router.urls)),
    path('finanzas/cambios/', FinanzasCambiosView.as_view(), name='finanzas-cambios'),

    # Documentos de viaje (generan PDF vía LibreOffice)
    path('documentos/bitacora-sueno/', DocumentoBitacoraSuenoView.as_view(), name='bitacora-sueno'),
    path('documentos/cta-port/',       DocumentoCtaPortView.as_view(),       name='cta-port'),
    path('documentos/cta-port-terceros/', DocumentoCtaPortTercerosView.as_view(), name='cta-port-terceros'),
    path('documentos/bitacora-gastos/', DocumentoBitacoraGastosView.as_view(), name='bitacora-gastos'),
    # La lista de vacios pendientes de un coordinador. Es el unico documento
    # sin template: la hoja se arma en la vista porque la lista no tiene un
    # numero fijo de filas.
    path('documentos/reporte-vacios/', DocumentoReporteVaciosView.as_view(), name='reporte-vacios'),
    path('documentos/estado-cuenta/', DocumentoEstadoCuentaView.as_view(), name='estado-cuenta'),

    # Alertas de vencimiento (licencias / pólizas) para el Home
    path('historial-empleados/', HistorialEmpleadosView.as_view(), name='historial-empleados'),
    path('mantenimiento-preventivo/', MantenimientoPreventivoView.as_view(), name='mantenimiento-preventivo'),
    path('alertas-vencimiento/', AlertasVencimientoView.as_view(), name='alertas-vencimiento'),

    # Login → access + refresh token con role en el payload
    path('login/', CustomTokenObtainPairView.as_view(), name='login'),
 
    # Refresh → el frontend lo llama automáticamente cuando expira el access
    path('token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # Logout → invalida el refresh token en el servidor (blacklist)
    path('logout/', TokenBlacklistView.as_view(), name='logout'),
]
