import { useState, useEffect, useRef } from "react";
import { RotateCcw, Plus, Upload, Save, X } from "lucide-react";
import { apiClient } from "../api/apiClient";
import CampoFecha from "../components/CampoFecha/CampoFecha";
import { aBackend } from "../components/CeldaEditable/fechaCelda.mjs";
import { useAlerta } from "../components/Alertas/Alertas";
import { useAutoRefresco } from "../hooks/useAutoRefresco";
import { useConfirmacion } from "../components/Confirmacion/Confirmacion";
import "./NominaPage.css";
import "./FacturacionPage.css";
import "./FinanzasCaptura.css";

// COMPENSACIÓN (usuario, 2026-10-22).
// Arriba, los PAGOS tal como llegaron al banco: se leen del CSV de movimientos
// (o se capturan a mano), se revisan en una lista y se guardan con "Guardar
// pagos". Su monto es lo que suma la Cobranza. Debajo, los pagos guardados que
// aún tienen algo por aplicar, numerados del más viejo al más reciente.
// Abajo se reparte cada pago a mano en abonos, uno por factura. Al cubrir el
// total de una factura, el backend la marca cobrada con la fecha y la clave
// del pago: es la única vía al cobro.

const moneda = (v) => (v == null ? "—" :
  Number(v).toLocaleString("es-MX", { style: "currency", currency: "MXN" }));
const fechaLegible = (iso) => (iso ? String(iso).slice(0, 10).split("-").reverse().join("/") : "");
const centavos = (v) => Math.round(Number(v || 0) * 100);
const porAplicarDe = (p) => (centavos(p.monto) - centavos(p.aplicado)) / 100;
// El formato que pidió el usuario, tal cual: Folio / emisión / RFC / cliente / saldo.
// "Saldo" aquí es lo que vale la factura (su total).
const linea = (f) => [`${f.serie} ${f.folio}`.trim(), fechaLegible(f.fecha_emision) || "Sin XML",
  f.rfc || "—", f.nombre || "—", moneda(f.total)].join(" / ");
const motivoNoAbonable = (f) => (f.estado !== "activa" ? "Cancelada" : f.total == null ? "Sin XML" : null);
const mensajeError = (err, otro) => (err.message?.startsWith("HTTP 400")
  ? "Revisa los datos: falta algo o hay un valor no válido." : err.message || otro);

const MANUAL_VACIO = { fecha: null, hora: "", monto: "", clave_rastreo: "", referencia: "", cta_ordenante: "", banco: "", rfc: "" };
// La hora del pago es opcional (usuario, 2026-12-09): del CSV o capturada a mano.
const fechaYHora = (p) => (p.hora ? `${fechaLegible(p.fecha)} ${String(p.hora).slice(0, 5)}` : fechaLegible(p.fecha));

// La factura abierta y, debajo, las abonadas en esta visita (`historial`):
// estas no se anuncian al lector de pantalla, solo la abierta.
function ResumenFactura({ titulo, factura, abonos, onCancelar, historial = false }) {
  const noAbonable = motivoNoAbonable(factura);
  // El servidor dice cuáles: admin, todos; los demás, solo los que registraron.
  const conCancelar = abonos.some((a) => a.puede_cancelar);
  return (
    <div className="cp-resumen" aria-live={historial ? undefined : "polite"}>
      <h3>{titulo}</h3>
      <dl>
        <div><dt>Folio</dt><dd>{`${factura.serie} ${factura.folio}`}</dd></div>
        <div><dt>Emisión</dt><dd>{fechaLegible(factura.fecha_emision) || "—"}</dd></div>
        <div><dt>RFC</dt><dd>{factura.rfc || "—"}</dd></div>
        <div><dt>Cliente</dt><dd>{factura.nombre || "—"}</dd></div>
        <div><dt>Total</dt><dd>{moneda(factura.total)}</dd></div>
        {Number(factura.notas) > 0 && <div><dt>Notas de crédito</dt><dd>{moneda(-factura.notas)}</dd></div>}
        <div><dt>Abonado</dt><dd>{moneda(factura.abonado)}</dd></div>
        <div><dt>Saldo pendiente</dt><dd>{moneda(factura.saldo_pendiente)}</dd></div>
        <div><dt>Estado</dt><dd>{noAbonable
          || (factura.fecha_cobro ? `Cobrada el ${fechaLegible(factura.fecha_cobro)}` : "Por cobrar")}</dd></div>
      </dl>
      {abonos.length > 0 && (
        <div className="table-responsive">
          <table className="nomina-table">
            <thead>
              <tr><th>Parcialidad</th><th>Fecha del pago</th><th>Abonado</th><th>Banco</th><th>Clave de rastreo</th>
                {conCancelar && <th />}</tr>
            </thead>
            <tbody>
              {abonos.map((a) => (
                <tr key={a.id} className={a.estado === "cancelada" ? "cp-cancelado" : undefined}>
                  <td>{a.parcialidad}</td>
                  <td>{fechaLegible(a.fecha)}</td>
                  <td className="fc-total">{moneda(a.monto)}</td>
                  <td>{a.banco_nombre}</td>
                  <td>{a.clave_rastreo}</td>
                  {conCancelar && (
                    <td>{a.estado !== "activa" ? "Cancelado" : a.puede_cancelar && (
                      <button type="button" className="fc-accion btn-cancelar-app" onClick={() => onCancelar(a)}
                          aria-label={`Cancelar abono, parcialidad ${a.parcialidad} de ${factura.serie} ${factura.folio}`}>Cancelar</button>
                    )}</td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function CompensacionPage() {
  const alerta = useAlerta();
  const preguntar = useConfirmacion();
  const archivoRef = useRef(null);
  const [acceso, setAcceso] = useState(null);
  const [bancos, setBancos] = useState([]);
  const [clientes, setClientes] = useState([]);

  // Pagos leídos o capturados que aún NO se guardan. Se pierden al salir.
  const [borrador, setBorrador] = useState([]);
  const [manual, setManual] = useState(MANUAL_VACIO);
  const [leyendo, setLeyendo] = useState(false);
  const [guardandoPagos, setGuardandoPagos] = useState(false);
  // Los que no se guardaron por tener una clave ya registrada: resumen arriba
  // de "Por guardar" en vez de un aviso genérico (usuario, 2026-12-10).
  const [repetidos, setRepetidos] = useState([]);
  // Pagos guardados con algo por aplicar, del más viejo al más reciente.
  const [porAplicar, setPorAplicar] = useState([]);

  const [pagoId, setPagoId] = useState("");
  const [busqueda, setBusqueda] = useState("");
  const [consulta, setConsulta] = useState("");
  const [resultados, setResultados] = useState([]);
  const [abierto, setAbierto] = useState(false);
  const [factura, setFactura] = useState(null);
  const [cantidad, setCantidad] = useState("");
  const [parcialidad, setParcialidad] = useState("");
  const [abonos, setAbonos] = useState([]);
  // Las facturas abonadas en esta visita, la última arriba (usuario, 2026-12-09):
  // un historial a la vista para detectar errores al momento. Solo en memoria:
  // se pierde al salir de la página, al cambiar de pago o al completarlo
  // (cambiarPago). [{ factura, abonos }]
  const [historial, setHistorial] = useState([]);
  const [vuelta, setVuelta] = useState(0);
  // El resumen de lo abonado es del PAGO en curso (usuario, 2026-12-09): se
  // borra al cambiar de pago o al completarlo (sale de la lista y se deselecciona).
  const cambiarPago = (id) => {
    if (String(id) !== String(pagoId)) setHistorial([]);
    setPagoId(id);
  };
  const releerFacturas = () => setVuelta((v) => v + 1);
  const [guardando, setGuardando] = useState(false);

  const cargarPorAplicar = () => apiClient.get("/pagos/por-aplicar/")
    .then((d) => { setPorAplicar(d || []); return d || []; })
    .catch(() => { setPorAplicar([]); return []; });

  useEffect(() => {
    apiClient.get("/facturas/acceso/").then((a) => {
      setAcceso(a);
      if (!a?.ver) return;
      apiClient.get("/pagos/bancos/").then(setBancos).catch(() => setBancos([]));
      apiClient.get("/facturas/clientes/").then(setClientes).catch(() => setClientes([]));
      cargarPorAplicar();
    }).catch(() => setAcceso({ ver: false }));
  }, []);

  useEffect(() => {
    const t = setTimeout(() => setConsulta(busqueda.trim()), 300);
    return () => clearTimeout(t);
  }, [busqueda]);

  const pago = porAplicar.find((p) => String(p.id) === String(pagoId)) ?? null;

  // Busca en las facturas sin liquidar (las liquidadas salen del selector,
  // usuario 2026-12-09); con un pago elegido, solo las de su RFC. Una respuesta
  // vieja no pisa a la nueva: mismo patrón que FolioSelector. `vuelta` la repite
  // cuando alguien (aquí u otra persona) abona o cancela: la lista va al día.
  const rfcFiltro = pago?.rfc ?? "";
  useEffect(() => {
    if (!abierto || factura || (!consulta && !rfcFiltro)) { setResultados([]); return; }
    let vigente = true;
    const p = new URLSearchParams();
    if (consulta) p.set("search", consulta);
    if (rfcFiltro) p.set("rfc", rfcFiltro);
    p.set("pendientes", "1");
    apiClient.get(`/facturas/buscar-compensacion/?${p}`)
      .then((d) => { if (vigente) setResultados(d || []); })
      .catch(() => { if (vigente) setResultados([]); });
    return () => { vigente = false; };
  }, [abierto, factura, consulta, rfcFiltro, vuelta]);

  // ── Pagos: CSV, captura manual y guardado ────────────────────────────────
  // Por fecha y, dentro del día, por hora (los sin hora al final).
  const orden = (p) => `${p.fecha} ${p.hora || "99"}`;
  const agregarAlBorrador = (nuevos) => setBorrador((prev) => [...prev, ...nuevos]
    .sort((a, b) => orden(a).localeCompare(orden(b))));

  const leerCsv = async (e) => {
    const archivo = e.target.files?.[0];
    e.target.value = ""; // permite volver a elegir el mismo archivo
    if (!archivo) return;
    const datos = new FormData();
    datos.append("archivo", archivo);
    setLeyendo(true);
    try {
      const r = await apiClient.upload("/pagos/leer-csv/", datos);
      // Repetidos: ya guardados o ya en la lista. No entran.
      const enLista = new Set(borrador.map((p) => p.clave_rastreo).filter(Boolean));
      const nuevos = r.pagos.filter((p) => !p.repetido && !enLista.has(p.clave_rastreo));
      agregarAlBorrador(nuevos.map((p) => ({ ...p, clave: `csv-${p.clave_rastreo}` })));
      const repetidos = r.pagos.length - nuevos.length;
      const partes = [`${nuevos.length} ${nuevos.length === 1 ? "pago nuevo" : "pagos nuevos"} en la lista`];
      if (repetidos) partes.push(`${repetidos} ya registrados (misma clave de rastreo)`);
      if (r.omitidos) partes.push(`${r.omitidos} movimientos que no son pagos`);
      alerta({ tipo: r.errores.length ? "aviso" : "exito",
        msg: `${partes.join(", ")}.${r.errores.length ? ` ${r.errores.join(" ")}` : ""}` });
    } catch (err) {
      alerta({ tipo: "error", msg: err.message || "No se pudo leer el CSV." });
    } finally {
      setLeyendo(false);
    }
  };

  const agregarManual = () => {
    const falta = !manual.fecha ? "la fecha" : !(Number(manual.monto) > 0) ? "el monto"
      : !bancos.includes(manual.banco) ? "un banco de la lista" : null;
    if (falta) { alerta({ tipo: "aviso", msg: `Falta ${falta}.` }); return; }
    if (manual.clave_rastreo && borrador.some((p) => p.clave_rastreo === manual.clave_rastreo)) {
      alerta({ tipo: "aviso", msg: "Esa clave de rastreo ya está en la lista." });
      return;
    }
    const cliente = clientes.find((c) => c.rfc === manual.rfc);
    agregarAlBorrador([{
      clave: `manual-${Date.now()}`, fecha: aBackend(manual.fecha), hora: manual.hora || null, monto: manual.monto,
      clave_rastreo: manual.clave_rastreo, referencia: manual.referencia, cta_ordenante: manual.cta_ordenante,
      banco: manual.banco, rfc: manual.rfc, nombre: cliente?.nombre ?? "", manual: true,
    }]);
    setManual(MANUAL_VACIO);
  };

  const guardarPagos = async () => {
    setGuardandoPagos(true);
    setRepetidos([]);
    try {
      // postAnidado: post() aplana las listas de objetos a [] (sanitizarPayload).
      // Los campos van uno a uno y el backend los valida todos.
      const r = await apiClient.postAnidado("/pagos/guardar/", { pagos: borrador.map((p) => ({
        fecha: p.fecha, hora: p.hora || null, monto: p.monto, clave_rastreo: p.clave_rastreo,
        referencia: p.referencia, cta_ordenante: p.cta_ordenante, banco: p.banco, rfc: p.rfc, nombre: p.nombre })) });
      const claves = new Set(r.repetidos);
      setRepetidos(borrador.filter((p) => claves.has(p.clave_rastreo)));
      setBorrador([]);
      cargarPorAplicar();
      if (r.guardados) {
        alerta({ tipo: "exito", msg: `${r.guardados} ${r.guardados === 1 ? "pago guardado" : "pagos guardados"}.` });
      }
    } catch (err) {
      alerta({ tipo: "error", msg: mensajeError(err, "No se pudieron guardar los pagos.") });
    } finally {
      setGuardandoPagos(false);
    }
  };

  const cancelarPago = async (p) => {
    if (!await preguntar({
      titulo: "Cancelar pago",
      mensaje: "Se cancelan también todos sus abonos y deja de contar en la cobranza. Las facturas que cubría vuelven a quedar sin cobrar. No se borra.",
      dato: `${fechaYHora(p)} · ${p.nombre || "Sin cliente"} · ${moneda(p.monto)}`,
      accion: "Cancelar pago",
      peligro: true,
    })) return;
    try {
      await apiClient.post(`/pagos/${p.id}/cancelar/`, {});
      alerta({ tipo: "exito", msg: "Pago cancelado." });
      if (String(p.id) === String(pagoId)) cambiarPago("");
      cargarPorAplicar();
      if (factura) refrescarFactura(factura.id);
    } catch (err) {
      alerta({ tipo: "error", msg: err.message || "No se pudo cancelar el pago." });
    }
  };

  // ── Abonos ───────────────────────────────────────────────────────────────
  // La lista viene paginada ({ results }): leída como arreglo, la tabla de abonos
// (y su Cancelar) nunca salía. ponytail: una factura no llega a 60 abonos.
const traerAbonos = (id) => apiClient.get(`/abonos/?factura=${id}`)
    .then((d) => d?.results ?? d ?? []).catch(() => []);
  const cargarAbonos = (id) => traerAbonos(id).then((lista) => { setAbonos(lista); return lista; });

  // `arriba`: recién abonada, sube al principio. Sin él solo se actualiza si ya estaba.
  const alHistorial = (f, lista, arriba = false) => setHistorial((prev) => (arriba
    ? [{ factura: f, abonos: lista }, ...prev.filter((h) => h.factura.id !== f.id)]
    : prev.map((h) => (h.factura.id === f.id ? { factura: f, abonos: lista } : h))));

  // ponytail: refresca la factura abierta, no las del historial; esas se
  // actualizan al volver a abonarles o al cancelar un abono desde ellas.
  const refrescarFactura = async (id) => {
    const [lista, d] = await Promise.all([
      cargarAbonos(id),
      apiClient.get(`/facturas/buscar-compensacion/?search=${encodeURIComponent(`${factura.serie} ${factura.folio}`)}`)
        .catch(() => []),
    ]);
    const f = (d || []).find((x) => x.id === id);
    if (f) { setFactura(f); alHistorial(f, lista); }
  };

  // Lo que guarde otra persona: los pagos por aplicar y, si hay una factura
  // abierta, su saldo y sus abonos. El borrador no se toca: es solo de aquí.
  useAutoRefresco("finanzas", () => {
    cargarPorAplicar();
    releerFacturas();
    if (factura) refrescarFactura(factura.id);
  }, { query: "de=pago,abono,factura", activo: Boolean(acceso?.ver) });

  const elegir = (f) => {
    setFactura(f);
    setBusqueda(linea(f));
    // Lo que falta por pagar (usuario, 2026-12-10): el total si no tiene abonos.
    // Editable, para las parcialidades. Sin XML no hay saldo: queda vacía.
    setCantidad(f.saldo_pendiente > 0 ? String(f.saldo_pendiente) : "");
    setParcialidad(String(f.siguiente_parcialidad));
    setAbierto(false);
    cargarAbonos(f.id);
    // Sin pago elegido (o de otro cliente): el más viejo del mismo RFC.
    if (!pago || pago.rfc !== f.rfc) {
      const suyo = porAplicar.find((p) => p.rfc && p.rfc === f.rfc);
      if (suyo) cambiarPago(String(suyo.id));
    }
  };

  const restablecer = () => {
    setFactura(null);
    setBusqueda("");
    setCantidad("");
    setParcialidad("");
    setAbonos([]);
  };

  const agregar = async () => {
    const falta = !pago ? "elegir el pago" : !factura ? "elegir la factura"
      : !(Number(cantidad) > 0) ? "la cantidad a abonar" : !(Number(parcialidad) >= 1) ? "la parcialidad" : null;
    if (falta) { alerta({ tipo: "aviso", msg: `Falta ${falta}.` }); return; }
    const noAbonable = motivoNoAbonable(factura);
    if (noAbonable) { alerta({ tipo: "error", msg: `No se puede abonar: ${noAbonable.toLowerCase()}.` }); return; }

    // Pasarse se acepta (usuario, 2026-10-22), pero confirmándolo antes.
    const excesos = [
      centavos(factura.abonado) + centavos(factura.notas) + centavos(cantidad) > centavos(factura.total)
        && `supera el saldo pendiente de la factura (${moneda(factura.saldo_pendiente)})`,
      centavos(pago.aplicado) + centavos(cantidad) > centavos(pago.monto)
        && `supera lo que queda por aplicar del pago (${moneda(porAplicarDe(pago))})`,
    ].filter(Boolean);
    if (excesos.length && !await preguntar({
      titulo: "El abono se pasa",
      mensaje: `Este abono ${excesos.join(" y ")}. ¿Registrarlo de todos modos?`,
      dato: `${factura.serie} ${factura.folio} · ${moneda(cantidad)}`,
      accion: "Registrar abono",
    })) return;

    setGuardando(true);
    try {
      const r = await apiClient.post("/abonos/", {
        pago: pago.id, factura: factura.id, monto: cantidad, parcialidad: Number(parcialidad),
      });
      // El selector se limpia para buscar la siguiente (usuario, 2026-12-10); la
      // recién abonada sigue a la vista en el historial de esta visita.
      restablecer();
      alHistorial(r.factura, await traerAbonos(r.factura.id), true);
      releerFacturas();
      // Un pago ya aplicado entero sale de la lista.
      const lista = await cargarPorAplicar();
      if (!lista.some((p) => p.id === r.pago.id)) cambiarPago("");
      alerta({ tipo: "exito", msg: r.factura.fecha_cobro ? "Abono registrado. La factura quedó cobrada." : "Abono registrado." });
    } catch (err) {
      alerta({ tipo: "error", msg: mensajeError(err, "No se pudo registrar el abono.") });
    } finally {
      setGuardando(false);
    }
  };

  const cancelarAbono = async (a) => {
    if (!await preguntar({
      titulo: "Cancelar abono",
      mensaje: "Se resta de lo abonado a la factura y vuelve a quedar por aplicar en su pago. Si deja de cubrir el total, la factura vuelve a quedar sin cobrar. No se borra.",
      dato: `Parcialidad ${a.parcialidad} · ${moneda(a.monto)}`,
      accion: "Cancelar abono",
      peligro: true,
    })) return;
    try {
      const r = await apiClient.post(`/abonos/${a.id}/cancelar/`, {});
      const lista = await traerAbonos(r.factura.id);
      // Puede venir de una factura del historial: la abierta solo cambia si es esa.
      if (r.factura.id === factura?.id) {
        setFactura(r.factura);
        setParcialidad(String(r.factura.siguiente_parcialidad));
        setAbonos(lista);
      }
      alHistorial(r.factura, lista);
      releerFacturas(); // al cancelar puede volver a quedar con saldo
      cargarPorAplicar();
    } catch (err) {
      alerta({ tipo: "error", msg: err.message || "No se pudo cancelar el abono." });
    }
  };

  if (!acceso) return <div className="nomina-container" />;
  if (!acceso.ver) {
    return (
      <div className="nomina-container">
        <div className="error-box">
          <h2 className="error-title">Sin acceso</h2>
          <p className="error-text">Finanzas es solo para dirección, comercial y administradores.</p>
        </div>
      </div>
    );
  }

  const noAbonable = factura && motivoNoAbonable(factura);
  const numero = (p) => porAplicar.indexOf(p) + 1;

  return (
    <div className="nomina-container">
      <div className="cp-mitades">

        <section className="fz-bloque cp-mitad" aria-labelledby="cp-pago">
          <header>
            <h2 id="cp-pago">Pagos recibidos</h2>
            <input ref={archivoRef} type="file" hidden accept=".csv,text/csv" onChange={leerCsv} />
            <button type="button" className="cp-btn cp-btn--verde" disabled={leyendo}
              onClick={() => archivoRef.current?.click()} title="CSV de movimientos del banco">
              <Upload size={16} /> {leyendo ? "Leyendo…" : "Cargar CSV"}
            </button>
          </header>

          <details className="cp-manual">
            <summary>Capturar un pago a mano</summary>
            <div className="cp-campos">
              <label>Fecha del pago
                <CampoFecha selected={manual.fecha} placeholderText="dd/mm/aaaa"
                  onChange={(d) => setManual((m) => ({ ...m, fecha: d }))} />
              </label>
              <label>Hora del pago
                <input type="time" value={manual.hora}
                  onChange={(e) => setManual((m) => ({ ...m, hora: e.target.value }))} />
              </label>
              <label>Monto del pago
                <input type="number" min="0.01" step="0.01" inputMode="decimal" value={manual.monto}
                  onChange={(e) => setManual((m) => ({ ...m, monto: e.target.value }))} />
              </label>
              <label>Clave de rastreo
                <input value={manual.clave_rastreo} maxLength={50}
                  onChange={(e) => setManual((m) => ({ ...m,
                    clave_rastreo: e.target.value.replace(/[^A-Za-z0-9]/g, "").toUpperCase() }))} />
              </label>
              <label>Referencia
                <input name="referencia" value={manual.referencia} maxLength={40} autoComplete="off" spellCheck={false}
                  onChange={(e) => setManual((m) => ({ ...m,
                    referencia: e.target.value.replace(/[^A-Za-z0-9]/g, "").toUpperCase() }))} />
              </label>
              <label>Cta ordenante
                <input name="cta_ordenante" value={manual.cta_ordenante} maxLength={20} inputMode="numeric"
                  autoComplete="off" spellCheck={false}
                  onChange={(e) => setManual((m) => ({ ...m, cta_ordenante: e.target.value.replace(/\D/g, "") }))} />
              </label>
              {/* Lista con buscador: se escribe y filtra (usuario, 2026-10-22). */}
              <label>Banco
                <input list="cp-bancos" value={manual.banco} placeholder="Escribe para buscar…"
                  onChange={(e) => setManual((m) => ({ ...m, banco: e.target.value }))} />
                <datalist id="cp-bancos">
                  {bancos.map((b) => <option key={b} value={b} />)}
                </datalist>
              </label>
              <label className="cp-ancho">Cliente
                <select value={manual.rfc} onChange={(e) => setManual((m) => ({ ...m, rfc: e.target.value }))}>
                  <option value="">Sin cliente</option>
                  {clientes.map((c) => <option key={c.rfc} value={c.rfc}>{c.nombre} · {c.rfc}</option>)}
                </select>
              </label>
            </div>
            <div className="cp-acciones">
              <button type="button" className="cp-btn" onClick={agregarManual}>
                <Plus size={16} /> Agregar a la lista
              </button>
            </div>
          </details>

          {repetidos.length > 0 && (
            <div className="cp-repetidos" role="status">
              <div className="cp-repetidos-titulo">
                <strong>
                  {repetidos.length === 1 ? "1 pago no se guardó" : `${repetidos.length} pagos no se guardaron`}:
                  su clave de rastreo ya está registrada.
                </strong>
                <button type="button" className="fc-accion" aria-label="Cerrar aviso" onClick={() => setRepetidos([])}>
                  <X size={14} aria-hidden="true" />
                </button>
              </div>
              <ul>
                {repetidos.map((p) => (
                  <li key={p.clave}>
                    {fechaYHora(p)} · {p.nombre || "Sin cliente"} · {moneda(p.monto)} · Clave {p.clave_rastreo}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {borrador.length > 0 && (
            <div className="cp-lista">
              <h3>Por guardar ({borrador.length})</h3>
              <div className="table-responsive cp-scroll5">
                <table className="nomina-table">
                  <thead>
                    <tr><th>Fecha y hora</th><th>Monto</th><th>Cliente</th><th>Banco</th><th>Clave de rastreo</th><th>Referencia</th><th>Cta ordenante</th><th /></tr>
                  </thead>
                  <tbody>
                    {borrador.map((p) => (
                      <tr key={p.clave}>
                        <td>{fechaYHora(p)}</td>
                        <td className="fc-total">{moneda(p.monto)}</td>
                        <td>
                          {p.nombre || "—"}
                          {p.rfc && <span className="cp-sub">{p.rfc}</span>}
                          {!p.manual && !p.cliente_principal && <span className="cp-etiqueta">No coincide con clientes</span>}
                          {!p.manual && p.cliente_principal && p.cliente_principal !== p.nombre &&
                            <span className="cp-sub">≈ {p.cliente_principal}</span>}
                          {!p.manual && !p.rfc_con_facturas && <span className="cp-etiqueta">RFC sin facturas</span>}
                        </td>
                        <td>{p.banco}</td>
                        <td>{p.clave_rastreo}</td>
                        <td>{p.referencia}</td>
                        <td>{p.cta_ordenante}</td>
                        <td>
                          <button type="button" className="fc-accion" aria-label="Quitar de la lista"
                            onClick={() => setBorrador((prev) => prev.filter((x) => x !== p))}>
                            <X size={14} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="cp-acciones">
                <button type="button" className="cp-btn btn-cancelar-app" onClick={() => setBorrador([])}
                  disabled={guardandoPagos}>
                  <RotateCcw size={16} /> Vaciar lista
                </button>
                <button type="button" className="cp-btn primario" onClick={guardarPagos} disabled={guardandoPagos}>
                  <Save size={16} /> {guardandoPagos ? "Guardando…" : "Guardar pagos"}
                </button>
              </div>
            </div>
          )}

          <div className="cp-lista">
            <h3>Pagos por aplicar</h3>
            {porAplicar.length === 0 ? (
              <p className="fz-ayuda">No hay pagos guardados con saldo por aplicar.</p>
            ) : (
              <div className="table-responsive cp-scroll5">
                <table className="nomina-table">
                  <thead>
                    <tr><th>#</th><th>Fecha y hora</th><th>Cliente</th><th>Monto</th><th>Por aplicar</th><th>Clave de rastreo</th>
                      <th>Referencia</th><th>Cta ordenante</th>
                      {acceso.cancelar && <th />}</tr>
                  </thead>
                  <tbody>
                    {porAplicar.map((p, i) => (
                      <tr key={p.id} className={String(p.id) === String(pagoId) ? "cp-elegido" : undefined}>
                        <td>{i + 1}</td>
                        <td>{fechaYHora(p)}</td>
                        <td>{p.nombre || "—"}</td>
                        <td className="fc-total">{moneda(p.monto)}</td>
                        <td className="fc-total">{moneda(porAplicarDe(p))}</td>
                        <td>{p.clave_rastreo}</td>
                        <td>{p.referencia}</td>
                        <td>{p.cta_ordenante}</td>
                        {acceso.cancelar && (
                          <td><button className="fc-accion btn-cancelar-app" onClick={() => cancelarPago(p)}>Cancelar</button></td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>

        <section className="fz-bloque cp-mitad" aria-labelledby="cp-factura">
          <header><h2 id="cp-factura">Abonar a factura</h2></header>

          <div className="cp-campos">
            <label className="cp-ancho">Pago
              <select value={pagoId} disabled={guardando} onChange={(e) => cambiarPago(e.target.value)}>
                <option value="">Elige el pago…</option>
                {porAplicar.map((p) => (
                  <option key={p.id} value={p.id}>
                    {`#${numero(p)} · ${fechaYHora(p)} · ${p.nombre || "Sin cliente"} · por aplicar ${moneda(porAplicarDe(p))}`}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="cp-buscador">
            <input type="search" role="combobox" aria-expanded={abierto && resultados.length > 0}
              aria-controls="cp-resultados" aria-label="Buscar factura"
              placeholder={rfcFiltro ? `Facturas de ${rfcFiltro}: folio o cliente…` : "Buscar por folio, RFC o cliente…"}
              value={busqueda} disabled={guardando}
              onFocus={() => setAbierto(true)}
              onBlur={() => setTimeout(() => setAbierto(false), 150)}
              onKeyDown={(e) => e.key === "Escape" && setAbierto(false)}
              onChange={(e) => { setBusqueda(e.target.value); setFactura(null); setAbonos([]); setAbierto(true); }} />
            {abierto && resultados.length > 0 && (
              <ul id="cp-resultados" role="listbox" className="cp-resultados">
                {resultados.map((f) => (
                  <li key={f.id} role="option" aria-selected={false}>
                    {/* onMouseDown: el blur del input cerraría la lista antes del click. */}
                    <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => elegir(f)}>
                      {linea(f)}
                      {motivoNoAbonable(f) && <span className="cp-etiqueta">{motivoNoAbonable(f)}</span>}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="cp-campos">
            <label>Cantidad a abonar
              <input type="number" min="0.01" step="0.01" inputMode="decimal" value={cantidad}
                disabled={guardando || !factura} onChange={(e) => setCantidad(e.target.value)} />
            </label>
            <label>Parcialidad
              <input type="number" min="1" max="999" step="1" value={parcialidad} disabled={guardando || !factura}
                onChange={(e) => setParcialidad(e.target.value)} />
            </label>
          </div>

          <dl className="cp-mini">
            <div><dt>A abonar</dt><dd>{moneda(cantidad || 0)}</dd></div>
            {/* Del PAGO, no de la factura (usuario, 2026-12-09): lo aplicado de ese
                pago entre todas sus facturas, la otra cara de "Por aplicar". */}
            <div><dt>Ya abonado{pago && ` del pago #${numero(pago)}`}</dt>
              <dd>{pago ? moneda(pago.aplicado) : "—"}</dd></div>
            {pago && <div><dt>Por aplicar del pago #{numero(pago)}</dt><dd>{moneda(porAplicarDe(pago))}</dd></div>}
          </dl>

          <div className="cp-acciones">
            <button type="button" className="cp-btn btn-cancelar-app" onClick={restablecer} disabled={guardando}>
              <RotateCcw size={16} aria-hidden="true" /> Restablecer
            </button>
            <button type="button" className="cp-btn primario" onClick={agregar}
              disabled={guardando || !factura || !pago || Boolean(noAbonable)}>
              <Plus size={16} aria-hidden="true" /> {guardando ? "Guardando…" : "Agregar pago"}
            </button>
          </div>

          {factura && (
            <ResumenFactura titulo="Resumen de la factura" factura={factura} abonos={abonos}
              onCancelar={cancelarAbono} />
          )}
          {historial.filter((h) => h.factura.id !== factura?.id).map((h) => (
            <ResumenFactura key={h.factura.id} historial
              titulo={`${h.factura.serie} ${h.factura.folio} · abonada en esta visita`}
              factura={h.factura} abonos={h.abonos} onCancelar={cancelarAbono} />
          ))}
        </section>

      </div>
    </div>
  );
}
