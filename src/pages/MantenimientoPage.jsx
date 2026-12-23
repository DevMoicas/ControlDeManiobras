import { Fragment, useState, useEffect, useCallback } from "react";
import { motion, AnimatePresence } from "motion/react";
import { ChevronDown, ChevronRight, Plus, X } from "lucide-react";
import { overlayMotion, contentMotion } from "../animations/modalMotion";
import { apiClient } from "../api/apiClient";
import { useAuthContext } from "../context/AuthContext";
import PlacasSelector from "../components/PlacasSelector/PlacasSelector";
import RemolqueSelector from "../components/RemolqueSelector/RemolqueSelector";
import CampoFechaForm from "../components/CampoFecha/CampoFechaForm";
import { useAlerta } from "../components/Alertas/Alertas";
import { useConfirmacion } from "../components/Confirmacion/Confirmacion";
import "./NominaPage.css";
import "./FacturacionPage.css";
import "./FinanzasCaptura.css";
import "./MantenimientoPage.css";

// Mantenimiento (menú principal) y Viajes > Gastos > Gastos mantenimiento
// (usuario, 2026-11-25). Las dos son la misma pantalla con otros campos: tabla,
// registrar, editar (todos) y borrar (solo admin; el backend también lo exige).
// Cada registro es de un vehículo propio O de un remolque, nunca de los dos.
//
// El formulario va en un overlay y no en <dialog>.showModal(): los selectores
// pintan su lista en un portal sobre <body>, y el modal nativo deja inerte todo
// lo que queda fuera de él.

const fechaLegible = (iso) => (iso ? String(iso).slice(0, 10).split("-").reverse().join("/") : "");
// El backend guarda 10 decimales: se enseña sin los ceros de relleno.
const km = (v) => (v == null ? "" : String(v).replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, ""));
const moneda = (v) => (v == null || v === "" ? "" :
  Number(v).toLocaleString("es-MX", { style: "currency", currency: "MXN" }));
const METODOS = [["efectivo", "Efectivo"], ["tdc", "TDC"], ["tdd", "TDD"], ["transferencia", "Transferencia"]];
const NOMBRE_METODO = Object.fromEntries(METODOS);
const INVENTARIO = "/gastos-mantenimiento/inventario/";
// Dos piezas son la misma sin importar mayúsculas ni espacios, como en el backend.
const clave = (nombre) => nombre.trim().split(/\s+/).join(" ").toLowerCase();
const textoPiezas = (piezas) => (piezas ?? []).map((p) => `${p.cantidad} × ${p.pieza}`).join(", ");
// Renglones de entrada: 4 al comprar stock, 1 al usar piezas en un mantenimiento
// (usuario, 2026-12-18 y 2026-12-23). Los vacíos no se mandan.
const piezasVacias = (n) => Array.from({ length: n }, () => ({ pieza: "", cantidad: "" }));
const vehiculo = (g) => g.unidad || g.remolque || "Stock";

// Cada campo propio de la página: cómo se pinta en la tabla y en el formulario.
const texto = (name, label, placeholder) => ({
  name, label,
  celda: (g) => g[name],
  campo: (g) => <label key={name}>{label}<textarea name={name} required rows={2} placeholder={placeholder} defaultValue={g?.[name] ?? ""} /></label>,
});
const decimal = (name, label, decimales, formato) => ({
  name, label, numerica: true,
  celda: (g) => formato(g[name]),
  campo: (g) => (
    <label key={name}>{label}
      <input name={name} type="text" inputMode="decimal" required defaultValue={g ? km(g[name]) : ""}
        pattern={`\\d{1,10}(\\.\\d{1,${decimales}})?`} title={`Solo números; hasta ${decimales} decimales, con punto.`} />
    </label>
  ),
});

const fecha = (label) => ({
  name: "fecha", label: "Fecha",
  celda: (g) => fechaLegible(g.fecha),
  campo: (g) => <label key="fecha">{label}<CampoFechaForm name="fecha" inicial={g?.fecha ?? ""} /></label>,
});

const PAGINAS = {
  mantenimiento: {
    titulo: "Mantenimiento",
    lead: "Lo que se le cambió a cada unidad propia o remolque.",
    endpoint: "/mantenimientos/",
    vacio: "Aún no hay mantenimientos registrados.",
    campos: [
      texto("que_cambio", "Qué cambió"),
      {
        // Solo el preventivo reinicia los km de Mantenimiento preventivo (usuario, 2026-12-16).
        name: "preventivo", label: "Tipo",
        celda: (g) => (g.preventivo ? "Preventivo" : "Reparación"),
        campo: (g, _, setPreventivo) => (
          <fieldset key="preventivo" className="gm-metodo">
            <legend>Tipo</legend>
            {[[true, "Preventivo"], [false, "Reparación"]].map(([v, t]) => (
              <label key={t}><input type="radio" name="preventivo" value={String(v)} required
                defaultChecked={g?.preventivo === v} onChange={() => setPreventivo(v)} />{t}</label>
            ))}
          </fieldset>
        ),
      },
      fecha("Fecha del movimiento"),
      decimal("kilometraje", "Kilometraje", 10, km),
      {
        // Opcional en un preventivo (usuario, 2026-12-16); el backend también lo exige así.
        name: "descripcion_pieza", label: "Descripción de la pieza",
        celda: (g) => g.descripcion_pieza || "—",
        campo: (g, preventivo) => (
          <label key="descripcion_pieza">Descripción de la pieza{preventivo && " (opcional)"}
            <textarea name="descripcion_pieza" required={!preventivo} rows={2} placeholder="Original, genérica…"
              defaultValue={g?.descripcion_pieza ?? ""} />
          </label>
        ),
      },
      // Su campo es <PiezasUsadas>, con el estado de Registros.
      { name: "piezas", label: "Piezas usadas", celda: (g) => textoPiezas(g.piezas) || "—" },
    ],
  },
  gastos: {
    titulo: "Gastos mantenimiento",
    lead: "Lo que costó cada mantenimiento y cómo se pagó.",
    endpoint: "/gastos-mantenimiento/",
    vacio: "Aún no hay gastos de mantenimiento.",
    conStock: true,
    campos: [
      fecha("Fecha del gasto"),
      {
        name: "proveedor", label: "Proveedor",
        celda: (g) => g.proveedor || "—",
        // Opcional (usuario, 2026-11-25).
        campo: (g) => <label key="proveedor">Proveedor (opcional)<input name="proveedor" maxLength={255} defaultValue={g?.proveedor ?? ""} /></label>,
      },
      {
        name: "no_factura", label: "No. Factura",
        celda: (g) => g.no_factura || "—",
        campo: (g) => <label key="no_factura">No. Factura (opcional)<input name="no_factura" maxLength={100} defaultValue={g?.no_factura ?? ""} /></label>,
      },
      {
        ...texto("descripcion", "Descripción del gasto"),
        // En stock la descripción son sus piezas.
        celda: (g) => g.descripcion || textoPiezas(g.piezas),
      },
      decimal("monto", "Monto", 2, moneda),
      {
        name: "metodo_pago", label: "Método de pago",
        celda: (g) => NOMBRE_METODO[g.metodo_pago] ?? g.metodo_pago,
        // 4 opciones a la vista: radios, no <select>.
        campo: (g) => (
          <fieldset key="metodo_pago" className="gm-metodo">
            <legend>Método de pago</legend>
            {METODOS.map(([v, t]) => (
              <label key={v}><input type="radio" name="metodo_pago" value={v} required defaultChecked={g?.metodo_pago === v} />{t}</label>
            ))}
          </fieldset>
        ),
      },
    ],
  },
};

function Registros({ pagina }) {
  const { titulo, lead, endpoint, vacio, campos, conStock } = PAGINAS[pagina];
  const { isAdmin } = useAuthContext();
  const alerta = useAlerta();
  const preguntar = useConfirmacion();
  const [filas, setFilas] = useState([]);
  const [cargando, setCargando] = useState(true);
  // null: cerrado · {}: registro nuevo · fila: edición de esa fila.
  const [editando, setEditando] = useState(null);
  const [unidad, setUnidad] = useState("");
  const [remolque, setRemolque] = useState("");
  const [preventivo, setPreventivo] = useState(false); // el Tipo elegido en el formulario
  const [tipo, setTipo] = useState("reparacion");      // gastos: reparación o stock
  const [piezas, setPiezas] = useState([]);            // compradas (stock) o usadas (mantenimiento)
  const [inventario, setInventario] = useState(null);  // null: cargando o sin cargar
  const [falloInventario, setFalloInventario] = useState(false);
  const stock = conStock && tipo === "stock";
  const renglones = conStock ? 4 : 1;
  const [guardando, setGuardando] = useState(false);
  // Filtro por unidad o remolque (usuario, 2026-11-26): lo aplica el backend
  // (?unidad= / ?remolque=), porque aquí solo llega la primera página. Uno u
  // otro, como el registro: elegir uno vacía el otro.
  const [filtro, setFiltro] = useState({ campo: "", valor: "" });
  const filtrar = (campo) => (valor) => setFiltro(valor ? { campo, valor } : { campo: "", valor: "" });
  // Gastos: vista Reparaciones (por defecto) o Stock (usuario, 2026-12-18). La
  // filtra el backend (?tipo=), como el filtro por unidad. El stock no tiene
  // unidad ni remolque: cambiar de vista quita el filtro.
  const [vista, setVista] = useState("reparacion");
  const enStock = conStock && vista === "stock";
  const cambiarVista = (v) => { setVista(v); setFiltro({ campo: "", valor: "" }); };

  const cargar = useCallback(async () => {
    if (vista === "inventario") return;   // su tabla la carga <Inventario>
    setCargando(true);
    try {
      const params = new URLSearchParams();
      if (conStock) params.set("tipo", vista);
      if (filtro.valor) params.set(filtro.campo, filtro.valor);
      const consulta = params.toString();
      const data = await apiClient.get(consulta ? `${endpoint}?${consulta}` : endpoint);
      // ponytail: solo la primera página de la API (60). Paginar cuando haya más.
      setFilas(data.results ?? data);
    } catch (err) {
      alerta({ tipo: "error", msg: err.message });
    } finally {
      setCargando(false);
    }
  }, [endpoint, conStock, vista, filtro, alerta]);

  useEffect(() => { cargar(); }, [cargar]);

  const abrir = (fila = {}) => {
    setUnidad(fila.unidad ?? "");
    setRemolque(fila.remolque ?? "");
    setPreventivo(fila.preventivo ?? false);
    setTipo(fila.tipo ?? vista);   // uno nuevo nace del tipo de la vista abierta
    setPiezas(fila.piezas?.length
      ? fila.piezas.map((p) => ({ pieza: p.pieza, cantidad: String(p.cantidad) })) : piezasVacias(renglones));
    setEditando(fila);
    // Al abrir y no al entrar: otro pudo gastar piezas mientras tanto.
    setInventario(null);
    setFalloInventario(false);
    apiClient.get(INVENTARIO).then(setInventario).catch(() => setFalloInventario(true));
  };

  // Renglones con algo escrito; los demás se ignoran.
  const llenas = piezas.filter((p) => p.pieza.trim() || p.cantidad);
  const cambiarPieza = (i, campo) => (e) =>
    setPiezas((ps) => ps.map((p, j) => (j === i ? { ...p, [campo]: e.target.value } : p)));

  const guardar = async (e) => {
    e.preventDefault();
    // Los dos selectores no son controles de formulario: se validan aquí.
    if (!stock && !unidad && !remolque) {
      alerta({ tipo: "error", msg: "Elige un vehículo o un remolque." });
      return;
    }
    setGuardando(true);
    try {
      const conPiezas = stock || !conStock;   // compra de stock o mantenimiento
      const datos = { ...Object.fromEntries(new FormData(e.target)),
        ...(stock ? { unidad: "", remolque: "" } : { unidad, remolque }),
        ...(conPiezas && { piezas: llenas.map((p) => ({ pieza: p.pieza.trim(), cantidad: Number(p.cantidad) })) }) };
      // Las piezas son objetos: el post/patch normal (sanitizarPayload) deja
      // pasar solo listas de enteros y las aplastaría a []. Van por la variante
      // anidada; el cuerpo ya está armado y recortado aquí arriba.
      const [enviarNuevo, enviarCambio] = conPiezas
        ? [apiClient.postAnidado, apiClient.patchAnidado] : [apiClient.post, apiClient.patch];
      await (editando.id
        ? enviarCambio(`${endpoint}${editando.id}/`, datos)
        : enviarNuevo(endpoint, datos));
      setEditando(null);
      // Si se guardó en el otro tipo, se pasa a su vista para que se vea.
      if (conStock && tipo !== vista) cambiarVista(tipo); else cargar();
    } catch (err) {
      alerta({ tipo: "error", msg: err.message?.startsWith("HTTP 400")
        ? "Revisa los datos: falta algo o hay un valor no válido." : err.message });
    } finally {
      setGuardando(false);
    }
  };

  const borrar = async (g) => {
    if (!await preguntar({
      titulo: "Borrar registro",
      mensaje: "Se borra para siempre.",
      dato: `${vehiculo(g)} · ${campos[0].celda(g)}`,
      accion: "Borrar", peligro: true,
    })) return;
    try {
      await apiClient.delete(`${endpoint}${g.id}/`);
      cargar();
    } catch (err) {
      alerta({ tipo: "error", msg: err.message });
    }
  };

  const columnas = (enStock ? 0 : 1) + campos.length + 1;

  return (
    <div className="nomina-container">
      <header>
        <h1 className="noeco-title">{titulo}</h1>
        <p className="cp-lead">{lead}</p>
      </header>

      {conStock && (
        <div className="fz-pestanas" role="tablist" aria-label="Tipo de gasto">
          {[["reparacion", "Reparaciones"], ["stock", "Stock"], ["inventario", "Inventario"]].map(([v, t]) => (
            <button key={v} role="tab" aria-selected={vista === v}
              className={vista === v ? "activo" : ""} onClick={() => cambiarVista(v)}>{t}</button>
          ))}
        </div>
      )}

      {vista === "inventario" ? <Inventario /> : <>
      <div className="toolbar">
        <div className="np-resumen">{filas.length} registros</div>
        <div className="toolbar-acciones">
          <button className="np-btn-calendario" onClick={() => abrir()}>
            <Plus size={18} aria-hidden="true" /> Registrar
          </button>
        </div>
      </div>

      {/* Filtros sobre la esquina izquierda de la tabla (usuario, 2026-11-26). */}
      {!enStock && <div className="gm-filtros">
        <div className="fz-campo-tipo">Filtrar por unidad
          <PlacasSelector currentValue={filtro.campo === "unidad" ? filtro.valor : ""} onSelect={filtrar("unidad")} />
        </div>
        <div className="fz-campo-tipo">Filtrar por remolque
          <RemolqueSelector currentValue={filtro.campo === "remolque" ? filtro.valor : ""} onSelect={filtrar("remolque")} mostrarEco />
        </div>
        {filtro.valor && <button className="fc-accion" onClick={() => filtrar("")("")}>Quitar filtro</button>}
      </div>}

      <div className="table-responsive">
        <table className={conStock ? "nomina-table" : "nomina-table gm-compacta"}>
          <thead>
            <tr>
              {!enStock && <th>Vehículo/Remolque</th>}
              {campos.map((c) => <th key={c.name}>{enStock && c.name === "descripcion" ? "Piezas" : c.label}</th>)}
              <th aria-label="Acciones" />
            </tr>
          </thead>
          <tbody>
            {cargando && filas.length === 0 ? (
              <tr><td colSpan={columnas} className="np-vacio">Cargando…</td></tr>
            ) : filas.length === 0 ? (
              <tr><td colSpan={columnas} className="np-vacio">
                {filtro.valor ? `Sin registros de ${filtro.valor}.` : enStock ? "Aún no hay compras de stock." : vacio}</td></tr>
            ) : filas.map((g) => (
              <tr key={g.id}>
                {/* Uno u otro: comparten columna (usuario, 2026-11-25). */}
                {!enStock && <td>{vehiculo(g)}</td>}
                {campos.map((c) => (
                  <td key={c.name} style={c.numerica ? { fontVariantNumeric: "tabular-nums" } : undefined}>{c.celda(g)}</td>
                ))}
                <td>
                  <div className="gm-acciones">
                    <button className="fc-accion" onClick={() => abrir(g)}>Editar</button>
                    {isAdmin && <button className="fc-accion btn-cancelar-app" onClick={() => borrar(g)}>Borrar</button>}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </>}

      <AnimatePresence>
        {editando && (
          <Formulario titulo={`${editando.id ? "Editar" : "Registrar"} · ${titulo}`} onCerrar={() => setEditando(null)}
            onGuardar={guardar} guardando={guardando}>
            {conStock && (
              <fieldset className="gm-metodo">
                <legend>Tipo de gasto</legend>
                {[["reparacion", "Reparación"], ["stock", "Stock"]].map(([v, t]) => (
                  <label key={v}><input type="radio" name="tipo" value={v} required
                    checked={tipo === v} onChange={() => setTipo(v)} />{t}</label>
                ))}
              </fieldset>
            )}
            {/* Uno u otro: elegir uno vacía el otro. Sin transportista,
                PlacasSelector lista solo las unidades propias. El stock no lleva ninguno. */}
            {!stock && <>
              <div className="fz-campo-tipo">Vehículo
                <PlacasSelector currentValue={unidad} onSelect={(p) => { setUnidad(p); if (p) setRemolque(""); }} />
              </div>
              <div className="fz-campo-tipo">Remolque
                <RemolqueSelector currentValue={remolque} onSelect={(p) => { setRemolque(p); if (p) setUnidad(""); }} mostrarEco />
              </div>
              <p className="gm-nota">Elige un vehículo o un remolque, no los dos.</p>
            </>}
            {campos.map((c) => (c.name === "piezas" ? (
              <PiezasUsadas key="piezas" inventario={inventario} fallo={falloInventario} propias={editando.piezas ?? []} piezas={piezas} llenas={llenas}
                cambiarPieza={cambiarPieza} onAnadir={() => setPiezas((ps) => [...ps, ...piezasVacias(1)])}
                onQuitar={(i) => setPiezas((ps) => (ps.length > 1 ? ps.filter((_, j) => j !== i) : piezasVacias(1)))} />
            ) : stock && c.name === "descripcion" ? (
              <fieldset key="piezas" className="gm-piezas">
                <legend>Piezas compradas</legend>
                <span aria-hidden="true">Pieza</span>
                <span aria-hidden="true">Cantidad</span>
                {piezas.map((p, i) => {
                  // Un renglón a medias pide su otra mitad; sin ninguno lleno, el primero es obligatorio.
                  const obligatorio = Boolean(p.pieza.trim() || p.cantidad) || (i === 0 && llenas.length === 0);
                  return [
                    <input key={`p${i}`} list="gm-nombres" aria-label={`Pieza ${i + 1}`} autoComplete="off" maxLength={255}
                      pattern=".*\S.*" title="Escribe el nombre de la pieza." required={obligatorio}
                      value={p.pieza} onChange={cambiarPieza(i, "pieza")} />,
                    <input key={`c${i}`} aria-label={`Cantidad ${i + 1}`} autoComplete="off" inputMode="numeric" required={obligatorio}
                      pattern="[1-9]\d{0,5}" title="Número entero mayor que 0." value={p.cantidad}
                      onChange={cambiarPieza(i, "cantidad")} />,
                  ];
                })}
                <button type="button" className="fc-accion gm-mas"
                  onClick={() => setPiezas((ps) => [...ps, ...piezasVacias(1)])}>
                  <Plus size={16} aria-hidden="true" /> Añadir pieza
                </button>
                <Nombres piezas={inventario} />
              </fieldset>
            ) : c.campo(editando.id ? editando : null, preventivo, setPreventivo)))}
          </Formulario>
        )}
      </AnimatePresence>
    </div>
  );
}

// Lo usado del inventario en un mantenimiento (usuario, 2026-12-23). La pieza se
// elige, no se escribe: así siempre es una que existe. Que alcance lo comprueba
// el backend, que contesta cuánto queda.
function PiezasUsadas({ inventario, fallo, propias, piezas, llenas, cambiarPieza, onAnadir, onQuitar }) {
  // Al editar, lo que este registro ya usaba vuelve a contar como disponible.
  const hay = (p) => p.cantidad + propias.reduce((n, x) => n + (clave(x.pieza) === clave(p.pieza) ? x.cantidad : 0), 0);
  return (
    <fieldset className="gm-piezas gm-usadas">
      <legend>Piezas usadas del inventario (opcional)</legend>
      {inventario?.length === 0 && <p className="gm-nota">No hay piezas en el inventario.</p>}
      {fallo && <p className="gm-nota" role="alert">No se pudo cargar el inventario. Cierra y vuelve a abrir para reintentar.</p>}
      <span aria-hidden="true">Pieza</span>
      <span aria-hidden="true">Cantidad</span>
      <span />
      {piezas.map((p, i) => {
        const obligatorio = llenas.includes(p);
        const elegida = inventario?.find((x) => clave(x.pieza) === clave(p.pieza))?.pieza ?? p.pieza;
        return (
          <Fragment key={i}>
            <select aria-label={`Pieza usada ${i + 1}`} required={obligatorio} value={elegida} onChange={cambiarPieza(i, "pieza")}>
              <option value="">{inventario ? "Elegir…" : fallo ? "No disponible" : "Cargando…"}</option>
              {/* Con el inventario sin cargar, la pieza ya guardada no se pierde. */}
              {elegida && !inventario?.some((x) => x.pieza === elegida) && <option value={elegida}>{elegida}</option>}
              {inventario?.map((x) => (
                <option key={x.pieza} value={x.pieza} disabled={hay(x) <= 0 && x.pieza !== elegida}>
                  {x.pieza} (quedan {Math.max(hay(x), 0)})
                </option>
              ))}
            </select>
            <input aria-label={`Cantidad usada ${i + 1}`} autoComplete="off" inputMode="numeric" required={obligatorio}
              pattern="[1-9]\d{0,5}" title="Número entero mayor que 0." value={p.cantidad} onChange={cambiarPieza(i, "cantidad")} />
            <button type="button" className="fc-accion gm-quitar" title="Quitar" aria-label={`Quitar pieza ${i + 1}`} onClick={() => onQuitar(i)}><X size={16} aria-hidden="true" /></button>
          </Fragment>
        );
      })}
      <button type="button" className="fc-accion gm-mas" onClick={onAnadir}>
        <Plus size={16} aria-hidden="true" /> Añadir pieza
      </button>
    </fieldset>
  );
}

// Pestaña Inventario (usuario, 2026-12-18 y 2026-12-23): lo comprado en Stock
// menos lo usado en Mantenimiento, más los ajustes. La cuenta la hace el backend.
function Inventario() {
  const alerta = useAlerta();
  const [piezas, setPiezas] = useState(null);   // null: cargando
  const [fallo, setFallo] = useState(false);    // no confundir "no cargó" con "no hay piezas"
  const [puedeAjustar, setPuedeAjustar] = useState(false);
  const [abierta, setAbierta] = useState("");   // pieza con el historial desplegado
  const [ajuste, setAjuste] = useState(null);   // nombre escrito en el ajuste; null: cerrado
  const [guardando, setGuardando] = useState(false);
  const cerrarAjuste = useCallback(() => setAjuste(null), []);

  const cargar = useCallback(() => apiClient.get(INVENTARIO)
    .then((data) => { setPiezas(data); setFallo(false); })
    .catch((err) => { setFallo(true); alerta({ tipo: "error", msg: err.message }); }), [alerta]);

  useEffect(() => {
    cargar();
    // Admin, mecánicos y coordinadores. Lo decide el backend, que además responde 403.
    apiClient.get(`${INVENTARIO}acceso/`).then((a) => setPuedeAjustar(a.ajustar)).catch(() => {});
  }, [cargar]);

  const ajustar = async (e) => {
    e.preventDefault();
    setGuardando(true);
    try {
      await apiClient.post(`${INVENTARIO}ajustar/`, Object.fromEntries(new FormData(e.target)));
      setAjuste(null);
      setAbierta("");   // su historial ya no está al día
      await cargar();
    } catch (err) {
      alerta({ tipo: "error", msg: err.message?.startsWith("HTTP 400")
        ? "Revisa los datos: falta algo o hay un valor no válido." : err.message });
    } finally {
      setGuardando(false);
    }
  };

  const actual = ajuste && piezas?.find((p) => clave(p.pieza) === clave(ajuste));

  return (
    <>
      <div className="toolbar">
        <div className="np-resumen">{piezas ? `${piezas.length} piezas` : ""}</div>
        {puedeAjustar && (
          <div className="toolbar-acciones">
            <button className="np-btn-calendario" onClick={() => setAjuste("")}>Ajustar inventario</button>
          </div>
        )}
      </div>
      <div className="table-responsive">
        <table className="nomina-table">
          <thead>
            <tr><th>Pieza</th><th>Cantidad disponible</th></tr>
          </thead>
          <tbody>
            {piezas === null ? (
              <tr><td colSpan={2} className="np-vacio">{fallo ? "No se pudo cargar el inventario. Recarga la página." : "Cargando…"}</td></tr>
            ) : piezas.length === 0 ? (
              <tr><td colSpan={2} className="np-vacio">Aún no hay piezas: se suman al registrar un gasto de Stock.</td></tr>
            ) : piezas.map((p) => {
              const desplegada = abierta === p.pieza;
              return (
                <Fragment key={p.pieza}>
                  <tr>
                    <td>
                      <button type="button" className="ec-cliente" aria-expanded={desplegada}
                        onClick={() => setAbierta(desplegada ? "" : p.pieza)}>
                        {desplegada ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                        <strong>{p.pieza}</strong>
                      </button>
                    </td>
                    <td style={{ fontVariantNumeric: "tabular-nums" }}>{p.cantidad.toLocaleString("es-MX")}</td>
                  </tr>
                  {desplegada && <tr className="ec-detalle"><td colSpan={2}><Historial pieza={p.pieza} /></td></tr>}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>

      <AnimatePresence>
        {ajuste !== null && (
          <Formulario titulo="Ajustar inventario" onCerrar={cerrarAjuste} onGuardar={ajustar} guardando={guardando}>
            <label>Pieza
              <input name="pieza" list="gm-nombres" autoComplete="off" maxLength={255} required autoFocus
                pattern=".*\S.*" title="Escribe el nombre de la pieza." value={ajuste} onChange={(e) => setAjuste(e.target.value)} />
            </label>
            <Nombres piezas={piezas} />
            <label>Cantidad contada
              <input name="contada" autoComplete="off" inputMode="numeric" required pattern="\d{1,6}"
                title="Número entero, 0 o más." aria-describedby="gm-actual" />
            </label>
            <p id="gm-actual" className="gm-nota" role="status">
              {!ajuste?.trim() ? "Escribe cuántas hay de verdad, no la diferencia."
                : actual ? `El sistema tiene ${actual.cantidad.toLocaleString("es-MX")}.` : "Pieza nueva: se añade al inventario."}
            </p>
            <label>Motivo
              <input name="motivo" autoComplete="off" maxLength={255} required pattern=".*\S.*" title="Escribe el motivo."
                placeholder="Conteo físico, pieza dañada…" />
            </label>
          </Formulario>
        )}
      </AnimatePresence>
    </>
  );
}

// Compras, usos y ajustes de una pieza, lo más reciente primero.
function Historial({ pieza }) {
  const [filas, setFilas] = useState(null);   // null: cargando
  const [error, setError] = useState("");

  useEffect(() => {
    let vigente = true;
    apiClient.get(`${INVENTARIO}historial/?${new URLSearchParams({ pieza })}`)
      .then((data) => { if (vigente) setFilas(data); })
      .catch((err) => { if (vigente) setError(err.message); });
    return () => { vigente = false; };
  }, [pieza]);

  if (!filas) return <span role="status">{error || "Cargando…"}</span>;
  return (
    <table>
      <thead>
        <tr><th>Fecha</th><th>Movimiento</th><th>Cantidad</th><th>Detalle</th></tr>
      </thead>
      <tbody>
        {filas.map((f, i) => (
          <tr key={i}>
            <td>{fechaLegible(f.fecha)}</td>
            <td>{f.movimiento}</td>
            <td style={{ fontVariantNumeric: "tabular-nums" }}>{f.cantidad.toLocaleString("es-MX", { signDisplay: "exceptZero" })}</td>
            <td>{f.detalle || "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// Sugerencias con los nombres que ya existen: evita dar de alta la misma pieza dos veces.
const Nombres = ({ piezas }) => (
  <datalist id="gm-nombres">{piezas?.map((p) => <option key={p.pieza} value={p.pieza} />)}</datalist>
);

function Formulario({ titulo, onCerrar, onGuardar, guardando, children }) {
  // Escape cierra. En window y no en document: la lista abierta de un selector
  // escucha en document y hace stopPropagation, así que su Escape cierra solo
  // la lista y no el formulario a medio llenar.
  useEffect(() => {
    const alPulsar = (e) => { if (e.key === "Escape") onCerrar(); };
    window.addEventListener("keydown", alPulsar);
    return () => window.removeEventListener("keydown", alPulsar);
  }, [onCerrar]);

  return (
    <motion.div className="gm-overlay" {...overlayMotion} onMouseDown={(e) => e.target === e.currentTarget && onCerrar()}>
      <motion.div className="fz-dialogo gm-dialogo" role="dialog" aria-modal="true" aria-labelledby="gm-titulo" {...contentMotion}>
        <form onSubmit={onGuardar}>
          <h2 id="gm-titulo">{titulo}</h2>
          {children}
          <div className="fz-dialogo-acciones">
            <button type="button" className="btn-cancelar-app" onClick={onCerrar}>Cancelar</button>
            <button type="submit" className="primario" disabled={guardando}>{guardando ? "Guardando…" : "Guardar"}</button>
          </div>
        </form>
      </motion.div>
    </motion.div>
  );
}

export default function MantenimientoPage() {
  return <Registros pagina="mantenimiento" />;
}

export function GastosMantenimientoPage() {
  return <Registros pagina="gastos" />;
}
