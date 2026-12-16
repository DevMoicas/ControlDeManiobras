import { useState, useCallback, useEffect, useRef } from 'react';
import { Routes, Route, useLocation } from 'react-router-dom';
import './App.css';
import { useAuthContext } from './context/AuthContext';
import { useInactivityTimer } from './hooks/useInactivityTimer';
import InactivityModal from './components/InactivityModal/InactivityModal';
import { useSalida } from './components/Salida/Salida';
import logoFraba from './pages/Logo Fraba.png';
import ProtectedRoute from './components/ProtectedRoute/ProtectedRoute';
import { apiClient } from './api/apiClient';
import CatalogosPage from './pages/CatalogosPage';
import DocumentosViajePage from './pages/DocumentosViajePage';
import ManiobrasPage from './pages/ManiobrasPage';
import HistorialEmpleadosPage from './pages/HistorialEmpleadosPage';
import GastosPage from "./pages/GastosPage";
import AdministracionGastos from './pages/AdministracionGastos';
import VaciosPage from './pages/VaciosPage';
import AdminVaciosPage from './pages/AdminVaciosPage';
import PerfilPage from './pages/PerfilPage';
import MovimientosLocalesPage from './pages/MovimientosLocalesPage';
import FoliosPage from './pages/FoliosPage';
import FinanzasPage, { CuentasPorCobrarPage } from './pages/FinanzasPage';
import FacturacionPage from './pages/FacturacionPage';
import CuentasPorPagarPage from './pages/CuentasPorPagarPage';
import GastosFinancierosPage from './pages/GastosFinancierosPage';
import TableroFinanzasPage from './pages/TableroFinanzasPage';
import EstadosCuentaPage from './pages/EstadosCuentaPage';
import CompensacionPage from './pages/CompensacionPage';
import HistorialPagosPage from './pages/HistorialPagosPage';
import BitacoraPage from './pages/BitacoraPage';
import CostosExtraPage from './pages/CostosExtraPage';
import NominaPage from './pages/NominaPage';
import PendientesPage from './pages/PendientesPage';
import TorreControlPage from './pages/TorreControlPage';
import ReporteViajePage from './pages/ReporteViajePage';
import MantenimientoPage, { GastosMantenimientoPage } from './pages/MantenimientoPage';
import MantenimientoPreventivoPage from './pages/MantenimientoPreventivoPage';
import AvisoPreventivo from './components/MantenimientoPreventivo/AvisoPreventivo';
import { COLORES, useMantenimientoPreventivo } from './components/MantenimientoPreventivo/estados';
import GastosTagPage from './pages/GastosTagPage';
import { useAlertasVencimiento } from './hooks/useAlertasVencimiento';
import AlertaVencimiento from './components/AlertaVencimiento/AlertaVencimiento';
import Seguimientos from './components/Seguimientos/Seguimientos';
import BarraLateral from './components/BarraLateral/BarraLateral';
import InicioEscena from './components/InicioEscena/InicioEscena';
// Los últimos: a igual especificidad, los temas ganan por orden.
import './temaOpcion1.css';
import './temaOpcion2.css';
// Hora en tiempo real bajo la fecha del inicio. Componente aparte para que el
// tic de cada segundo no vuelva a pintar la escena entera.
function Reloj() {
  const [ahora, setAhora] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setAhora(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  return (
    <time className="inicio-hora" dateTime={ahora.toISOString()}>
      {ahora.toLocaleTimeString('es-MX', { hour: 'numeric', minute: '2-digit', second: '2-digit' })}
    </time>
  );
}

// Inicio: solo el logo, los seguimientos y los avisos (usuario, 2026-11-19); la
// navegación entera vive en la barra lateral. Tres bloques separados:
// seguimientos | logo con la escena del patio | avisos (App.css, "INICIO").
function Home() {
  const { user } = useAuthContext();
  const { alertas, error: errorAlertas } = useAlertasVencimiento();
  // Avisos de mantenimiento preventivo: ocultos hasta pulsar su botón, que cambia
  // la vista del mismo panel (usuario, 2026-12-16).
  const { unidades, error: errorUnidades } = useMantenimientoPreventivo();
  const [verUnidades, setVerUnidades] = useState(false);
  const porAtender = (unidades ?? []).filter((u) => COLORES.includes(u.estado));
  // Hora local del equipo del usuario (su zona horaria). Se refresca cada
  // minuto para que el saludo y la fecha cambien solos si el inicio se queda
  // abierto al pasar de mañana a tarde o a otro día.
  const [ahora, setAhora] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setAhora(new Date()), 60_000);
    return () => clearInterval(id);
  }, []);
  const hora = ahora.getHours();
  const saludo = hora < 12 ? 'Buenos días' : hora < 20 ? 'Buenas tardes' : 'Buenas noches';
  const fecha = ahora.toLocaleDateString('es-MX', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });

  return (
    <div className="home-page inicio">
      <main className="inicio-main">
        <div className="inicio-bloque inicio-bloque--seg">
          <Seguimientos />
        </div>

        <section className="inicio-bloque inicio-hero">
          <img src={logoFraba} alt="Logo Fraba" className="inicio-logo" />
          <h1 className="inicio-saludo">
            {/* El First Name registrado, nunca el usuario de acceso; sin nombre
                registrado (o con una sesión de antes de este cambio) solo
                el saludo. */}
            {saludo}{user?.first_name?.trim() ? `, ${user.first_name.trim()}` : ''}
          </h1>
          <p className="inicio-fecha">{fecha}</p>
          <Reloj />
          <InicioEscena ahora={ahora} />
        </section>

        {/* Alertas de vencimiento — visibles para cualquier usuario con sesión.
            Si la consulta falla se avisa, en vez de dejar el hueco vacío: una
            alerta que no llega no puede parecerse a que no haya ninguna. */}
        <section className="inicio-bloque inicio-avisos" aria-labelledby="inicio-avisos-titulo">
          <div className="seg-header inicio-avisos-cabecera">
            <h2 id="inicio-avisos-titulo">{verUnidades ? 'Mantenimientos unidades' : 'Avisos'}</h2>
            <button type="button" onClick={() => setVerUnidades((v) => !v)}>
              {verUnidades ? 'Ver avisos' : 'Mantenimientos unidades'}
              {!verUnidades && porAtender.length > 0 && <span className="mp-cuenta">{porAtender.length}</span>}
            </button>
          </div>
          <div className="home-alertas-container inicio-alertas">
            {verUnidades ? (
              errorUnidades ? (
                <div className="av-card av-card--fallo" role="alert">
                  <p className="av-mensaje">No se pudieron cargar los mantenimientos. Recarga la página.</p>
                </div>
              ) : porAtender.length > 0 ? (
                porAtender.map((u) => <AvisoPreventivo key={u.id} unidad={u} />)
              ) : (
                <p className="inicio-sin-avisos">
                  {unidades === null ? 'Cargando…' : 'Ninguna unidad ha llegado a su límite de kilometraje.'}
                </p>
              )
            ) : errorAlertas ? (
              <div className="av-card av-card--fallo" role="alert">
                <p className="av-mensaje">
                  No se pudieron cargar las alertas de vencimiento.
                  Recarga la página; si sigue igual, vuelve a iniciar sesión.
                </p>
              </div>
            ) : alertas.length > 0 ? (
              alertas.map((alerta, index) => (
                <AlertaVencimiento key={`${alerta.tipo}-${index}`} alerta={alerta} />
              ))
            ) : (
              <p className="inicio-sin-avisos">Sin vencimientos próximos.</p>
            )}
          </div>
        </section>
      </main>
    </div>
  );
}

function AppRoutes() {
  const location = useLocation();
  const salir = useSalida();
  const { user, isAdmin } = useAuthContext();

  // Folios solo para admin con cargo Sistemas (usuario, 2026-10-14); Finanzas
  // para admin y cargos de Finanzas. Lo decide el backend: hasta que conteste
  // no salen ni en la barra lateral ni en las tarjetas del inicio.
  const [verFolios, setVerFolios] = useState(false);
  const [verFinanzas, setVerFinanzas] = useState(false);
  useEffect(() => {
    apiClient.get('/folios/acceso/')
      .then((a) => setVerFolios(Boolean(a?.ver)))
      .catch(() => setVerFolios(false));
    apiClient.get('/facturas/acceso/')
      .then((a) => setVerFinanzas(Boolean(a?.ver)))
      .catch(() => setVerFinanzas(false));
  }, []);

  // Diseño opcional 1 (temaOpcion1.css) en todas las páginas, Maniobras
  // incluida (usuario, 2026-11-19). El Diseño opcional 2 (temaOpcion2.css)
  // queda guardado sin aplicarse: para volver a compararlo en Maniobras, poner
  // aquí 'tema-opcion2' para esa ruta. Va en <body> y no en la raíz de este
  // árbol: alertas y desplegables se pintan por portal en body. Al salir
  // (login) se quita: el login conserva su propio diseño.
  const temaActivo = 'tema-opcion1';
  useEffect(() => {
    document.body.classList.add(temaActivo);
    return () => document.body.classList.remove(temaActivo);
  }, [temaActivo]);

  // Al cambiar de página, volver arriba. React Router NO reposiciona el scroll:
  // se conserva el de la página anterior, así que entrar a una página desde una
  // ya scrolleada la abría por la mitad. <ScrollRestoration/> no sirve aquí,
  // solo existe en los data routers y esta app usa <BrowserRouter>.
  // El scroller es la ventana — las páginas leen window.scrollY para su scroll
  // infinito—, por eso se mueve window y no un contenedor.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [location.pathname]);

  // Entrada de cada página (usuario, 2026-12-03). Sin salida: la página vieja se
  // va al instante y no retrasa la navegación. Visible a propósito (la primera
  // versión, 8 px en 220 ms, el usuario no la notaba): sube 24 px y el fundido
  // va algo detrás del movimiento para que el deslizamiento se lea. WAAPI sobre
  // el contenedor y no `key`: no se vuelve a montar nada. Sin fill: al terminar
  // no queda transform que afecte a los position: fixed/sticky de dentro.
  // Movimiento reducido: solo fundido.
  const paginaRef = useRef(null);
  useEffect(() => {
    const el = paginaRef.current;
    if (!el?.animate) return;
    const reducir = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    el.animate(
      reducir
        ? [{ opacity: 0 }, { opacity: 1 }]
        : [
            { opacity: 0, transform: 'translateY(24px)' },
            { opacity: 1, offset: 0.55 },
            { opacity: 1, transform: 'translateY(0)' },
          ],
      { duration: reducir ? 250 : 380, easing: 'cubic-bezier(0.23, 1, 0.32, 1)' },
    );
  }, [location.pathname]);

  // ── Aviso de inactividad ────────────────────────────────────────────────────
  const [showWarnModal, setShowWarnModal] = useState(false);

  // A los 20 min la sesión se cierra de verdad: logout (que invalida el refresh
  // en el servidor) y salida al login, que muestra el aviso. Antes solo se
  // pintaba un modal y los tokens seguían vivos hasta que alguien pulsara
  // Aceptar: si el usuario se marchaba, la pantalla decía "expirada" pero la
  // sesión no lo estaba. No se espera al logout para no dejar al usuario dentro
  // si la red va lenta; limpia los tokens igual, falle o no la petición.
  // salir() hace ese mismo logout + navegación, con el telón de cierre de
  // sesión (components/Salida). En una pestaña de fondo lo hace al instante.
  const handleExpire = useCallback(() => {
    setShowWarnModal(false);
    salir('inactividad', { sesionCaducada: true });
  }, [salir]);

  // Timer activo solo con sesión iniciada
  const { confirmarAviso } = useInactivityTimer({
    enabled: !!user,
    onWarn: setShowWarnModal,
    onExpire: handleExpire,
  });

  // Aceptar del aviso (10 min): cierra el modal y devuelve el mando a la
  // actividad. NO reinicia el contador por sí solo — eso lo hará la primera
  // interacción que llegue después. Si el usuario acepta y se marcha, expira.
  const handleWarnAceptar = useCallback(() => {
    setShowWarnModal(false);
    confirmarAviso();
  }, [confirmarAviso]);

  return (
    <div className="app-shell">
      <BarraLateral verFolios={verFolios} verFinanzas={verFinanzas} isAdmin={isAdmin} />

      <div className="app-contenido">
      {/* Contenido principal — crece para llenar el espacio disponible */}
      <div ref={paginaRef} style={{ flex: 1, position: 'relative', paddingBottom: '40px' }}>

        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="maniobras" element={<ManiobrasPage title="MANIOBRAS" />} />
          {/* La ruta conserva "efectivo" para no romper enlaces guardados; en pantalla es Gastos de viaje. */}
          <Route path="gastos-efectivo" element={<GastosPage title="GASTOS DE VIAJE" />} />
          <Route path="gastos-tag" element={<GastosTagPage />} />
          <Route path="gastos-mantenimiento" element={<GastosMantenimientoPage />} />
          <Route path="mantenimiento" element={<MantenimientoPage />} />
          <Route path="mantenimiento-preventivo" element={<MantenimientoPreventivoPage />} />
          <Route path="vacios" element={<VaciosPage />} />
          <Route path="movimientos-locales" element={<MovimientosLocalesPage />} />
          <Route path="folios" element={<FoliosPage />} />
          <Route path="catalogos" element={<CatalogosPage />} />
          <Route path="documentos-viaje" element={<DocumentosViajePage />} />
          <Route path="pendientes" element={<PendientesPage />} />
          <Route path="torre-control" element={<TorreControlPage />} />
          <Route path="reportes-viaje" element={<ReporteViajePage />} />

          {/* Finanzas: hub con sus cuatro subpáginas. Solo Costos extra tiene
              contenido; las otras tres esperan a tenerlo. */}
          <Route path="finanzas" element={<FinanzasPage />} />
          <Route path="finanzas/costos-extra" element={<CostosExtraPage />} />
          {/* Nómina: sueldos, primas y finiquitos. Admin-only también en la API
              y en la base (ver la migración 0067), así que sin este candado un
              usuario normal solo vería la pantalla romperse con un 403. */}
          <Route
            path="finanzas/nomina"
            element={
              <ProtectedRoute requireAdmin>
                <NominaPage />
              </ProtectedRoute>
            }
          />
          <Route path="finanzas/cuentas-por-cobrar" element={<CuentasPorCobrarPage />} />
          <Route path="finanzas/cuentas-por-cobrar/facturacion" element={<FacturacionPage />} />
          <Route path="finanzas/cuentas-por-cobrar/estados-cuenta" element={<EstadosCuentaPage />} />
          <Route path="finanzas/cuentas-por-cobrar/compensacion" element={<CompensacionPage />} />
          <Route path="finanzas/cuentas-por-cobrar/historial-pagos" element={<HistorialPagosPage />} />
          <Route path="finanzas/cuentas-por-pagar" element={<CuentasPorPagarPage />} />
          <Route path="finanzas/gastos-financieros" element={<GastosFinancierosPage />} />
          <Route path="finanzas/dashboards" element={<TableroFinanzasPage />} />
          <Route path="perfil" element={<PerfilPage />} />


          {/* Ruta protegida — solo administradores */}
          <Route
            path="admin-no-eco"
            element={
              <ProtectedRoute requireAdmin>
                <HistorialEmpleadosPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="admin-gastos"
            element={
              <ProtectedRoute requireAdmin>
                <AdministracionGastos />
              </ProtectedRoute>
            }
          />
          {/* Bitácora: quién cambió qué. Solo staff, también en la API (403). */}
          <Route
            path="bitacora"
            element={
              <ProtectedRoute requireAdmin>
                <BitacoraPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="admin-vacios"
            element={
              <ProtectedRoute requireAdmin>
                <AdminVaciosPage />
              </ProtectedRoute>
            }
          />
        </Routes>
      </div>

      {/* Footer */}
      <footer
        style={{
          backgroundColor: '#1565C0',
          padding: '10px 0',
          textAlign: 'center',
          borderTop: '1px solid rgba(255,255,255,0.15)',
          flexShrink: 0
        }}
      >
        <span style={{ color: 'white', fontSize: '13px' }}>
          © 2026 FRABA Todos los derechos reservados
        </span>
      </footer>
      </div>

      {/* Modal de aviso de inactividad (10 min). El de expiración vive ahora en
          el login: a los 20 min ya no hay sesión que avisar desde aquí. */}
      {showWarnModal && (
        <InactivityModal tipo="warn" onAceptar={handleWarnAceptar} />
      )}

    </div>
  );
}

export default AppRoutes;