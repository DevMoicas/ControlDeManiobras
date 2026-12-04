import React, { useState, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { AlertTriangle } from 'lucide-react';
import { useAuthContext } from '../context/AuthContext';
import InactivityModal from '../components/InactivityModal/InactivityModal';
import { pasoSiguiente, ERROR_CODIGO_VACIO } from './mfa.mjs';

const ERROR_USUARIO  = 'El campo de usuario está vacío, ingresa tu nombre de usuario';
const ERROR_PASSWORD = 'El campo de contraseña está vacío, ingresa tu contraseña';

// "Línea de muelle" (rediseño 2026-12-03): la flota de FRABA ocupa el horizonte
// y la tarjeta de acceso se apoya sobre la costura teal. Colores del Diseño
// opcional 1 (temaOpcion1.css); el login vive fuera de .tema-opcion1 (no hay
// sesión), así que lleva los valores aquí. Se turna con "Patio a pantalla
// completa" (ver `turno` más abajo).

const fuenteTitulo = { fontFamily: 'Fraunces, Georgia, serif' };

const fieldError = 'mt-1.5 text-[13px] font-medium text-[#a33e36]';
const etiqueta   = 'mb-1.5 block text-sm font-semibold text-[#17212b]';
const campo =
  'login-campo block w-full rounded-[10px] border border-[#dce4e8] bg-white px-4 py-3 text-[15px] text-[#17212b] caret-[#087e8b] ' +
  'transition-[border-color,box-shadow] placeholder:text-[#687782] hover:border-[#c4d2d8] ' +
  'focus:border-[#087e8b] focus:outline-none focus:ring-4 focus:ring-[#5accc7]/35 ' +
  'disabled:cursor-not-allowed disabled:bg-[#f7f9fa] disabled:text-[#687782]';

// Fotos de la banda: TODAS las imágenes de src/carrousel-images/ (fotos de los
// tractos de FRABA). Basta con copiarlas ahí; sin fotos queda el navy.
// La banda es muy ancha (~2,2:1) y recorta arriba y abajo; el recorte va
// centrado, salvo en las fotos cuyo tractor no está en el centro (por nombre
// de archivo; una foto nueva sin entrada aquí va centrada).
const ENCUADRE = {
  '21-internacional': '50% 82%', // vertical, los tractos están abajo
  '19bd-1': '50% 30%',           // centrada cortaba la cabina
};
const fotosTrailers = Object.entries(
  import.meta.glob('../carrousel-images/*.{jpg,jpeg,png,webp,avif,JPG,JPEG,PNG}', {
    eager: true, import: 'default',
  })
).map(([ruta, src]) => ({
  src,
  encuadre: ENCUADRE[ruta.split('/').pop().replace(/\.\w+$/, '')] || '50% 50%',
}));
const CADA_MS = 3000;
const CLAVE_DISENO = 'login-diseno'; // último diseño mostrado (se turnan)

// Fundido lento entre fotos de la flota en blanco y negro. Decorativo (alt
// vacío). Con movimiento reducido se queda en la primera. Sin botón de pausa
// por decisión del usuario (2026-12-03), aunque las pautas web lo piden para
// movimiento automático de más de 5 s.
const FotosFlota = () => {
  const [actual, setActual] = useState(0);
  useEffect(() => {
    if (fotosTrailers.length < 2) return undefined;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return undefined;
    const t = setInterval(() => setActual((i) => (i + 1) % fotosTrailers.length), CADA_MS);
    return () => clearInterval(t);
  }, []);
  if (!fotosTrailers.length) return null;
  const n = fotosTrailers.length;
  // Solo la anterior (se desvanece), la actual y la siguiente (ya descargada
  // para cuando le toque): abrir el login no baja todas las fotos de golpe.
  const montadas = new Set([(actual + n - 1) % n, actual, (actual + 1) % n]);
  return (
    // isolate: el z-index de las fotos queda dentro de este bloque; sin él
    // tapaban el degradado y el título de la banda.
    <div aria-hidden className="absolute inset-0 isolate">
      {/* La anterior se queda opaca DEBAJO mientras la actual aparece encima:
          fundiendo las dos a la vez la banda se oscurecía a media transición. */}
      {fotosTrailers.map(({ src, encuadre }, i) => montadas.has(i) && (
        <img
          key={src}
          src={src}
          alt=""
          decoding="async"
          style={{ objectPosition: encuadre }}
          className={`absolute inset-0 h-full w-full object-cover grayscale brightness-[0.82] contrast-[1.05] ${
            i === actual
              ? 'z-[2] opacity-100 transition-opacity duration-[1600ms] ease-out motion-reduce:transition-none'
              : i === (actual + n - 1) % n ? 'z-[1] opacity-100' : 'opacity-0'
          }`}
        />
      ))}
    </div>
  );
};

const LoginPage = () => {
  const navigate    = useNavigate();
  const location    = useLocation();
  const { login }   = useAuthContext();

  // El timer de inactividad cierra la sesión y redirige aquí con este flag.
  // ponytail: se lee una sola vez al montar; un F5 sobre el login volvería a
  // mostrarlo porque el state sigue en el historial. Es cosmético — si molesta,
  // limpiarlo con navigate(location.pathname, { replace: true, state: null }).
  const [sesionCaducada, setSesionCaducada] = useState(
    () => Boolean(location.state?.sesionCaducada)
  );

  const [username, setUsuario]       = useState('');
  const [password, setPassword]      = useState('');
  // Segundo factor: solo aparece cuando el backend lo pide (9.1 fase 1), es decir
  // únicamente a quien ya tiene un dispositivo TOTP dado de alta.
  const [otp, setOtp]                 = useState('');
  const [pedirCodigo, setPedirCodigo] = useState(false);
  // Casilla del equipo de confianza. Desmarcada por defecto (decisión 4): los
  // operadores entran desde equipos compartidos del patio y confiar por defecto
  // le regalaría el salto de MFA al siguiente que se siente.
  const [recordarEquipo, setRecordarEquipo] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({ username: '', password: '', otp: '' });
  const [apiError, setApiError]       = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const [failedAttempts, setFailedAttempts] = useState(0);
  const [lockoutEndTime, setLockoutEndTime] = useState(null);
  const [alertConfig, setAlertConfig]       = useState(null);
  const [remainingTime, setRemainingTime]   = useState(0);

  useEffect(() => {
    let interval;
    if (lockoutEndTime) {
      interval = setInterval(() => {
        const now      = new Date().getTime();
        const distance = lockoutEndTime - now;

        if (distance <= 0) {
          clearInterval(interval);
          setLockoutEndTime(null);
          setRemainingTime(0);
        } else {
          setRemainingTime(Math.ceil(distance / 1000));
        }
      }, 1000);
    }
    return () => clearInterval(interval);
  }, [lockoutEndTime]);

  // Valida campos vacíos — devuelve true si todo está OK
  const validateFields = () => {
    const errors = { username: '', password: '', otp: '' };
    let valid = true;

    if (!username.trim()) {
      errors.username = ERROR_USUARIO;
      valid = false;
    }
    if (!password) {
      errors.password = ERROR_PASSWORD;
      valid = false;
    }
    if (pedirCodigo && !otp.trim()) {
      errors.otp = ERROR_CODIGO_VACIO;
      valid = false;
    }

    setFieldErrors(errors);
    // El foco va al primer campo con error, para corregirlo sin buscarlo.
    const primero = errors.username ? 'login-usuario'
      : errors.password ? 'login-password'
      : errors.otp ? 'login-otp' : null;
    if (primero) document.getElementById(primero)?.focus();
    return valid;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (remainingTime > 0) return;

    // Limpia errores previos
    setFieldErrors({ username: '', password: '', otp: '' });
    setApiError('');

    if (!validateFields()) return;

    setIsSubmitting(true);

    try {
      await login(username, password, otp, recordarEquipo);
      setFailedAttempts(0);
      navigate('/home');
    } catch (err) {
      const paso = pasoSiguiente(err?.codigo);
      setPedirCodigo(paso.pedirCodigo);
      setApiError(paso.error);
      // Pedir el código no es un fallo: contarlo bloquearía al usuario legítimo
      // antes de darle ocasión de teclearlo.
      if (!paso.cuentaIntento) return;

      const newAttempts = failedAttempts + 1;
      setFailedAttempts(newAttempts);

      if (newAttempts === 4) {
        setAlertConfig({ message: 'Tienes 1 intento más', visible: true });
      } else if (newAttempts >= 5) {
        const minutes        = Math.pow(2, newAttempts - 5);
        const lockDurationMs = minutes * 60 * 1000;
        setLockoutEndTime(new Date().getTime() + lockDurationMs);
        setAlertConfig({
          message: `El sistema ha sido bloqueado por varios intentos fallidos, intenta de nuevo en ${minutes} minuto${minutes > 1 ? 's' : ''}`,
          visible: true,
        });
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const formatTime = (seconds) => {
    const m = Math.floor(seconds / 60);
    const s = seconds % 60;
    return `${m}:${s < 10 ? '0' : ''}${s}`;
  };

  const locked = remainingTime > 0 || isSubmitting;

  // Lo que comparten todos los diseños: los avisos y la tarjeta de acceso.
  // Cada diseño solo pone el marco alrededor (ver ?diseno= en index.jsx).
  const avisos = (
    <>
    {/* Sesión cerrada por inactividad — llega desde el timer de /home */}
    {sesionCaducada && (
      <InactivityModal tipo="expired" onAceptar={() => setSesionCaducada(false)} />
    )}

    {/* Alert Modal — bloqueo por intentos */}
    {alertConfig?.visible && (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#102a43]/55 px-4">
        <div className="w-full max-w-sm overflow-hidden rounded-xl bg-white shadow-[0_12px_32px_rgb(16_42_67/0.22)]">
          <div className="flex items-start gap-3 bg-[#fbf1dc] p-5">
            <AlertTriangle size={20} aria-hidden="true" className="mt-px shrink-0 text-[#b07a12]" />
            <p role="alert" className="text-sm font-medium text-[#5c3f06]">{alertConfig.message}</p>
          </div>
          <div className="flex justify-end px-5 py-4">
            <button
              onClick={() => setAlertConfig(null)}
              className="rounded-[10px] bg-[#087e8b] px-6 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#056974] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#5accc7]"
            >
              Aceptar
            </button>
          </div>
        </div>
      </div>
    )}
    </>
  );

  const tarjeta = (
    <div className="login-entra [animation-delay:200ms] mx-auto w-full max-w-[420px] rounded-2xl bg-white p-7 shadow-[0_24px_60px_rgb(16_42_67/0.22)] sm:p-10 lg:w-[420px]">

      <h1
        style={fuenteTitulo}
        className="text-balance text-[2rem] font-semibold leading-tight tracking-[-0.01em] text-[#102a43]"
      >
        Acceso al sistema
      </h1>
      <p className="mb-7 mt-1.5 text-sm text-[#687782]">Ingresa con tu usuario de FRABA.</p>

      {remainingTime > 0 && (
        <div
          className="mb-6 flex items-center justify-between rounded-[10px] border border-[#c9584b]/40 bg-[#f9e2e0] px-4 py-3 text-sm font-semibold text-[#a33e36]"
          role="alert"
        >
          <span>Sistema bloqueado</span>
          <span className="tabular-nums">{formatTime(remainingTime)}</span>
        </div>
      )}

      <form onSubmit={handleSubmit} noValidate className="space-y-5">

        {/* ── Usuario ── */}
        <div>
          <label htmlFor="login-usuario" className={etiqueta}>
            Usuario
          </label>
          <input
            id="login-usuario"
            name="username"
            type="text"
            autoComplete="username"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            enterKeyHint="next"
            required
            disabled={locked}
            value={username}
            placeholder="Introduce tu usuario…"
            className={campo}
            onChange={(e) => {
              setUsuario(e.target.value);
              setApiError('');
              if (fieldErrors.username) setFieldErrors((prev) => ({ ...prev, username: '' }));
            }}
          />
          {fieldErrors.username && (
            <p className={fieldError} role="alert">{fieldErrors.username}</p>
          )}
        </div>

        {/* ── Contraseña ── */}
        <div>
          <label htmlFor="login-password" className={etiqueta}>
            Contraseña
          </label>
          <input
            id="login-password"
            name="password"
            type="password"
            autoComplete="current-password"
            enterKeyHint="done"
            required
            disabled={locked}
            value={password}
            className={campo}
            onChange={(e) => {
              setPassword(e.target.value);
              setApiError('');
              if (fieldErrors.password) setFieldErrors((prev) => ({ ...prev, password: '' }));
            }}
          />
          {fieldErrors.password && (
            <p className={fieldError} role="alert">{fieldErrors.password}</p>
          )}
        </div>

        {/* ── Código de verificación (solo si el backend lo exige) ── */}
        {pedirCodigo && (
          <div>
            <label htmlFor="login-otp" className={etiqueta}>
              Código de verificación
            </label>
            <input
              id="login-otp"
              name="otp"
              spellCheck={false}
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={8}
              autoFocus
              required
              disabled={locked}
              value={otp}
              placeholder="000000"
              className={`${campo} text-center text-lg tabular-nums tracking-[0.35em] placeholder:tracking-[0.35em]`}
              onChange={(e) => {
                // ponytail: solo se quitan espacios, NO se filtra a dígitos: los
                // códigos de respaldo de django-otp son alfanuméricos y filtrarlos
                // dejaría fuera a quien perdió el móvil.
                setOtp(e.target.value.replace(/\s/g, ''));
                setApiError('');
                if (fieldErrors.otp) setFieldErrors((prev) => ({ ...prev, otp: '' }));
              }}
            />
            {fieldErrors.otp ? (
              <p className={fieldError} role="alert">{fieldErrors.otp}</p>
            ) : (
              <p className="mt-1.5 text-[13px] text-[#687782]">
                Introduce el código de 6 dígitos de tu app de autenticación.
              </p>
            )}

            {/* Equipo de confianza — desmarcada por defecto */}
            <label className="mt-3 flex cursor-pointer items-start gap-2.5 text-[13px] leading-snug text-[#596871]">
              <input
                type="checkbox"
                checked={recordarEquipo}
                disabled={locked}
                onChange={(e) => setRecordarEquipo(e.target.checked)}
                className="mt-0.5 h-4 w-4 shrink-0 rounded border-[#c4d2d8] accent-[#087e8b] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#5accc7] disabled:cursor-not-allowed"
              />
              <span>No volver a pedir el código en este equipo durante 14 días.</span>
            </label>
          </div>
        )}

        {/* ── Error de API (credenciales rechazadas por el servidor) ── */}
        {apiError && (
          <p className={`${fieldError} text-center`} role="alert">{apiError}</p>
        )}

        <button
          type="submit"
          disabled={locked}
          aria-busy={isSubmitting}
          // Gris solo con el bloqueo; enviando sigue teal para que
          // "Iniciando sesión…" se lea (en gris quedaba a ~2.2:1).
          className={`w-full rounded-[10px] px-4 py-3.5 text-[15px] font-semibold text-white transition-[background-color,transform] duration-150 ${
            isSubmitting
              ? 'cursor-wait bg-[#087e8b]'
              : remainingTime > 0
              ? 'cursor-not-allowed bg-[#9fb3bb]'
              : 'bg-[#087e8b] shadow-[0_4px_14px_rgb(8_126_139/0.22)] hover:bg-[#056974] active:scale-[0.99] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#5accc7]'
          }`}
        >
          {isSubmitting
            ? (pedirCodigo ? 'Verificando…' : 'Iniciando sesión…')
            : (pedirCodigo ? 'Verificar código' : 'Iniciar sesión')}
        </button>

        <p className="text-center text-[12.5px] text-[#687782]">
          Acceso restringido a personal autorizado.
        </p>
      </form>
    </div>
  );

  // Los dos diseños se turnan (usuario, 2026-12-03: empataron en la votación):
  // cada vez que se abre el login sale el que NO salió la vez anterior en este
  // navegador. La primera vez, "muelle". ?diseno=muelle|patio fuerza uno para
  // revisarlo. Se guarda en el efecto y no en el inicializador: StrictMode los
  // ejecuta dos veces y escribir el turno ya elegido es idempotente.
  const [turno] = useState(() => {
    try {
      return localStorage.getItem(CLAVE_DISENO) === 'muelle' ? 'patio' : 'muelle';
    } catch {
      return 'muelle'; // almacenamiento bloqueado: siempre el mismo, sin romper
    }
  });
  useEffect(() => {
    try { localStorage.setItem(CLAVE_DISENO, turno); } catch { /* sin turnos */ }
  }, [turno]);
  const forzado = new URLSearchParams(location.search).get('diseno');
  const diseno = forzado === 'patio' || forzado === 'muelle' ? forzado : turno;

  if (diseno === 'patio') {
    // "Patio a pantalla completa" (propuesta 2, 2026-12-03): la flota a toda la
    // pantalla, teñida de navy a teal, y la tarjeta de acceso centrada; abajo,
    // una barra con dónde opera.
    return (
      <div
        style={{ fontFamily: "'DM Sans', system-ui, sans-serif" }}
        className="login relative flex min-h-dvh w-full flex-col bg-[#102a43] text-[#17212b]"
      >
        {avisos}

        {/* fixed: con pantallas bajas la página hace scroll y el fondo no se corta */}
        <div aria-hidden className="fixed inset-0">
          <FotosFlota />
          <div className="absolute inset-0 bg-[linear-gradient(120deg,rgb(16_42_67/0.9),rgb(8_126_139/0.55))] mix-blend-multiply" />
        </div>

        <header className="relative z-10 px-5 pt-5 sm:px-8 lg:px-14 lg:pt-9">
          <p style={fuenteTitulo} className="login-entra text-2xl font-semibold text-white lg:text-[1.75rem]">
            Control de <span className="text-[#5accc7]">Maniobras</span>
          </p>
        </header>

        <main className="relative z-10 flex flex-1 items-center justify-center px-4 py-8 sm:px-8">
          {tarjeta}
        </main>

        <footer className="relative z-10 flex flex-col gap-1 border-t border-[#5accc7]/35 bg-[#102a43]/90 px-5 py-3.5 text-[13px] text-[#cfe6e4] sm:flex-row sm:justify-between sm:px-8 lg:px-14">
          <span><span className="font-semibold text-white">Puerto de Manzanillo</span> · Colima, México</span>
          <span>© FRABA Container</span>
        </footer>
      </div>
    );
  }

  // Rejilla en PC: fila 1 = banda de fotos (72 % del alto, mín. 480 px), fila 2
  // = suelo. La tarjeta ocupa la columna derecha de las dos filas y baja hasta
  // quedar montada sobre la costura; al estar en flujo, la página crece con ella.
  return (
    <div
      style={{ fontFamily: "'DM Sans', system-ui, sans-serif" }}
      className="login flex min-h-dvh w-full flex-col bg-[#f4f7f8] text-[#17212b] lg:grid lg:grid-cols-[1fr_auto] lg:grid-rows-[max(72vh,480px)_1fr]"
    >

      {avisos}

      {/* ── Banda de la flota: fotos y nombre del sistema (sin logo: decisión del usuario, 2026-12-03); la costura teal
          es su borde inferior ── */}
      <header className="relative h-[46vh] min-h-[300px] overflow-hidden border-b-[3px] border-[#5accc7] bg-[#102a43] lg:col-span-2 lg:col-start-1 lg:row-start-1 lg:h-auto lg:min-h-0">
        <FotosFlota />
        <div aria-hidden className="absolute inset-0 bg-[linear-gradient(180deg,rgb(16_42_67/0.35)_0%,rgb(16_42_67/0.05)_38%,rgb(16_42_67/0.88)_100%)]" />

        {/* bottom-16 en móvil: la tarjeta sube 40 px sobre la banda y no debe taparlo */}
        <div className="login-entra absolute bottom-16 left-5 right-5 sm:left-8 lg:bottom-14 lg:left-16 lg:right-auto">
          <p
            style={fuenteTitulo}
            className="text-[2rem] font-semibold leading-[1.02] tracking-[-0.01em] text-white lg:text-[3.25rem] xl:text-6xl"
          >
            Control de<br className="hidden lg:block" /> <span className="text-[#5accc7]">Maniobras</span>
          </p>
          <p className="mt-3 hidden max-w-sm text-base leading-relaxed text-[#cfe6e4] lg:block">
            Coordinación de tractos, remolques y maniobras.
          </p>
        </div>
      </header>

      {/* Bajo la costura, a la izquierda: dónde opera */}
      <p className="hidden px-16 pt-4 text-[13px] text-[#596871] lg:col-start-1 lg:row-start-2 lg:block">
        <span className="font-semibold text-[#102a43]">Puerto de Manzanillo</span> · Colima, México
      </p>

      {/* ── Tarjeta de acceso, montada sobre la costura ── */}
      <main className="relative z-10 -mt-10 px-4 pb-10 sm:px-8 lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:mb-16 lg:mr-[clamp(2.5rem,8vw,8.75rem)] lg:mt-[max(2.5rem,calc(max(72vh,480px)_-_20rem))] lg:p-0">
        {tarjeta}
      </main>

      <footer className="mt-auto flex justify-between gap-4 px-5 pb-6 text-[12.5px] text-[#596871] sm:px-8 lg:col-span-2 lg:col-start-1 lg:row-start-3 lg:px-16 lg:pb-7">
        <span>© FRABA Container</span>
        <span className="lg:hidden">Puerto de Manzanillo · Colima</span>
      </footer>
    </div>
  );
};

export default LoginPage;
