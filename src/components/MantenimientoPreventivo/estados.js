import { useEffect, useState } from "react";
import { apiClient } from "../../api/apiClient";
import "./MantenimientoPreventivo.css";

// Mantenimiento preventivo por km (usuario, 2026-12-16). El estado de cada unidad
// lo calcula el servidor (api/mantenimiento_preventivo.py); aquí solo su texto, en
// orden de urgencia. Los tres colores son además la clase CSS (mp-rojo…).
export const ESTADOS = {
  rojo:         "Margen rebasado",
  naranja:      "Urge mantenimiento",
  verde:        "Toca mantenimiento",
  revisar:      "Revisar kilometraje",
  en_orden:     "En orden",
  sin_registro: "Sin mantenimiento registrado",
  sin_limite:   "Tipo sin límite definido",
};
export const COLORES = ["verde", "naranja", "rojo"];

export const kms = (v) => (v == null ? "—"
  : `${Number(v).toLocaleString("es-MX", { maximumFractionDigits: 0 })} km`);

/** Todas las unidades propias, la más urgente primero. `null` mientras carga. */
export function useMantenimientoPreventivo() {
  const [unidades, setUnidades] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let vigente = true;
    const orden = Object.keys(ESTADOS);
    apiClient.get("/mantenimiento-preventivo/")
      .then((data) => vigente && setUnidades([...data].sort((a, b) =>
        orden.indexOf(a.estado) - orden.indexOf(b.estado) || (b.recorrido ?? 0) - (a.recorrido ?? 0))))
      .catch((err) => vigente && setError(err.message));
    return () => { vigente = false; };
  }, []);
  return { unidades, error };
}
