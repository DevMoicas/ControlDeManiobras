import { useState, useEffect, useCallback } from "react";
import { Upload, RefreshCw } from "lucide-react";
import { apiClient } from "../api/apiClient";
import { useAuthContext } from "../context/AuthContext";
import PlacasSelector from "../components/PlacasSelector/PlacasSelector";
import { useAlerta } from "../components/Alertas/Alertas";
import { useConfirmacion } from "../components/Confirmacion/Confirmacion";
import "./NominaPage.css";
import "./FacturacionPage.css";
import "./FinanzasCaptura.css";
import "./MantenimientoPage.css";
import "./GastosTagPage.css";

// Viajes > Gastos > Gastos TAG (usuario, 2026-11-26). Solo el registro de las
// casetas del CSV del TAG: el backend descarta las repetidas y las de unidades
// ajenas, liga cada caseta a su viaje (reglas en api/casetas_tag.py) y vuelca
// la suma a la columna Tag de Gastos de viaje. Aquí no se captura nada a mano.

const ENDPOINT = "/gastos-tag/";
const LIGADAS = [["", "Todas"], ["si", "Ligadas"], ["no", "Sin ligar"]];
const moneda = (v) => Number(v || 0).toLocaleString("es-MX", { style: "currency", currency: "MXN" });
// La hora del CSV es la de operación, venga de donde venga el navegador.
const enOperacion = (iso, opciones) => new Date(iso).toLocaleString("es-MX", { timeZone: "America/Mexico_City", ...opciones });
const fecha = (iso) => enOperacion(iso, { day: "2-digit", month: "2-digit", year: "numeric" });
const hora = (iso) => enOperacion(iso, { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });

export default function GastosTagPage() {
  const { isAdmin } = useAuthContext();
  const alerta = useAlerta();
  const preguntar = useConfirmacion();
  const [filas, setFilas] = useState([]);
  const [total, setTotal] = useState(0);
  const [pagina, setPagina] = useState(1);
  const [hayMas, setHayMas] = useState(false);
  const [cargando, setCargando] = useState(true);
  const [unidad, setUnidad] = useState("");
  const [ligada, setLigada] = useState("");
  const [subiendo, setSubiendo] = useState(false);
  const [religando, setReligando] = useState(false);
  const [resumen, setResumen] = useState("");

  // Lo más reciente primero (orden del backend). 60 por página: "Ver más" pide
  // la siguiente y la añade al final.
  const cargar = useCallback(async (n = 1) => {
    setCargando(true);
    try {
      const params = new URLSearchParams({ page: n });
      if (unidad) params.set("unidad", unidad);
      if (ligada) params.set("ligada", ligada);
      const data = await apiClient.get(`${ENDPOINT}?${params}`);
      setFilas((prev) => (n === 1 ? data.results : [...prev, ...data.results]));
      setTotal(data.count);
      setHayMas(Boolean(data.next));
      setPagina(n);
    } catch (err) {
      alerta({ tipo: "error", msg: err.message });
    } finally {
      setCargando(false);
    }
  }, [unidad, ligada, alerta]);

  useEffect(() => { cargar(1); }, [cargar]);

  const subir = async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    setSubiendo(true);
    setResumen("");
    try {
      const r = await apiClient.upload(`${ENDPOINT}cargar/`, new FormData(form));
      const partes = [`${r.nuevas} casetas nuevas`, `${r.repetidas} ya estaban`];
      if (r.ajenas.length) partes.push(`ignoradas por no ser unidades propias: ${r.ajenas.join(", ")}`);
      if (r.errores.length) partes.push(`${r.errores.length} renglones no se pudieron leer (${r.errores.slice(0, 3).join("; ")}${r.errores.length > 3 ? "…" : ""})`);
      setResumen(partes.join(" · "));
      form.reset();
      cargar(1);
    } catch (err) {
      alerta({ tipo: "error", msg: err.message });
    } finally {
      setSubiendo(false);
    }
  };

  const religar = async () => {
    setReligando(true);
    try {
      const r = await apiClient.post(`${ENDPOINT}religar/`, {});
      setResumen(r.cambios ? `${r.cambios} casetas cambiaron de viaje.` : "Todo seguía ligado igual.");
      cargar(1);
    } catch (err) {
      alerta({ tipo: "error", msg: err.message });
    } finally {
      setReligando(false);
    }
  };

  const borrar = async (c) => {
    if (!await preguntar({
      titulo: "Borrar caseta",
      mensaje: c.folio ? `Se descuenta del gasto del folio ${c.folio}.` : "Se borra para siempre.",
      dato: `${c.unidad} · ${c.caseta} · ${fecha(c.fecha_hora)} ${hora(c.fecha_hora)}`,
      accion: "Borrar", peligro: true,
    })) return;
    try {
      await apiClient.delete(`${ENDPOINT}${c.id}/`);
      cargar(1);
    } catch (err) {
      alerta({ tipo: "error", msg: err.message });
    }
  };

  const columnas = isAdmin ? 8 : 7;

  return (
    <div className="nomina-container">
      <header>
        <h1 className="noeco-title">Gastos TAG</h1>
        <p className="cp-lead">Casetas pagadas con TAG. Cada una se liga sola a su viaje y suma en la columna Tag de Gastos de viaje.</p>
      </header>

      <div className="toolbar">
        <div className="np-resumen">{total} casetas</div>
        <div className="toolbar-acciones gt-acciones">
          <form className="gt-subir" onSubmit={subir}>
            <label htmlFor="gt-archivo">Archivo CSV del TAG</label>
            <input id="gt-archivo" name="archivo" type="file" accept=".csv,text/csv" required />
            <button type="submit" className="np-btn-calendario" disabled={subiendo}>
              <Upload size={18} aria-hidden="true" /> {subiendo ? "Subiendo…" : "Subir CSV"}
            </button>
          </form>
          <button type="button" className="fc-accion" onClick={religar} disabled={religando}>
            <RefreshCw size={14} aria-hidden="true" /> {religando ? "Ligando…" : "Volver a ligar"}
          </button>
        </div>
      </div>
      <p className="gm-nota gt-resumen" role="status">{resumen}</p>

      <div className="gm-filtros">
        <div className="fz-campo-tipo">Filtrar por unidad
          <PlacasSelector currentValue={unidad} onSelect={(p) => setUnidad(p || "")} />
        </div>
        <div className="fc-filtro" role="group" aria-label="Ligadas a un viaje">
          {LIGADAS.map(([v, t]) => (
            <button key={v} type="button" aria-pressed={ligada === v} className={ligada === v ? "activo" : ""}
              onClick={() => setLigada(v)}>{t}</button>
          ))}
        </div>
        {(unidad || ligada) && (
          <button type="button" className="fc-accion" onClick={() => { setUnidad(""); setLigada(""); }}>Quitar filtros</button>
        )}
      </div>

      <div className="table-responsive">
        <table className="nomina-table">
          <thead>
            <tr>
              <th>Fecha</th><th>Hora</th><th>Unidad</th><th>Caseta</th><th>Carril</th>
              <th>Importe</th><th>Folio</th>{isAdmin && <th aria-label="Acciones" />}
            </tr>
          </thead>
          <tbody>
            {cargando && filas.length === 0 ? (
              <tr><td colSpan={columnas} className="np-vacio">Cargando…</td></tr>
            ) : filas.length === 0 ? (
              <tr><td colSpan={columnas} className="np-vacio">
                {unidad || ligada ? "No hay casetas con estos filtros." : "Aún no se ha subido ningún CSV del TAG."}
              </td></tr>
            ) : filas.map((c) => (
              <tr key={c.id}>
                <td>{fecha(c.fecha_hora)}</td>
                <td style={{ fontVariantNumeric: "tabular-nums" }}>{hora(c.fecha_hora)}</td>
                <td>{c.unidad}</td>
                <td>{c.caseta}</td>
                <td>{c.carril}</td>
                <td className="fc-total">{moneda(c.importe)}</td>
                <td>{c.folio || <span className="gt-sin-ligar">Sin ligar</span>}</td>
                {isAdmin && (
                  <td><button type="button" className="fc-accion btn-cancelar-app" onClick={() => borrar(c)}>Borrar</button></td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {hayMas && (
        <div className="gt-mas">
          <button type="button" className="fc-accion" onClick={() => cargar(pagina + 1)} disabled={cargando}>
            {cargando ? "Cargando…" : "Ver más"}
          </button>
        </div>
      )}
    </div>
  );
}
