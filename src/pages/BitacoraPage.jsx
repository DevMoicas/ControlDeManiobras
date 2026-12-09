import { Fragment, useState, useEffect, useMemo, useRef, useCallback } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { apiClient } from "../api/apiClient";
import FiltrosLista, { conValor } from "../components/FiltrosLista/FiltrosLista";
import SearchBar from "../components/SearchBar/SearchBar";
import { useAlerta } from "../components/Alertas/Alertas";
import "./NominaPage.css";
import "./FacturacionPage.css";
import "./FinanzasCaptura.css";

// BITÁCORA (usuario, 2026-12-07): cada alta, cambio y baja de cualquier tabla,
// con quién y cuándo, para saber qué pasó (nació de la factura S 1665, que
// estaba cancelada sin rastro de por qué). La escribe un trigger en la base
// (api/bitacora.py); aquí solo se consulta. Solo administradores: la ruta va
// con requireAdmin y la API responde 403 a los demás.
// De 100 en 100 como Facturación: búsqueda y fechas las aplica el servidor.

const ACCIONES = [["", "Todas"], ["UPDATE", "Cambios"], ["INSERT", "Altas"], ["DELETE", "Bajas"]];
const COLUMNAS = 7;

const fechaHora = (iso) => new Date(iso).toLocaleString("es-MX", {
  timeZone: "America/Mexico_City", dateStyle: "short", timeStyle: "medium",
});
const valor = (v) => (v == null || v === "" ? "vacío" : typeof v === "object" ? JSON.stringify(v) : String(v));
// En el resumen de la fila, corto; el valor entero sale al desplegarla.
const corto = (v) => { const t = valor(v); return t.length > 60 ? `${t.slice(0, 60)}…` : t; };
// 'bd:<rol>' = sin usuario de la app: un script, una migración o el admin de Django.
const usuario = (u) => (u.startsWith("bd:") ? `Sistema (${u.slice(3)})` : u);

const traerPagina = (filtros, page) =>
  apiClient.get(`/bitacora/?${new URLSearchParams(conValor({ ...filtros, page }))}`);

function Resumen({ b }) {
  if (b.accion !== "Cambio") {
    const n = b.cambios.length;
    return <span className="fc-pendiente">{n} {n === 1 ? "campo" : "campos"}</span>;
  }
  const [primero, ...resto] = b.cambios;
  if (!primero) return "—";
  return (
    <>
      {primero.campo}: {corto(primero.antes)} → {corto(primero.despues)}
      {resto.length > 0 && <span className="fc-pendiente"> y {resto.length} más</span>}
    </>
  );
}

export default function BitacoraPage() {
  const alerta = useAlerta();
  const [filas, setFilas] = useState([]);
  const [total, setTotal] = useState(0);
  const [siguiente, setSiguiente] = useState(null);
  const [loading, setLoading] = useState(true);
  const [cargandoMas, setCargandoMas] = useState(false);
  const [error, setError] = useState(null);
  const [busqueda, setBusqueda] = useState("");
  const [buscar, setBuscar] = useState("");
  const [fechas, setFechas] = useState({});
  const [accion, setAccion] = useState("");
  const [abierto, setAbierto] = useState(null);
  const ultima = useRef(0); // al teclear salen varias peticiones: solo vale la última

  useEffect(() => {
    const t = setTimeout(() => setBuscar(busqueda.trim()), 350);
    return () => clearTimeout(t);
  }, [busqueda]);

  const filtros = useMemo(() => ({ search: buscar, ...fechas, accion }), [buscar, fechas, accion]);

  const cargar = useCallback(async () => {
    const yo = ++ultima.current;
    setLoading(true);
    setError(null);
    try {
      const data = await traerPagina(filtros, 1);
      if (yo !== ultima.current) return;
      setFilas(data.results);
      setTotal(data.count);
      setSiguiente(data.next ? 2 : null);
    } catch (err) {
      if (yo === ultima.current) setError(err.message);
    } finally {
      if (yo === ultima.current) setLoading(false);
    }
  }, [filtros]);

  useEffect(() => { cargar(); }, [cargar]);

  const cargarMas = async () => {
    if (!siguiente || cargandoMas || loading) return;
    const yo = ultima.current;
    setCargandoMas(true);
    try {
      const data = await traerPagina(filtros, siguiente);
      if (yo !== ultima.current) return;
      setFilas((prev) => [...prev, ...data.results]);
      setSiguiente(data.next ? siguiente + 1 : null);
    } catch (err) {
      alerta({ tipo: "error", msg: err.message || "No se pudieron cargar más registros." });
    } finally {
      setCargandoMas(false);
    }
  };
  const alBajar = (e) => {
    const t = e.currentTarget;
    if (t.scrollTop + t.clientHeight >= t.scrollHeight - 300) cargarMas();
  };

  if (error) {
    return (
      <div className="nomina-container">
        <div className="error-box">
          <h2 className="error-title">No se pudo cargar la bitácora</h2>
          <p className="error-text">{error} Recarga la página para intentarlo de nuevo.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="nomina-container">
      <div className="np-search">
        <SearchBar value={busqueda} onChange={setBusqueda}
          placeholder="Buscar por usuario, módulo, factura, folio o cualquier dato del registro…" />
      </div>

      <FiltrosLista endpoint="/bitacora/" soloFechas conAnio filtros={fechas} onChange={setFechas} />

      <div className="toolbar">
        <div className="fc-filtro" role="group" aria-label="Tipo de movimiento">
          {ACCIONES.map(([v, texto]) => (
            <button key={texto} type="button" aria-pressed={accion === v}
              className={accion === v ? "activo" : ""} onClick={() => setAccion(v)}>{texto}</button>
          ))}
        </div>
        <div className="np-resumen" aria-live="polite">
          {loading ? "Buscando…" : `${total} ${total === 1 ? "movimiento" : "movimientos"}`}
        </div>
      </div>

      <div className="table-responsive tabla-cabecera-fija" onScroll={alBajar}
        role="region" aria-label="Movimientos de la bitácora" tabIndex={0}>
        <table className="nomina-table cp-historial">
          <thead>
            <tr>
              <th aria-label="Detalle" />
              <th>Fecha y hora</th><th>Usuario</th><th>Movimiento</th><th>Módulo</th>
              <th>Registro</th><th>Qué cambió</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={COLUMNAS} className="np-vacio">Cargando bitácora…</td></tr>
            ) : filas.length === 0 ? (
              <tr><td colSpan={COLUMNAS} className="np-vacio">No hay movimientos con estos filtros.</td></tr>
            ) : filas.map((b) => (
              <Fragment key={b.id}>
                <tr>
                  <td>
                    <button type="button" className="fc-accion" aria-expanded={abierto === b.id}
                      aria-label={`Detalle del movimiento del ${fechaHora(b.fecha)}`}
                      onClick={() => setAbierto(abierto === b.id ? null : b.id)}>
                      {abierto === b.id ? <ChevronDown size={14} aria-hidden="true" />
                        : <ChevronRight size={14} aria-hidden="true" />}
                    </button>
                  </td>
                  <td className="fc-total">{fechaHora(b.fecha)}</td>
                  <td translate="no">{usuario(b.usuario)}</td>
                  <td>{b.accion}</td>
                  <td>{b.modulo}</td>
                  <td>{b.referencia || `#${b.registro}`}</td>
                  <td><Resumen b={b} /></td>
                </tr>
                {abierto === b.id && (
                  <tr className="cp-detalle">
                    <td colSpan={COLUMNAS}>
                      <ul>
                        {b.cambios.map((c) => (
                          <li key={c.campo}>
                            <strong>{c.campo}</strong>:{" "}
                            {b.accion === "Cambio" ? <>{valor(c.antes)} → {valor(c.despues)}</>
                              : valor(b.accion === "Baja" ? c.antes : c.despues)}
                          </li>
                        ))}
                      </ul>
                      <p className="fc-pendiente">{b.modulo} · registro #{b.registro}</p>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
            {cargandoMas && (
              <tr><td colSpan={COLUMNAS} className="np-vacio">Cargando más…</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
