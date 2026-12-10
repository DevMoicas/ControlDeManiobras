# Graph Report - .  (2026-12-10)

## Corpus Check
- 43 files · ~297,165 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 750 nodes · 1636 edges · 38 communities (36 shown, 2 thin omitted)
- Extraction: 100% EXTRACTED · 0% INFERRED · 0% AMBIGUOUS · INFERRED: 8 edges (avg confidence: 0.84)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- [[_COMMUNITY_apiClient|apiClient]]
- [[_COMMUNITY_ManiobrasPage.jsx|ManiobrasPage.jsx]]
- [[_COMMUNITY_CuentasPorPagarPage.jsx|CuentasPorPagarPage.jsx]]
- [[_COMMUNITY_App.jsx|App.jsx]]
- [[_COMMUNITY_GastosPage.jsx|GastosPage.jsx]]
- [[_COMMUNITY_Dashboards.jsx|Dashboards.jsx]]
- [[_COMMUNITY_dependencies|dependencies]]
- [[_COMMUNITY_useAlerta()|useAlerta()]]
- [[_COMMUNITY_VaciosPage.jsx|VaciosPage.jsx]]
- [[_COMMUNITY_CampoFecha.jsx|CampoFecha.jsx]]
- [[_COMMUNITY_overlayMotion|overlayMotion]]
- [[_COMMUNITY_ReporteViajePage.jsx|ReporteViajePage.jsx]]
- [[_COMMUNITY_TorreControlPage.jsx|TorreControlPage.jsx]]
- [[_COMMUNITY_Community 13|Community 13]]
- [[_COMMUNITY_useAuthContext()|useAuthContext()]]
- [[_COMMUNITY_EstadosCuentaPage.jsx|EstadosCuentaPage.jsx]]
- [[_COMMUNITY_NominaPage.jsx|NominaPage.jsx]]
- [[_COMMUNITY_useInactivityTimer.js|useInactivityTimer.js]]
- [[_COMMUNITY_Manifest.json|Manifest.json]]
- [[_COMMUNITY_FRABA Container Brand|FRABA Container Brand]]
- [[_COMMUNITY_React Logo (192px)|React Logo (192px)]]
- [[_COMMUNITY_React Logo (512px)|React Logo (512px)]]
- [[_COMMUNITY_BarraScrollTabla.jsx|BarraScrollTabla.jsx]]
- [[_COMMUNITY_SearchBar.jsx|SearchBar.jsx]]
- [[_COMMUNITY_ReportWebVitals.js|ReportWebVitals.js]]
- [[_COMMUNITY_postcss.config.js|postcss.config.js]]
- [[_COMMUNITY_Robots Crawl Policy (allow all)|Robots Crawl Policy (allow all)]]
- [[_COMMUNITY_tailwind.config.js|tailwind.config.js]]
- [[_COMMUNITY_vite.config.js|vite.config.js]]
- [[_COMMUNITY_Community 29|Community 29]]
- [[_COMMUNITY_Community 30|Community 30]]
- [[_COMMUNITY_Community 31|Community 31]]
- [[_COMMUNITY_Community 35|Community 35]]

## God Nodes (most connected - your core abstractions)
1. `apiClient` - 60 edges
2. `useConfirmacion()` - 41 edges
3. `useAlerta()` - 33 edges
4. `useAuthContext()` - 32 edges
5. `useDropdownNav()` - 31 edges
6. `useAutoRefresco()` - 18 edges
7. `overlayMotion` - 17 edges
8. `contentMotion` - 16 edges
9. `useConComparacion()` - 13 edges
10. `filtrarBusqueda()` - 10 edges

## Surprising Connections (you probably didn't know these)
- `dineroCorto()` --calls--> `corto()`  [INFERRED]
  src/components/Dashboards/Dashboards.jsx → src/pages/BitacoraPage.jsx
- `CompensacionPage()` --calls--> `numero()`  [INFERRED]
  src/pages/CompensacionPage.jsx → src/utils/reporteViaje.mjs
- `CalendarioVacaciones()` --calls--> `useAlerta()`  [EXTRACTED]
  src/components/CalendarioVacaciones/CalendarioVacaciones.jsx → src/components/Alertas/Alertas.jsx
- `EstadosCuentaPage()` --calls--> `useAlerta()`  [EXTRACTED]
  src/pages/EstadosCuentaPage.jsx → src/components/Alertas/Alertas.jsx
- `GastosFinancierosPage()` --calls--> `useAlerta()`  [EXTRACTED]
  src/pages/GastosFinancierosPage.jsx → src/components/Alertas/Alertas.jsx

## Import Cycles
- None detected.

## Communities (38 total, 2 thin omitted)

### Community 0 - "apiClient"
Cohesion: 0.06
Nodes (49): contentMotion, CURVA_CAJON, overlayMotion, apiClient, BitacoraGastosModal(), CAMPOS_IMPRESOS, ESTADO_INICIAL, BitacoraSuenoModal() (+41 more)

### Community 1 - "ManiobrasPage.jsx"
Cohesion: 0.06
Nodes (52): ALCANCES, BloqueTreemap(), COLOR, COLOR_TRAMO, COLORES_DONA, COMPOSICION, CONCEPTOS, CostosPorUnidad() (+44 more)

### Community 2 - "CuentasPorPagarPage.jsx"
Cohesion: 0.05
Nodes (35): useConfirmacion(), DocumentoCelda(), TIPOS_OK, INICIAL, medidas(), siguienteIntento(), aJpeg(), ALLOWED_TYPES (+27 more)

### Community 3 - "App.jsx"
Cohesion: 0.07
Nodes (30): AlertaContext, AlertasProvider(), DESENLACE, FAMILIA, useAlerta(), VIDA_MS, alertaMotion, BarraScrollTabla() (+22 more)

### Community 4 - "GastosPage.jsx"
Cohesion: 0.09
Nodes (34): abiertos, conValor(), FiltrosLista(), useReportesViaje(), ACCIONES, BitacoraPage(), corto(), Resumen() (+26 more)

### Community 5 - "Dashboards.jsx"
Cohesion: 0.07
Nodes (25): METODOS_ESCRITURA, refrescarAccessToken(), request(), baseResource(), getFresh(), getInflightOrNull(), inflight, invalidateByEndpoint() (+17 more)

### Community 6 - "dependencies"
Cohesion: 0.09
Nodes (22): CalendarioVacaciones(), DIAS, nombreDelMes(), ColorSelector(), useGastos(), COLUMNAS, COLUMNAS_MONEDA, columnasVisibles() (+14 more)

### Community 7 - "useAlerta()"
Cohesion: 0.06
Nodes (35): browserslist, development, production, dependencies, axios, chart.js, date-fns, @floating-ui/react (+27 more)

### Community 8 - "VaciosPage.jsx"
Cohesion: 0.10
Nodes (19): CeldaEditable(), aBackend(), aBackendHora(), aDate(), aDateHora(), fechaHoraParaMostrar(), STATUS_BACKEND, useVacios() (+11 more)

### Community 9 - "CampoFecha.jsx"
Cohesion: 0.12
Nodes (27): BarraFiltros(), aplicarCambioTipoServicio(), DobleInput(), TipoFullInput(), celda(), COLUMNAS_ACTIVOS, COLUMNAS_PENDIENTES, Detalle() (+19 more)

### Community 10 - "overlayMotion"
Cohesion: 0.07
Nodes (12): BLOQUES, BUQUE_CARGA, cielo(), COLORES, CONTENEDORES, FILA, G, InicioEscena() (+4 more)

### Community 11 - "ReporteViajePage.jsx"
Cohesion: 0.16
Nodes (17): useArrastre(), useTorreControl(), DIAS, MESES_CORTO, nombreDelMes(), TorreControlPage(), celdasDelMes(), desplazarMes() (+9 more)

### Community 12 - "TorreControlPage.jsx"
Cohesion: 0.20
Nodes (14): alternarStatus(), formatStatusLabel(), getPredominantStatusId(), getStatusConfig(), hasAnyStatus(), isValidStatusValue(), joinStatusIds(), MANIOBRA_STATUSES_LIST (+6 more)

### Community 13 - "Community 13"
Cohesion: 0.16
Nodes (13): EMPRESAS, EstadosCuentaPage(), ESTATUS, ETIQUETA, fechaLarga(), moneda(), NOMBRE_EMPRESA, suma() (+5 more)

### Community 14 - "useAuthContext()"
Cohesion: 0.17
Nodes (11): salidaMotion, ConfirmacionContext, ConfirmacionProvider(), AuthProvider(), PerfilPage(), SalidaContext, SalidaProvider(), TEXTO (+3 more)

### Community 15 - "EstadosCuentaPage.jsx"
Cohesion: 0.19
Nodes (10): AHORA, CampoFecha(), MESES, PRIMER_MES, ULTIMO_MES, ENTRADAS, formatear(), FORMATO (+2 more)

### Community 16 - "NominaPage.jsx"
Cohesion: 0.15
Nodes (5): GastosMantenimientoPage(), MantenimientoPage(), METODOS, NOMBRE_METODO, PAGINAS

### Community 17 - "useInactivityTimer.js"
Cohesion: 0.23
Nodes (8): ALLOWED_CLAIMS, AuthContext, tokenStore, useAuthContext(), AdminVaciosPage(), Registros(), ProtectedRoute(), Home()

### Community 18 - "Manifest.json"
Cohesion: 0.32
Nodes (10): centavos(), CompensacionPage(), fechaLegible(), fechaYHora(), linea(), MANUAL_VACIO, moneda(), motivoNoAbonable() (+2 more)

### Community 19 - "FRABA Container Brand"
Cohesion: 0.40
Nodes (6): conAceptar(), conActividad(), conTick(), estadoInicial(), ACTIVITY_EVENTS, useInactivityTimer()

### Community 20 - "React Logo (192px)"
Cohesion: 0.20
Nodes (9): Brand Commitments, Capabilities and Constraints, Evidence on Hand, Operating Context, Platform, Product, Product Principles, Product Purpose (+1 more)

### Community 21 - "React Logo (512px)"
Cohesion: 0.25
Nodes (5): ENCUADRE, fotosTrailers, fuenteTitulo, LoginPage(), pasoSiguiente()

### Community 22 - "BarraScrollTabla.jsx"
Cohesion: 0.25
Nodes (5): COLUMNAS_FECHA, COLUMNAS_OCULTAS, DOCUMENTOS_EN_FECHA, DOCUMENTOS_SUELTOS, NoEcoPage()

### Community 23 - "SearchBar.jsx"
Cohesion: 0.32
Nodes (4): CUENTAS_POR_COBRAR, CuentasPorCobrarPage(), FinanzasPage(), MODULOS

### Community 24 - "ReportWebVitals.js"
Cohesion: 0.25
Nodes (7): background_color, display, icons, name, short_name, start_url, theme_color

### Community 25 - "postcss.config.js"
Cohesion: 0.52
Nodes (5): arbol(), BarraLateral(), contiene(), Grupo(), visibles()

### Community 26 - "Robots Crawl Policy (allow all)"
Cohesion: 0.38
Nodes (5): enOperacion(), fecha(), GastosTagPage(), hora(), LIGADAS

### Community 27 - "tailwind.config.js"
Cohesion: 0.57
Nodes (5): renombrarFolio(), sincronizarFolioFull(), codigoFolioFull(), sinSufijoFull(), tieneSufijoFull()

### Community 29 - "Community 29"
Cohesion: 0.67
Nodes (3): FRABA Container Brand, Shipping Container Operations, FRABA Container Logo

### Community 30 - "Community 30"
Cohesion: 0.67
Nodes (3): Progressive Web App Icon, React JavaScript Library, React Logo (192px)

### Community 31 - "Community 31"
Cohesion: 0.67
Nodes (3): PWA App Icon, React Framework, React Logo (512px)

## Knowledge Gaps
- **188 isolated node(s):** `name`, `version`, `private`, `@floating-ui/react`, `@tailwindcss/postcss` (+183 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **2 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `apiClient` connect `apiClient` to `ManiobrasPage.jsx`, `CuentasPorPagarPage.jsx`, `App.jsx`, `GastosPage.jsx`, `Dashboards.jsx`, `dependencies`, `VaciosPage.jsx`, `CampoFecha.jsx`, `ReporteViajePage.jsx`, `TorreControlPage.jsx`, `Community 13`, `useAuthContext()`, `NominaPage.jsx`, `useInactivityTimer.js`, `Manifest.json`, `BarraScrollTabla.jsx`, `SearchBar.jsx`, `Robots Crawl Policy (allow all)`?**
  _High betweenness centrality (0.282) - this node is a cross-community bridge._
- **Why does `useAlerta()` connect `App.jsx` to `apiClient`, `CuentasPorPagarPage.jsx`, `GastosPage.jsx`, `Dashboards.jsx`, `dependencies`, `VaciosPage.jsx`, `ReporteViajePage.jsx`, `Community 13`, `useAuthContext()`, `NominaPage.jsx`, `Manifest.json`, `BarraScrollTabla.jsx`, `Robots Crawl Policy (allow all)`?**
  _High betweenness centrality (0.051) - this node is a cross-community bridge._
- **Why does `useConfirmacion()` connect `CuentasPorPagarPage.jsx` to `apiClient`, `App.jsx`, `GastosPage.jsx`, `Dashboards.jsx`, `dependencies`, `VaciosPage.jsx`, `ReporteViajePage.jsx`, `useAuthContext()`, `NominaPage.jsx`, `useInactivityTimer.js`, `Manifest.json`, `BarraScrollTabla.jsx`, `Robots Crawl Policy (allow all)`?**
  _High betweenness centrality (0.048) - this node is a cross-community bridge._
- **What connects `name`, `version`, `private` to the rest of the system?**
  _188 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `apiClient` be split into smaller, more focused modules?**
  _Cohesion score 0.06155950752393981 - nodes in this community are weakly interconnected._
- **Should `ManiobrasPage.jsx` be split into smaller, more focused modules?**
  _Cohesion score 0.0553116769095698 - nodes in this community are weakly interconnected._
- **Should `CuentasPorPagarPage.jsx` be split into smaller, more focused modules?**
  _Cohesion score 0.05380852550663871 - nodes in this community are weakly interconnected._