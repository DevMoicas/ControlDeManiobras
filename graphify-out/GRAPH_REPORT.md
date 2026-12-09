# Graph Report - ControlDeManiobras  (2026-12-09)

## Corpus Check
- 142 files · ~296,195 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 746 nodes · 1869 edges · 39 communities (38 shown, 1 thin omitted)
- Extraction: 100% EXTRACTED · 0% INFERRED · 0% AMBIGUOUS · INFERRED: 8 edges (avg confidence: 0.84)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `8021cfef`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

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
- [[_COMMUNITY_Robots Crawl Policy (allow all)|Robots Crawl Policy (allow all)]]
- [[_COMMUNITY_Community 29|Community 29]]
- [[_COMMUNITY_Community 30|Community 30]]
- [[_COMMUNITY_Community 31|Community 31]]
- [[_COMMUNITY_Community 32|Community 32]]
- [[_COMMUNITY_Community 33|Community 33]]
- [[_COMMUNITY_Community 34|Community 34]]
- [[_COMMUNITY_Community 35|Community 35]]
- [[_COMMUNITY_Community 37|Community 37]]
- [[_COMMUNITY_Community 41|Community 41]]
- [[_COMMUNITY_Community 43|Community 43]]

## God Nodes (most connected - your core abstractions)
1. `apiClient` - 60 edges
2. `useAlerta()` - 47 edges
3. `useConfirmacion()` - 41 edges
4. `useDropdownNav()` - 33 edges
5. `useAuthContext()` - 32 edges
6. `useAutoRefresco()` - 26 edges
7. `overlayMotion` - 17 edges
8. `contentMotion` - 16 edges
9. `CampoFecha()` - 14 edges
10. `useConComparacion()` - 13 edges

## Surprising Connections (you probably didn't know these)
- `dineroCorto()` --calls--> `corto()`  [INFERRED]
  src/components/Dashboards/Dashboards.jsx → src/pages/BitacoraPage.jsx
- `FilaNueva()` --calls--> `esServicioFull()`  [EXTRACTED]
  src/pages/ManiobrasPage.jsx → src/components/TipoServicioSelector/TipoServicioSelector.jsx
- `ModalEditar()` --calls--> `esServicioFull()`  [EXTRACTED]
  src/pages/ManiobrasPage.jsx → src/components/TipoServicioSelector/TipoServicioSelector.jsx
- `CompensacionPage()` --calls--> `numero()`  [INFERRED]
  src/pages/CompensacionPage.jsx → src/utils/reporteViaje.mjs
- `Home()` --calls--> `useAuthContext()`  [EXTRACTED]
  src/App.jsx → src/context/AuthContext.jsx

## Import Cycles
- None detected.

## Communities (39 total, 1 thin omitted)

### Community 0 - "apiClient"
Cohesion: 0.07
Nodes (51): contentMotion, CURVA_CAJON, overlayMotion, apiClient, METODOS_ESCRITURA, refrescarAccessToken(), request(), baseResource() (+43 more)

### Community 1 - "ManiobrasPage.jsx"
Cohesion: 0.06
Nodes (35): alternarStatus(), formatStatusLabel(), getPredominantStatusId(), getStatusConfig(), hasAnyStatus(), isValidStatusValue(), joinStatusIds(), MANIOBRA_STATUSES_LIST (+27 more)

### Community 2 - "CuentasPorPagarPage.jsx"
Cohesion: 0.11
Nodes (20): DIAS, ColorSelector(), COLUMNAS, COLUMNAS_MONEDA, columnasVisibles(), GASTO_VACIO, GastosPage(), MODAL_CERRADO (+12 more)

### Community 3 - "App.jsx"
Cohesion: 0.22
Nodes (12): useAlerta(), CalendarioVacaciones(), nombreDelMes(), useConfirmacion(), NoEcoPage(), CostosExtraPage(), FacturacionPage(), Sugerencias() (+4 more)

### Community 4 - "GastosPage.jsx"
Cohesion: 0.18
Nodes (7): ConfirmacionContext, DocumentoCelda(), TIPOS_OK, COLUMNAS_FECHA, COLUMNAS_OCULTAS, DOCUMENTOS_EN_FECHA, DOCUMENTOS_SUELTOS

### Community 5 - "Dashboards.jsx"
Cohesion: 0.06
Nodes (53): FORMATO, ALCANCES, BloqueTreemap(), COLOR, COLOR_TRAMO, COLORES_DONA, COMPOSICION, CONCEPTOS (+45 more)

### Community 6 - "dependencies"
Cohesion: 0.06
Nodes (35): browserslist, development, production, dependencies, axios, chart.js, date-fns, @floating-ui/react (+27 more)

### Community 7 - "useAlerta()"
Cohesion: 0.21
Nodes (6): COLUMNAS_AUDITORIA, COLUMNAS_FACTURACION, fechaLegible(), FichaManiobra(), ruta(), Vence()

### Community 8 - "VaciosPage.jsx"
Cohesion: 0.09
Nodes (26): AHORA, CampoFecha(), MESES, PRIMER_MES, ULTIMO_MES, ENTRADAS, formatear(), interpretar() (+18 more)

### Community 9 - "CampoFecha.jsx"
Cohesion: 0.20
Nodes (9): Brand Commitments, Capabilities and Constraints, Evidence on Hand, Operating Context, Platform, Product, Product Principles, Product Purpose (+1 more)

### Community 10 - "overlayMotion"
Cohesion: 0.33
Nodes (3): useNomina(), COLUMNAS, NominaPage()

### Community 11 - "ReporteViajePage.jsx"
Cohesion: 0.10
Nodes (30): useReportesViaje(), MANIOBRA_VACIO, mostrarNumero(), ReporteViajePage(), SERVICIOS, SiNo(), aTriEstado(), cargaNueva() (+22 more)

### Community 12 - "TorreControlPage.jsx"
Cohesion: 0.16
Nodes (17): useArrastre(), useTorreControl(), DIAS, MESES_CORTO, nombreDelMes(), TorreControlPage(), celdasDelMes(), desplazarMes() (+9 more)

### Community 13 - "Community 13"
Cohesion: 0.14
Nodes (6): GastosMantenimientoPage(), MantenimientoPage(), METODOS, NOMBRE_METODO, PAGINAS, Registros()

### Community 14 - "useAuthContext()"
Cohesion: 0.15
Nodes (16): salidaMotion, ConfirmacionProvider(), ALLOWED_CLAIMS, AuthContext, AuthProvider(), tokenStore, useAuthContext(), AdminVaciosPage() (+8 more)

### Community 15 - "EstadosCuentaPage.jsx"
Cohesion: 0.16
Nodes (13): EMPRESAS, EstadosCuentaPage(), ESTATUS, ETIQUETA, fechaLarga(), moneda(), NOMBRE_EMPRESA, suma() (+5 more)

### Community 16 - "NominaPage.jsx"
Cohesion: 0.07
Nodes (34): conValor(), useAutoRefresco(), useGastos(), STATUS_BACKEND, useManiobras(), NUMERICOS, STATUS_BACKEND, useVacios() (+26 more)

### Community 17 - "useInactivityTimer.js"
Cohesion: 0.40
Nodes (6): conAceptar(), conActividad(), conTick(), estadoInicial(), ACTIVITY_EVENTS, useInactivityTimer()

### Community 18 - "Manifest.json"
Cohesion: 0.25
Nodes (7): background_color, display, icons, name, short_name, start_url, theme_color

### Community 19 - "FRABA Container Brand"
Cohesion: 0.67
Nodes (3): FRABA Container Brand, Shipping Container Operations, FRABA Container Logo

### Community 20 - "React Logo (192px)"
Cohesion: 0.67
Nodes (3): Progressive Web App Icon, React JavaScript Library, React Logo (192px)

### Community 21 - "React Logo (512px)"
Cohesion: 0.67
Nodes (3): PWA App Icon, React Framework, React Logo (512px)

### Community 22 - "BarraScrollTabla.jsx"
Cohesion: 0.40
Nodes (7): INICIAL, medidas(), siguienteIntento(), aJpeg(), ALLOWED_TYPES, FotoModal(), prepararImagen()

### Community 23 - "SearchBar.jsx"
Cohesion: 0.07
Nodes (12): BLOQUES, BUQUE_CARGA, cielo(), COLORES, CONTENEDORES, FILA, G, InicioEscena() (+4 more)

### Community 29 - "Community 29"
Cohesion: 0.33
Nodes (6): BarraScrollTabla(), useFolios(), chunk(), COLUMNAS, FoliosPage(), FolioTabla()

### Community 30 - "Community 30"
Cohesion: 0.32
Nodes (4): ESTADOS, HistorialPagosPage(), moneda(), SearchBar()

### Community 31 - "Community 31"
Cohesion: 0.52
Nodes (5): arbol(), BarraLateral(), contiene(), Grupo(), visibles()

### Community 32 - "Community 32"
Cohesion: 0.25
Nodes (6): InactivityModal(), ENCUADRE, fotosTrailers, fuenteTitulo, LoginPage(), pasoSiguiente()

### Community 33 - "Community 33"
Cohesion: 0.13
Nodes (13): AlertaVencimiento(), TEXTOS, DASHBOARDS, useAlertasVencimiento(), DashboardGastos(), AdministracionNoEco(), DocumentosViajePage(), CUENTAS_POR_COBRAR (+5 more)

### Community 34 - "Community 34"
Cohesion: 0.12
Nodes (27): BarraFiltros(), aplicarCambioTipoServicio(), DobleInput(), TipoFullInput(), celda(), COLUMNAS_ACTIVOS, COLUMNAS_PENDIENTES, Detalle() (+19 more)

### Community 35 - "Community 35"
Cohesion: 0.28
Nodes (6): FiltrosLista(), ACCIONES, BitacoraPage(), corto(), Resumen(), valor()

### Community 37 - "Community 37"
Cohesion: 0.29
Nodes (6): AlertaContext, AlertasProvider(), DESENLACE, FAMILIA, VIDA_MS, alertaMotion

### Community 41 - "Community 41"
Cohesion: 0.47
Nodes (4): enOperacion(), fecha(), hora(), LIGADAS

### Community 43 - "Community 43"
Cohesion: 0.32
Nodes (3): BotonArriba(), VACIO, TABLEROS

## Knowledge Gaps
- **187 isolated node(s):** `name`, `version`, `private`, `@floating-ui/react`, `@tailwindcss/postcss` (+182 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **1 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `apiClient` connect `apiClient` to `ManiobrasPage.jsx`, `CuentasPorPagarPage.jsx`, `App.jsx`, `GastosPage.jsx`, `Dashboards.jsx`, `useAlerta()`, `VaciosPage.jsx`, `ReporteViajePage.jsx`, `TorreControlPage.jsx`, `Community 13`, `useAuthContext()`, `EstadosCuentaPage.jsx`, `NominaPage.jsx`, `BarraScrollTabla.jsx`, `Community 29`, `Community 30`, `Community 33`, `Community 34`, `Community 35`, `Community 41`, `Community 43`?**
  _High betweenness centrality (0.113) - this node is a cross-community bridge._
- **Why does `useAlerta()` connect `App.jsx` to `apiClient`, `ManiobrasPage.jsx`, `CuentasPorPagarPage.jsx`, `GastosPage.jsx`, `useAlerta()`, `VaciosPage.jsx`, `overlayMotion`, `ReporteViajePage.jsx`, `TorreControlPage.jsx`, `Community 13`, `useAuthContext()`, `EstadosCuentaPage.jsx`, `NominaPage.jsx`, `Community 29`, `Community 30`, `Community 35`, `Community 37`, `Community 41`, `Community 43`?**
  _High betweenness centrality (0.032) - this node is a cross-community bridge._
- **Why does `useConfirmacion()` connect `App.jsx` to `ManiobrasPage.jsx`, `CuentasPorPagarPage.jsx`, `GastosPage.jsx`, `useAlerta()`, `VaciosPage.jsx`, `Community 41`, `Community 43`, `ReporteViajePage.jsx`, `Community 13`, `useAuthContext()`, `TorreControlPage.jsx`, `NominaPage.jsx`, `BarraScrollTabla.jsx`, `Community 30`?**
  _High betweenness centrality (0.025) - this node is a cross-community bridge._
- **What connects `name`, `version`, `private` to the rest of the system?**
  _187 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `apiClient` be split into smaller, more focused modules?**
  _Cohesion score 0.06670584778136938 - nodes in this community are weakly interconnected._
- **Should `ManiobrasPage.jsx` be split into smaller, more focused modules?**
  _Cohesion score 0.06140350877192982 - nodes in this community are weakly interconnected._
- **Should `CuentasPorPagarPage.jsx` be split into smaller, more focused modules?**
  _Cohesion score 0.10756302521008404 - nodes in this community are weakly interconnected._