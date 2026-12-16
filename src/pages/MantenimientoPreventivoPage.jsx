import { useState } from "react";
import SearchBar from "../components/SearchBar/SearchBar";
import { filtrarBusqueda } from "../utils/buscar.mjs";
import { ESTADOS, COLORES, kms, useMantenimientoPreventivo } from "../components/MantenimientoPreventivo/estados";
import "./NominaPage.css";

// MANTENIMIENTO PREVENTIVO (usuario, 2026-12-16): qué tan cerca está cada unidad
// propia de su mantenimiento, por km. Solo consulta: el mantenimiento se registra
// en Mantenimiento y los km llegan de los reportes de viaje.

const COLUMNAS = ["No. Eco", "Estado", "Placas", "Unidad", "Recorrido", "Límite + margen", "Km actual", "Último preventivo"];
const LEYENDA = {
  verde: "Verde: del límite a la mitad del margen",
  naranja: "Naranja: segunda mitad del margen",
  rojo: "Rojo: pasó el margen",
};
const fechaLegible = (iso) => (iso ? iso.split("-").reverse().join("/") : "");

function Nota({ u }) {
  if (u.estado === "revisar") {
    return <span className="mp-nota">El km de su último preventivo no cuadra con sus reportes de viaje. Corrige el que esté mal.</span>;
  }
  if (!u.revisar.length) return null;
  return <span className="mp-nota">No se contaron lecturas imposibles. Corrige el km de: {u.revisar.join(", ")}</span>;
}

export default function MantenimientoPreventivoPage() {
  const { unidades, error } = useMantenimientoPreventivo();
  const [busqueda, setBusqueda] = useState("");

  if (error) {
    return (
      <div className="nomina-container">
        <div className="error-box" role="alert">
          <h2 className="error-title">No se pudo cargar el mantenimiento preventivo</h2>
          <p className="error-text">{error} Recarga la página para intentarlo de nuevo.</p>
        </div>
      </div>
    );
  }

  const visibles = filtrarBusqueda((unidades ?? []).map((u) => ({ ...u, texto: ESTADOS[u.estado] })), busqueda);

  return (
    <div className="nomina-container">
      <header>
        <h1 className="noeco-title">Mantenimiento preventivo</h1>
        <p className="cp-lead">
          Kilómetros de cada unidad desde su último preventivo, según el odómetro de sus reportes de viaje.
        </p>
        <ul className="mp-leyenda" aria-label="Código de colores">
          {COLORES.map((c) => <li key={c} className={`mp-${c}`}>{LEYENDA[c]}</li>)}
        </ul>
      </header>

      <div className="np-search">
        <SearchBar value={busqueda} onChange={setBusqueda} placeholder="Buscar por No. Eco, placas, tipo o estado…" />
      </div>

      <div className="toolbar">
        <div className="np-resumen" aria-live="polite">
          {unidades === null ? "Cargando…" : `${visibles.length} ${visibles.length === 1 ? "unidad" : "unidades"}`}
        </div>
      </div>

      <div className="table-responsive tabla-cabecera-fija" role="region" aria-label="Estado de las unidades" tabIndex={0}>
        <table className="nomina-table">
          <thead>
            <tr>{COLUMNAS.map((c) => <th key={c} scope="col">{c}</th>)}</tr>
          </thead>
          <tbody>
            {visibles.length === 0 ? (
              <tr><td colSpan={COLUMNAS.length} className="np-vacio">
                {unidades === null ? "Cargando unidades…"
                  : busqueda ? "Ninguna unidad coincide con la búsqueda." : "Aún no hay unidades en Catálogos."}
              </td></tr>
            ) : visibles.map((u) => (
              <tr key={u.id} className={`mp-${u.estado}`}>
                <td><strong>{u.no_eco}</strong></td>
                <td><span className="mp-etiqueta">{ESTADOS[u.estado]}</span><Nota u={u} /></td>
                <td translate="no">{u.placas}</td>
                <td>{u.unidad}<span className="mp-sub">{u.tipo}</span></td>
                <td><strong>{kms(u.recorrido)}</strong></td>
                <td>{u.limite == null ? "—" : <>{kms(u.limite)}<span className="mp-sub">+ {kms(u.margen)}</span></>}</td>
                <td>{kms(u.km_actual)}</td>
                <td>{kms(u.km_mantenimiento)}<span className="mp-sub">{fechaLegible(u.fecha_mantenimiento)}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
