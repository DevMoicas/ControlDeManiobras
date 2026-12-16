import { useEffect, useRef, useState } from "react";
import CampoFecha from "./CampoFecha";
import { aDate, aBackend } from "../CeldaEditable/fechaCelda.mjs";

/**
 * CampoFecha para los formularios que se leen con FormData: sustituye a
 * <input name type="date" required defaultValue>. La caja enseña DD/MM/AAAA y
 * el input oculto lleva el YYYY-MM-DD que espera el backend.
 */
export default function CampoFechaForm({ name, inicial = "" }) {
  const [fecha, setFecha] = useState(() => aDate(inicial));
  const oculto = useRef(null);
  // form.reset() no toca el estado de React: se vacía a mano.
  useEffect(() => {
    const form = oculto.current?.form;
    const alVaciar = () => setFecha(aDate(inicial));
    form?.addEventListener("reset", alVaciar);
    return () => form?.removeEventListener("reset", alVaciar);
  }, [inicial]);

  return (
    <>
      <CampoFecha selected={fecha} onChange={setFecha} placeholderText="DD/MM/AAAA" required />
      <input ref={oculto} type="hidden" name={name} value={aBackend(fecha)} />
    </>
  );
}
