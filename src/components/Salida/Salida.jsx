// Cierre de sesión con animación, para las dos salidas que pide el usuario
// (2026-12-03): el botón "Cerrar sesión" y la expiración por inactividad.
//
// Vive por encima de las rutas (index.jsx) porque el telón tiene que seguir en
// pantalla mientras la app se desmonta y el login se monta debajo.
//
// Orden: 1) baja el telón, 2) con la app ya tapada se hace el logout y se
// navega al login (el mismo código que antes), 3) el telón sigue bajando y
// descubre el login. El paso 2 va con setTimeout y NO esperando a que termine
// la animación: en una pestaña de fondo los frames se congelan y la sesión
// tiene que cerrarse igual.
import { createContext, useCallback, useContext, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { useNavigate } from 'react-router-dom';
import { useAuthContext } from '../../context/AuthContext';
import { salidaMotion, SALIDA_ENTRA_MS } from '../../animations/modalMotion';

const PAUSA_MS = 350; // telón quieto: el login se monta debajo y el texto se lee

const TEXTO = {
  voluntaria: 'Cerrando sesión…',
  inactividad: 'Sesión cerrada por inactividad',
};

const SalidaContext = createContext(null);

/** salir(motivo = 'voluntaria' | 'inactividad', estadoDelLogin?) */
export const useSalida = () => useContext(SalidaContext);

export function SalidaProvider({ children }) {
  const { logout } = useAuthContext();
  const navigate = useNavigate();
  const reducir = useReducedMotion();
  const [motivo, setMotivo] = useState(null); // null = sin telón
  const enCurso = useRef(false);

  const salir = useCallback((tipo = 'voluntaria', estado) => {
    if (enCurso.current) return; // doble clic o inactividad durante la salida
    const cerrar = () => {
      // Sin await, como antes: logout limpia los tokens aunque falle la red.
      logout();
      navigate('/', { replace: true, state: estado });
    };
    // Pestaña oculta: nadie ve la animación y no hay que retrasar nada.
    if (document.hidden) { cerrar(); return; }

    enCurso.current = true;
    setMotivo(tipo);
    setTimeout(() => {
      cerrar();
      setTimeout(() => {
        setMotivo(null);
        enCurso.current = false;
      }, PAUSA_MS);
    }, SALIDA_ENTRA_MS);
  }, [logout, navigate]);

  return (
    <SalidaContext.Provider value={salir}>
      {children}
      <AnimatePresence>
        {motivo && (
          <motion.div
            key="telon"
            role="status"
            aria-live="polite"
            {...(reducir ? salidaMotion.suave : salidaMotion.telon)}
            // DM Sans en línea: el tema de la app la impone con !important y se
            // quita al llegar al login; así el texto no cambia de letra a medias.
            style={{ fontFamily: "'DM Sans', system-ui, sans-serif" }}
            className="fixed inset-0 z-[3000] grid place-items-center border-b-[3px] border-[#5accc7] bg-[#102a43] px-6 text-center"
          >
            <div>
              <p className="text-2xl font-semibold text-white sm:text-3xl">{TEXTO[motivo]}</p>
              <p className="mt-2 text-sm text-[#cfe6e4]">Control de Maniobras</p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </SalidaContext.Provider>
  );
}
