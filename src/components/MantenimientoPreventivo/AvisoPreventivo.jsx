import { AlertTriangle } from "lucide-react";
import "../AlertaVencimiento/AlertaVencimiento.css";
import { ESTADOS, kms } from "./estados";

// La tarjeta de AlertaVencimiento con el color del estado de la unidad.
export default function AvisoPreventivo({ unidad: u }) {
  // Lo que falta para agotar el margen; negativo si ya lo pasó (usuario, 2026-12-16).
  const restante = u.limite + u.margen - u.recorrido;
  return (
    <div className={`av-card mp-aviso mp-${u.estado}`}>
      <p className="av-urgente">
        <AlertTriangle size={16} aria-hidden="true" /> {ESTADOS[u.estado]}
      </p>
      <p className="av-mensaje">
        La unidad <strong>{u.placas} · {u.no_eco}</strong> tiene <strong>{kms(u.km_actual)}</strong> y
        lleva <strong>{kms(u.recorrido)}</strong> desde su último mantenimiento.{" "}
        {restante >= 0 ? <>Le quedan <strong>{kms(restante)}</strong> de margen</>
          : <>Se pasó <strong>{kms(-restante)}</strong> del margen</>}
      </p>
    </div>
  );
}
