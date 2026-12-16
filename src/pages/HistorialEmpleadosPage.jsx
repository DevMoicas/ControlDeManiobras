import { Fragment, useState, useEffect } from "react";
import { Link, useLocation } from "react-router-dom";
import { ArrowLeft, ChevronDown, ChevronRight } from "lucide-react";
import { apiClient } from "../api/apiClient";
import SearchBar from "../components/SearchBar/SearchBar";
import { filtrarBusqueda } from "../utils/buscar.mjs";
import "./NominaPage.css";
import "./FacturacionPage.css";
import "./FinanzasCaptura.css";

// HISTORIAL DE EMPLEADOS (Admin Catálogos; usuario, 2026-12-16): cada ingreso y
// salida de Catálogos > Empleados, para siempre. Lo llena un trigger en la base
// (api/historial_empleados.py); aquí solo se consulta. Solo administradores: la
// ruta va con requireAdmin y la API responde 403 a los demás.

const ESTADOS = { activo: "Activo", salio: "Salió", eliminado: "Eliminado del catálogo" };
const fechaLegible = (iso) => (iso ? iso.split("-").reverse().join("/") : "");

// En la fila va el periodo actual y los anteriores se despliegan debajo, como los
// abonos en Historial de pagos (usuario, 2026-12-16). Solo el primero (el actual) puede seguir abierto: en los
// demás, una fecha vacía es que nunca se capturó.
const filasDe = (e) => e.periodos.map((p, i) => ({
  ...p,
  ingreso: fechaLegible(p.ingreso) || "Sin registrar",
  salida: fechaLegible(p.salida) || (i === 0 && e.estado === "activo" ? "—" : "Sin registrar"),
  estado: i === 0 ? ESTADOS[e.estado] : "Salió",
}));

export default function HistorialEmpleadosPage() {
  const { state } = useLocation(); // la tabla de Catálogos de la que se vino
  const [empleados, setEmpleados] = useState(null);
  const [error, setError] = useState(null);
  const [busqueda, setBusqueda] = useState("");
  const [abierto, setAbierto] = useState(null); // empleado_id desplegado

  useEffect(() => {
    let vigente = true;
    apiClient.get("/historial-empleados/")
      .then((data) => vigente && setEmpleados(data.map((e) => {
        const filas = filasDe(e);
        // `texto` es lo que mira la búsqueda: lo mismo que se ve en pantalla.
        return { ...e, filas, texto: [e.nombre, e.cargo, ...filas.flatMap((f) => [f.ingreso, f.salida, f.estado])].join(" ") };
      })))
      .catch((err) => vigente && setError(err.message));
    return () => { vigente = false; };
  }, []);

  if (error) {
    return (
      <div className="nomina-container">
        <div className="error-box" role="alert">
          <h2 className="error-title">No se pudo cargar el historial</h2>
          <p className="error-text">{error} Recarga la página para intentarlo de nuevo.</p>
        </div>
      </div>
    );
  }

  const ids = new Set(filtrarBusqueda(
    (empleados ?? []).map(({ empleado_id, texto }) => ({ empleado_id, texto })), busqueda,
  ).map((e) => e.empleado_id));
  const visibles = (empleados ?? []).filter((e) => ids.has(e.empleado_id));

  return (
    <div className="nomina-container">
      <header>
        <h1 className="noeco-title">Historial de empleados</h1>
        <p className="cp-lead">
          Se llena solo con las fechas de ingreso y salida que se guardan en Catálogos &gt; Empleados.
        </p>
      </header>

      <div className="np-search">
        <SearchBar value={busqueda} onChange={setBusqueda}
          placeholder="Buscar por nombre, cargo, fecha o estado…" />
      </div>

      <div className="toolbar">
        <div className="np-resumen" aria-live="polite">
          {empleados === null ? "Cargando…"
            : `${visibles.length} ${visibles.length === 1 ? "empleado" : "empleados"}`}
        </div>
        <Link className="np-btn-calendario" to="/home/catalogos" state={state}>
          <ArrowLeft size={18} aria-hidden="true" /> Regresar a Catálogos
        </Link>
      </div>

      <div className="table-responsive tabla-cabecera-fija" role="region"
        aria-label="Historial de ingresos y salidas" tabIndex={0}>
        <table className="nomina-table cp-historial">
          <thead>
            <tr>
              <th scope="col">Empleado</th><th scope="col">Cargo</th><th scope="col">Ingreso</th>
              <th scope="col">Salida</th><th scope="col">Estado</th>
            </tr>
          </thead>
          <tbody>
            {empleados === null ? (
              <tr><td colSpan={5} className="np-vacio">Cargando historial…</td></tr>
            ) : visibles.length === 0 ? (
              <tr><td colSpan={5} className="np-vacio">
                {busqueda ? "Ningún empleado coincide con la búsqueda." : "Aún no hay empleados registrados."}
              </td></tr>
            ) : visibles.map((e) => {
              const [actual, ...anteriores] = e.filas;
              const desplegado = abierto === e.empleado_id;
              return (
                <Fragment key={e.empleado_id}>
                  <tr>
                    <td>
                      <div className="he-nombre">
                        <span className="np-nombre" translate="no">{e.nombre}</span>
                        {anteriores.length > 0 && (
                          <button type="button" className="fc-accion" aria-expanded={desplegado}
                            aria-label={`Periodos anteriores de ${e.nombre}: ${anteriores.length}`}
                            onClick={() => setAbierto(desplegado ? null : e.empleado_id)}>
                            {desplegado ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                            {anteriores.length}
                          </button>
                        )}
                      </div>
                    </td>
                    <td>{e.cargo || "—"}</td>
                    <td>{actual.ingreso}</td>
                    <td>{actual.salida}</td>
                    <td>{actual.estado}</td>
                  </tr>
                  {desplegado && (
                    <tr className="cp-detalle">
                      <td colSpan={5}>
                        <ul>
                          {anteriores.map((p) => (
                            <li key={p.id}>Ingreso {p.ingreso} · Salida {p.salida}</li>
                          ))}
                        </ul>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
