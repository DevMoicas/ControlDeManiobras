import { AlertTriangle } from "lucide-react";
import "../AlertaVencimiento/AlertaVencimiento.css";
import { ESTADOS, kms } from "./estados";

// La tarjeta de AlertaVencimiento con el color del estado de la unidad.
export default function AvisoPreventivo({ unidad: u }) {
  return (
    <div className={`av-card mp-aviso mp-${u.estado}`}>
      <p className="av-urgente">
        <AlertTriangle size={16} aria-hidden="true" /> {ESTADOS[u.estado]}
      </p>
      <p className="av-mensaje">
        La unidad <strong>{u.placas} · {u.no_eco}</strong> tiene <strong>{kms(u.km_actual)}</strong> y
        lleva <strong>{kms(u.recorrido)}</strong> desde su último mantenimiento (límite {kms(u.limite)})
      </p>
    </div>
  );
}
