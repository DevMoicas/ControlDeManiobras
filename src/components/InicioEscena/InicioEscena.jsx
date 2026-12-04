// Escena decorativa del inicio: un convoy de unidades de FRABA (tractos, rabón
// y M2) que avanza por el muelle mientras el fondo pasa, alternando mar abierto con
// buques y un puerto con grúas, estibas y más tractos. Para que se lea en
// profundidad: dos capas a distinta velocidad (horizonte lento, plano medio más
// rápido), perspectiva atmosférica, el patio con juntas en fuga y la sombra del
// tracto en el muelle. Solo adorno (aria-hidden); animaciones en App.css,
// bloque "INICIO".
import logoFraba from '../../pages/Logo Fraba.png';

// Unidades del convoy (usuario, 2026-12-03): pasan una tras otra por el muelle.
// Todas en las coordenadas del full original (llantas en y=166, r=12; caras en
// fuga +8 -7) y a la misma escala, así los tamaños se comparan entre sí. El
// tracto es el mismo dibujo en tres pinturas; rabón y M2 van en blanco.
// Referencias: rabón = camión unitario C2 (2 ejes, cabina y caja en un chasis);
// M2 = Freightliner M2 106, cabina con cofre corto, aquí torton (3 ejes) con
// caja seca; caja seca de 53' ≈ 16 m contra 12 m del contenedor de 40'.
const PINTURAS = {
  blanco:     { cuerpo: '#ffffff', techo: '#f4f7f8', frente: '#cdd8de' },
  rojo:       { cuerpo: '#c62828', techo: '#e25a52', frente: '#9e1f1f' },
  blancoAzul: { cuerpo: '#ffffff', techo: '#f4f7f8', frente: '#cdd8de', degradado: ['#1f4e9c', '#3d7cc9'] },
  blancoRojo: { cuerpo: '#ffffff', techo: '#f4f7f8', frente: '#cdd8de', degradado: ['#a51d1d', '#d9443c'] },
};

// [cara de arriba, frente, canto, contorno, esquineros]. Lo que carga un
// trailer nunca es blanco y ningún color se repite en el convoy (usuario,
// 2026-12-03); las cajas blancas son solo las del rabón y el M2.
const CONTENEDORES = {
  rojo:     ['#e25a52', '#c62828', '#9e1f1f', '#8e1b1b', '#5c1010'],
  azul:     ['#4f86c6', '#1f5fa8', '#14457d', '#103a6a', '#0a2647'],
  naranja:  ['#f4a261', '#e8792b', '#b85a18', '#9c4a12', '#62300b'],
  amarillo: ['#f8da7f', '#f5c84c', '#c99a1f', '#a87f14', '#6e520a'],
  rosa:     ['#ec86b2', '#d9548f', '#a83a6b', '#8f2f5a', '#5c1d3a'],
  verde:    ['#5cc27a', '#2e9e4f', '#1f7238', '#1a5f2f', '#0f3b1d'],
  teal:     ['#3fa5ae', '#087e8b', '#05565f', '#04484f', '#033237'],
};

// Plataforma del remolque en volumen: cara de arriba, frente, canto y vigas.
function Plataforma({ desde: p0, hasta: p1 }) {
  return (
    <>
      <path d={`M${p0} 154 L${p0 + 8} 147 H${p1 + 8} L${p1} 154 Z`} fill="#2a4a68" />
      <rect x={p0} y="154" width={p1 - p0} height="7" fill="#102a43" />
      <path d={`M${p1} 154 L${p1 + 8} 147 V154 L${p1} 161 Z`} fill="#0a1b2c" />
      <rect x={p0 + 4} y="161" width={p1 - p0 - 8} height="3" fill="#0a1b2c" />
    </>
  );
}

// Contenedor sobre la plataforma: 160 = 40', 78 = 20'.
function Carga({ x, largo, color }) {
  const [arriba, frente, canto, contorno, esquina] = CONTENEDORES[color];
  const fin = x + largo;
  return (
    <>
      <path d={`M${x} 104 L${x + 8} 97 H${fin + 8} L${fin} 104 Z`} fill={arriba} />
      <path d={`M${fin} 104 L${fin + 8} 97 V147 L${fin} 154 Z`} fill={canto} />
      <rect x={x} y="104" width={largo} height="50" rx="2" fill={frente} />
      <rect x={x} y="104" width={largo} height="50" rx="2" fill="url(#ie-nervios)" />
      {/* Marco: rieles arriba y abajo y postes de esquina, como uno real */}
      <path d={`M${x} 104 h${largo} v3 h${-largo} Z M${x} 151 h${largo} v3 h${-largo} Z M${x} 104 h4 v50 h-4 Z M${fin - 4} 104 h4 v50 h-4 Z`} fill={canto} opacity="0.6" />
      <rect x={x} y="104" width={largo} height="50" rx="2" fill="url(#ie-volumen)" />
      <rect x={x} y="104" width={largo} height="50" rx="2" fill="none" stroke={contorno} strokeWidth="2" />
      <rect x={x} y="150" width="6" height="4" fill={esquina} />
      <rect x={fin - 6} y="150" width="6" height="4" fill={esquina} />
    </>
  );
}

// Caja seca: blanca en el rabón y el M2, de color en el trailer de 53'. Sin logo: solo la cabina lo lleva
// (usuario, 2026-12-03).
function CajaSeca({ x, largo, arriba = 96, abajo = 156, color }) {
  const [cArriba, cFrente, cCanto, cContorno] = color ? CONTENEDORES[color] : ['#eef3f5', '#ffffff', '#c9d6db', '#102a43'];
  const fin = x + largo;
  const alto = abajo - arriba;
  return (
    <>
      <path d={`M${x} ${arriba} L${x + 8} ${arriba - 7} H${fin + 8} L${fin} ${arriba} Z`} fill={cArriba} />
      <path d={`M${fin} ${arriba} L${fin + 8} ${arriba - 7} V${abajo - 7} L${fin} ${abajo} Z`} fill={cCanto} />
      <rect x={x} y={arriba} width={largo} height={alto} rx="2" fill={cFrente} />
      <rect x={x} y={arriba} width={largo} height={alto} rx="2" fill="url(#ie-nervios)" />
      <path d={`M${x} ${arriba} h${largo} v3 h${-largo} Z M${x} ${abajo - 3} h${largo} v3 h${-largo} Z M${x} ${arriba} h4 V${abajo} h-4 Z M${fin - 4} ${arriba} h4 V${abajo} h-4 Z`} fill={cCanto} opacity="0.6" />
      <rect x={x} y={arriba} width={largo} height={alto} rx="2" fill="url(#ie-volumen)" />
      <rect x={x} y={arriba} width={largo} height={alto} rx="2" fill="none" stroke={cContorno} strokeWidth="1.6" />
    </>
  );
}

// Logo en la puerta, directo sobre la pintura (el PNG ya es transparente).
function LogoPuerta({ x, y }) {
  return <image href={logoFraba} x={x} y={y} width="33" height="19" preserveAspectRatio="xMidYMid meet" />;
}

// Cabina del tracto (la del full original), en la pintura que toque.
function Tracto({ pintura }) {
  const p = PINTURAS[pintura];
  return (
    <>
      <Chimenea x={478} y={77} />
      <path d="M482 104 L490 97 H520 L512 104 Z" fill={p.techo} stroke="#102a43" strokeWidth="1.2" strokeLinejoin="round" />
      <path d="M512 104 L520 97 Q528 97 532 105 L548 131 Q552 137 552 143 V154 L544 161 V150 Q544 144 540 138 L524 112 Q520 104 512 104 Z" fill={p.frente} stroke="#102a43" strokeWidth="1.2" strokeLinejoin="round" />
      <path d="M527 113 L533 108 L545 128 L539 134 Z" fill="#7fb0bb" />
      <path d="M474 161 V112 Q474 104 482 104 H512 Q520 104 524 112 L540 138 Q544 144 544 150 V161 Z" fill={p.cuerpo} stroke="#102a43" strokeWidth="2" strokeLinejoin="round" />
      <path d="M474 161 V112 Q474 104 482 104 H512 Q520 104 524 112 L540 138 Q544 144 544 150 V161 Z" fill="url(#ie-volumen)" />
      {/* Blanco con degradado azul o rojo (usuario, 2026-12-03): el color sube
          desde abajo atrás y se desvanece hacia el frente y el techo. */}
      {p.degradado && (
        <>
          <defs>
            <linearGradient id={`ie-cabina-${pintura}`} x1="0" y1="1" x2="0.9" y2="0.2">
              <stop offset="0" stopColor={p.degradado[0]} stopOpacity="0.95" />
              <stop offset="0.45" stopColor={p.degradado[1]} stopOpacity="0.55" />
              <stop offset="1" stopColor={p.degradado[1]} stopOpacity="0" />
            </linearGradient>
          </defs>
          <path d="M474 161 V112 Q474 104 482 104 H512 Q520 104 524 112 L540 138 Q544 144 544 150 V161 Z" fill={`url(#ie-cabina-${pintura})`} />
          <path d="M512 104 L520 97 Q528 97 532 105 L548 131 Q552 137 552 143 V154 L544 161 V150 Q544 144 540 138 L524 112 Q520 104 512 104 Z" fill={`url(#ie-cabina-${pintura})`} />
        </>
      )}
      <Caja x={490} y={157} w={24} h={6} d={[4, 3]} frente="#c9d6db" arriba="#eef3f5" canto="#8fa3ab" />
      <path d="M486 112 H510 L524 136 H486 Z" fill="#9fc7cf" />
      <LogoPuerta x={485} y={139} />
      <Chimenea x={470} y={84} />
    </>
  );
}

// Rabón (usuario, 2026-12-03, con foto de la unidad real: cabina tipo Isuzu ELF):
// cabina sobre el motor con el parabrisas inclinado y la esquina del techo
// redonda, parte baja vertical con faro, y la caja seca más alta que
// la cabina, con las franjas roja y negra y el logo de la unidad real (la
// única caja con logo, a pedido del usuario). Una llanta bajo la cabina; la caja, una al principio y otra
// al final.
function Rabon() {
  return (
    <>
      <rect x="326" y="154" width="204" height="6" fill="#102a43" />
      <CajaSeca x={330} largo={132} arriba={88} abajo={154} />
      {/* Franjas: bajan en diagonal desde el frente de la caja y siguen rectas hacia atrás */}
      <path d="M446 92 L424 136 H336" fill="none" stroke="#17212b" strokeWidth="3.5" strokeLinejoin="round" />
      <path d="M437 92 L413 142 H336" fill="none" stroke="#c62828" strokeWidth="3.5" strokeLinejoin="round" />
      {/* Logo en la caja, sobre las franjas, como en la unidad real (usuario, 2026-12-03) */}
      <image href={logoFraba} x="346" y="98" width="58" height="34" preserveAspectRatio="xMidYMid meet" />
      {/* Techo, frente (parabrisas y trompa) y costado */}
      <path d="M472 100 L480 93 H516 L508 100 Z" fill="#f4f7f8" stroke="#102a43" strokeWidth="1.2" strokeLinejoin="round" />
      <path d="M508 100 L516 93 Q526 93 529 101 L535 123 Q537 128 537 133 V154 L529 161 V140 Q529 135 527 130 L521 108 Q518 100 508 100 Z" fill="#cdd8de" stroke="#102a43" strokeWidth="1.2" strokeLinejoin="round" />
      <path d="M512 100 L519 94 Q525 95 527 102 L532 120 L526 126 L521 108 Q518 101 512 100 Z" fill="#7fb0bb" />
      <path d="M531 139 L536 135 V140 L531 144 Z" fill="#f5c84c" />
      <path d="M466 161 V106 Q466 100 472 100 H508 Q518 100 521 108 L527 130 Q529 135 529 140 V161 Z" fill="#ffffff" stroke="#102a43" strokeWidth="2" strokeLinejoin="round" />
      <path d="M466 161 V106 Q466 100 472 100 H508 Q518 100 521 108 L527 130 Q529 135 529 140 V161 Z" fill="url(#ie-volumen)" />
      {/* Ventana de la puerta siguiendo el parabrisas y filo de la puerta */}
      <path d="M490 106 H510 Q515 106 517 111 L522 128 H490 Z" fill="#9fc7cf" />
      <path d="M486 104 V158" stroke="#c9d6db" strokeWidth="1.2" />
      <LogoPuerta x={489} y={132} />
    </>
  );
}

// M2: cabina alta con cofre corto y parrilla, caja seca. Llantas como el rabón.
function M2() {
  return (
    <>
      <rect x="288" y="154" width="236" height="6" fill="#102a43" />
      <CajaSeca x={292} largo={148} arriba={94} abajo={154} />
      <path d="M446 100 L454 93 H494 L486 100 Z" fill="#f4f7f8" stroke="#102a43" strokeWidth="1.2" strokeLinejoin="round" />
      <path d="M486 100 L494 93 V117 L486 124 Z" fill="#7fb0bb" stroke="#102a43" strokeWidth="1.2" strokeLinejoin="round" />
      <path d="M486 124 L494 117 H522 Q528 117 529 123 L523 130 Q522 124 516 124 Z" fill="#f4f7f8" stroke="#102a43" strokeWidth="1.2" strokeLinejoin="round" />
      <path d="M523 130 L529 123 L532 143 V154 L526 161 V150 Z" fill="#cdd8de" stroke="#102a43" strokeWidth="1.2" strokeLinejoin="round" />
      <path d="M526 134 L530 130 M527 140 L531 136 M527 146 L531 142" stroke="#4f6a73" strokeWidth="1" />
      <path d="M446 161 V106 Q446 100 452 100 H480 Q486 100 486 106 V124 H516 Q522 124 523 130 L526 150 V161 Z" fill="#ffffff" stroke="#102a43" strokeWidth="2" strokeLinejoin="round" />
      <path d="M446 161 V106 Q446 100 452 100 H480 Q486 100 486 106 V124 H516 Q522 124 523 130 L526 150 V161 Z" fill="url(#ie-volumen)" />
      <path d="M452 106 H480 V124 H452 Z" fill="#9fc7cf" />
      <LogoPuerta x={450} y={130} />
    </>
  );
}

// Unidad sobre sus llantas: banda de rodadura, carrocería que cabecea, cara de
// las llantas y su sombra. `centro` es el medio de la unidad, para centrarla.
function Unidad({ llantas, centro, largo, children }) {
  return (
    <g transform={`translate(380 178) scale(1.2) translate(${-centro} -178)`}>
      <ellipse cx={centro} cy="180" rx={largo / 2 + 8} ry="4" fill="#102a43" opacity="0.22" filter="url(#ie-difuso)" />
      {llantas.map((cx) => (
        <g key={cx} fill="#0a1b2c">
          <circle cx={cx + 4} cy={166 - 3.5} r="12" />
          <path d={`M${cx + 7.9} ${166 + 9} L${cx + 11.9} ${166 + 5.5} L${cx - 3.9} ${166 - 12.5} L${cx - 7.9} ${166 - 9} Z`} />
        </g>
      ))}
      <g className="ie-carroceria">{children}</g>
      {llantas.map((cx) => (
        <g key={cx} className="ie-llanta">
          <circle cx={cx} cy="166" r="12" fill="#1c3550" stroke="#0a1b2c" strokeWidth="1" />
          <circle cx={cx} cy="166" r="8" fill="#8fa3ab" />
          <circle cx={cx} cy="166" r="8" fill="url(#ie-volumen)" />
          <path d={`M${cx - 6} 166 H${cx + 6} M${cx} 160 V172`} stroke="#4f6a73" strokeWidth="1.6" strokeLinecap="round" />
          <circle cx={cx} cy="166" r="2.6" fill="#eef3f5" stroke="#4f6a73" strokeWidth="0.8" />
        </g>
      ))}
    </g>
  );
}

const TRACTO_EJES = [426, 450, 524];

// El orden alterna tractos y camiones, y las pinturas de los tractos.
const UNIDADES = [
  { id: 'full', centro: 337, largo: 442, llantas: [144, 168, 260, 284, 322, 346, ...TRACTO_EJES], dibujo: (
    <>
      <Plataforma desde={118} hasta={288} />
      <Carga x={122} largo={160} color="azul" />
      <rect x="288" y="156" width="8" height="3" rx="1" fill="#102a43" />
      <Plataforma desde={294} hasta={534} />
      <Carga x={300} largo={160} color="rojo" />
      <Tracto pintura="blanco" />
    </>
  ) },
  { id: 'sencillo-40', centro: 425, largo: 266, llantas: [322, 346, ...TRACTO_EJES], dibujo: (
    <>
      <Plataforma desde={294} hasta={534} />
      <Carga x={300} largo={160} color="verde" />
      <Tracto pintura="rojo" />
    </>
  ) },
  { id: 'rabon', centro: 432, largo: 214, llantas: [350, 440, 500], dibujo: <Rabon /> },
  { id: 'dos-20', centro: 425, largo: 266, llantas: [322, 346, ...TRACTO_EJES], dibujo: (
    <>
      <Plataforma desde={294} hasta={534} />
      <Carga x={300} largo={78} color="naranja" />
      <Carga x={382} largo={78} color="amarillo" />
      <Tracto pintura="blancoAzul" />
    </>
  ) },
  { id: 'm2', centro: 410, largo: 244, llantas: [312, 420, 506], dibujo: <M2 /> },
  { id: 'sencillo-20', centro: 451, largo: 214, llantas: [362, 386, ...TRACTO_EJES], dibujo: (
    <>
      <Plataforma desde={346} hasta={534} />
      <Carga x={352} largo={78} color="rosa" />
      <Tracto pintura="blancoRojo" />
    </>
  ) },
  { id: 'caja-53', centro: 405, largo: 306, llantas: [272, 296, ...TRACTO_EJES], dibujo: (
    <>
      {/* El remolque se ve bajo la caja, como en los demás trailers */}
      <Plataforma desde={250} hasta={534} />
      <rect x="410" y="161" width="4" height="9" fill="#4f6a73" />
      <CajaSeca x={254} largo={212} abajo={152} color="teal" />
      <Tracto pintura="rojo" />
    </>
  ) },
];

// Convoy en bucle exacto (usuario, 2026-12-03: con setInterval + WAAPI se
// desfasaba, sobre todo al volver de otra pestaña). Ahora es CSS puro: todas
// las unidades en fila hacia la izquierda, separadas DISTANCIA, más una copia de
// la primera al final. Una sola animación recorre la fila paso a paso (quieta y
// luego avanza) y termina con la copia en el centro, idéntica al arranque: el
// salto de vuelta al 0 no se ve. Sin estado ni temporizadores que se desfasen.
const QUIETA_S = 5;
const PASO_S = 7;
const DISTANCIA = 820; // > 380 + media unidad más larga (265): sale entera
const FILA = [...UNIDADES, UNIDADES[0]];
const N = UNIDADES.length;
const pct = (x) => `${((x / N) * 100).toFixed(4)}%`;
const PASOS_CONVOY = `@keyframes ie-convoy {${UNIDADES.map((_, k) => `
  ${pct(k)} { translate: ${k * DISTANCIA}px 0; }
  ${pct(k + QUIETA_S / (QUIETA_S + PASO_S))} { translate: ${k * DISTANCIA}px 0; animation-timing-function: cubic-bezier(0.45, 0, 0.55, 1); }`).join('')}
  100% { translate: ${N * DISTANCIA}px 0; }
}
.inicio-escena .ie-convoy { animation: ie-convoy ${N * (QUIETA_S + PASO_S)}s linear infinite; }
@media (prefers-reduced-motion: reduce) { .inicio-escena .ie-convoy { animation: none; } }`;

function Convoy() {
  return (
    <>
      <style>{PASOS_CONVOY}</style>
      <g className="ie-convoy">
        {FILA.map((u, k) => (
          <g key={k} transform={`translate(${-k * DISTANCIA} 0)`}>
            <Unidad llantas={u.llantas} centro={u.centro} largo={u.largo}>{u.dibujo}</Unidad>
          </g>
        ))}
      </g>
    </>
  );
}

const MAR = 760;      // ancho de cada fondo (mar y puerto); el bucle mide el doble
const HORIZONTE = 100;
const ORILLA = 118;   // donde empieza el plano medio (mar cercano o patio)
const MUELLE = 222;   // el borde del muelle por el que va el tracto
const SUELO = 198;    // donde apoyan grúas y estibas del puerto

// Bloques de contenedores repartidos por todo el patio, como en un puerto real
// (usuario, 2026-11-19): [x, base, alturas de cada columna]. La base dice a qué
// profundidad está: cuanto más arriba (más lejos), más chico. Huecos y alturas
// irregulares a propósito.
const BLOQUES = [
  // fondo del patio
  [800, 138, [2, 3, 1, 2]], [880, 140, [2, 1, 3]], [1000, 136, [3, 2, 3]], [1060, 141, [1, 3, 2, 2]],
  [1150, 137, [2, 2]], [1236, 139, [1, 2, 2, 3, 1]], [1340, 140, [3, 1, 2]], [1420, 137, [2, 1, 3]],
  [1470, 141, [1, 2]],
  // medio
  [846, 164, [3, 1, 4, 2]], [970, 167, [2, 3, 1]], [1124, 166, [2, 4, 3, 1]], [1240, 168, [3, 1, 2, 4]],
  [1338, 162, [4, 2, 3]], [1420, 165, [1, 3]],
  // cerca
  [784, 190, [5, 3]], [860, 193, [4, 2, 3]], [1060, 191, [3, 2]], [1180, 192, [3, 5, 2, 4]],
  [1310, 194, [2, 4]], [1436, 189, [2, 6, 3]],
];
const COLORES = ['#087e8b', '#c9584b', '#30b8b1', '#5f8f99', '#f5c84c', '#102a43'];

function Bloques() {
  return BLOQUES.map(([x, base, alturas], i) => {
    const k = 0.5 + ((base - 136) / 56) * 0.45;   // 0.5 al fondo, ~0.95 cerca
    return (
      <g key={`${x}-${base}`} transform={`translate(${x} ${base}) scale(${k.toFixed(3)})`}>
        <ellipse cx={alturas.length * 14.5} cy="2" rx={alturas.length * 17} ry="3" fill="#102a43" opacity="0.12" />
        {alturas.map((n, c) => Array.from({ length: n }, (_, j) => (
          <Contenedor key={`${c}-${j}`} x={c * 29} y={-13 * (j + 1)} w={28} h={12}
            color={COLORES[(i * 5 + c * 2 + j * 3) % COLORES.length]} />
        )))}
      </g>
    );
  });
}

// Contenedor en volumen (usuario, 2026-11-19): frente, cara de arriba aclarada
// y canto derecho en sombra, con la fuga de la escena. En las columnas cada
// uno tapa el canto del de su izquierda y la cara de arriba del de abajo, como
// en una estiba real, porque se pintan de izquierda a derecha y de abajo arriba.
function Contenedor({ x, y, w, h, color }) {
  const dx = h * 0.45;
  const dy = h * 0.38;
  const arriba = `M${x} ${y} L${x + dx} ${y - dy} H${x + w + dx} L${x + w} ${y} Z`;
  const canto = `M${x + w} ${y} L${x + w + dx} ${y - dy} V${y + h - dy} L${x + w} ${y + h} Z`;
  return (
    <>
      <path d={arriba} fill={color} />
      <path d={arriba} fill="#ffffff" opacity="0.32" />
      <path d={canto} fill={color} />
      <path d={canto} fill="#000000" opacity="0.3" />
      <rect x={x} y={y} width={w} height={h} fill={color} />
      <rect x={x} y={y} width={w} height={h} fill="url(#ie-nervios)" />
      <rect x={x} y={y} width={w} height={h} fill="url(#ie-volumen)" />
      <rect x={x} y={y} width={w} height={h} fill="none" stroke="#000000" strokeOpacity="0.18" strokeWidth="0.8" />
    </>
  );
}

// Carga de los buques: [x, y, color], 20×10. Fila de abajo y luego la de
// arriba, de izquierda a derecha, para que cada caja tape las caras ocultas.
const BUQUE_CARGA = [
  [22, -20, '#c9584b'], [44, -20, '#087e8b'], [66, -20, '#f5c84c'],
  [88, -20, '#30b8b1'], [110, -20, '#c9584b'], [132, -20, '#5f8f99'], [154, -20, '#087e8b'],
  [44, -30, '#30b8b1'], [66, -30, '#c9584b'], [110, -30, '#087e8b'], [132, -30, '#f5c84c'],
];

// Chimenea de escape del tracto, como tubo: cuerpo con brillo de cromo y la
// boca elíptica arriba (usuario, 2026-11-19: una por cada lado, en 3D).
function Chimenea({ x, y }) {
  return (
    <>
      <rect x={x} y={y} width="5" height="30" fill="url(#ie-cromo)" />
      <ellipse cx={x + 2.5} cy={y + 30} rx="2.5" ry="1" fill="#4f6a73" />
      <ellipse cx={x + 2.5} cy={y} rx="2.5" ry="1.1" fill="#2c3e47" stroke="#8fa3ab" strokeWidth="0.5" />
    </>
  );
}

// Caja en volumen: frente, cara de arriba y canto derecho, con la fuga de la
// escena (+dx, -dy). La usan las grúas.
function Caja({ x, y, w, h, frente, arriba, canto, d = [8, 7] }) {
  const [dx, dy] = d;
  return (
    <>
      <path d={`M${x} ${y} L${x + dx} ${y - dy} H${x + w + dx} L${x + w} ${y} Z`} fill={arriba} />
      <path d={`M${x + w} ${y} L${x + w + dx} ${y - dy} V${y + h - dy} L${x + w} ${y + h} Z`} fill={canto} />
      <rect x={x} y={y} width={w} height={h} fill={frente} />
    </>
  );
}

// Grúa de pórtico de muelle en volumen (usuario, 2026-11-19): dos marcos, el de
// atrás desplazado y más oscuro, unidos por vigas con cara de arriba y canto;
// pluma de cajón hacia el mar, cabina de máquinas y carro con el spreader.
// Patas apoyadas en SUELO.
// Naranja de grúa portuaria (usuario, 2026-11-19).
const G = { frente: '#e8792b', arriba: '#f4a261', canto: '#b85a18', atras: '#a9541a' };

function Grua({ x }) {
  return (
    <g transform={`translate(${x} ${SUELO})`}>
      <ellipse cx="32" cy="1" rx="52" ry="4" fill="#102a43" opacity="0.16" />
      {/* Marco de atrás */}
      <g fill={G.atras}>
        <rect x="12" y="-118" width="5" height="110" />
        <rect x="62" y="-118" width="5" height="110" />
      </g>
      <path d="M14 -78 H64 M14 -116 L64 -80" stroke={G.atras} strokeWidth="2.5" fill="none" />
      {/* Vigas de pie que unen los dos marcos */}
      <path d="M2 0 L14 -8 M52 0 L64 -8" stroke={G.canto} strokeWidth="3" />
      {/* Marco de delante */}
      <g fill={G.frente}>
        <rect x="0" y="-110" width="5" height="110" />
        <rect x="50" y="-110" width="5" height="110" />
      </g>
      <path d="M3 -70 H52 M3 -108 L52 -72 M52 -108 L3 -72" stroke={G.frente} strokeWidth="2.5" fill="none" />
      {/* Viga del pórtico */}
      <Caja x={0} y={-116} w={55} h={8} d={[12, 8]} frente={G.frente} arriba={G.arriba} canto={G.canto} />
      {/* Tirantes en A, el de atrás más tenue */}
      <path d="M-88 -126 L32 -156 L94 -126 M32 -156 V-126" stroke={G.atras} strokeWidth="1.8" fill="none" transform="translate(10 -8)" />
      <path d="M-88 -126 L32 -156 L94 -126 M32 -156 V-126" stroke={G.frente} strokeWidth="2" fill="none" />
      {/* Pluma de cajón */}
      <Caja x={-92} y={-128} w={186} h={7} d={[10, 7]} frente={G.frente} arriba={G.arriba} canto={G.canto} />
      {/* Cabina de máquinas sobre la pluma */}
      <Caja x={34} y={-141} w={26} h={13} d={[8, 6]} frente="#f4f7f8" arriba="#ffffff" canto="#c9d6db" />
      <rect x="38" y="-137" width="10" height="4" fill="#102a43" />
      {/* Carro, cable y spreader */}
      <Caja x={-58} y={-121} w={14} h={5} d={[5, 4]} frente="#102a43" arriba="#2a4a68" canto="#0a1b2c" />
      <path d="M-54 -116 V-86 M-48 -116 V-86" stroke="#102a43" strokeWidth="1" />
      <Caja x={-66} y={-86} w={30} h={5} d={[5, 4]} frente="#f5c84c" arriba="#f8da7f" canto="#c99a1f" />
    </g>
  );
}

// Tracto estacionado en el patio, más cerca que la estiba (va delante).
function TractoMini({ x, color }) {
  const y = 214;
  return (
    <g transform={`translate(${x} ${y}) scale(1.15) translate(${-x} ${-y})`}>
      <ellipse cx={x + 46} cy={y + 1} rx="52" ry="3" fill="#102a43" opacity="0.16" />
      <Contenedor x={x} y={y - 26} w={70} h={18} color={color} />
      <rect x={x - 2} y={y - 8} width={96} height={3} fill="#102a43" />
      <path d={`M${x + 72} ${y - 5} V${y - 22} H${x + 84} L${x + 92} ${y - 12} V${y - 5} Z`} fill="#f4f7f8" stroke="#102a43" strokeWidth="1.2" />
      {[x + 10, x + 56, x + 86].map((cx) => <circle key={cx} cx={cx} cy={y - 2} r="4" fill="#102a43" />)}
    </g>
  );
}

// Horizonte (capa lenta): costa lejana y buques chicos, 1520 de largo.
function Lejos() {
  return (
    <>
      <path d="M0 100 Q70 84 140 95 T300 90 T460 97 T620 88 T780 96 T940 86 T1100 95 T1260 89 T1420 96 L1520 100 Z" fill="#cfe2e2" opacity="0.8" />
      <rect x="0" y={HORIZONTE} width={MAR * 2} height={ORILLA - HORIZONTE} fill="#cdebe9" />
      {[[110, 0.24], [470, 0.3], [690, 0.2], [930, 0.28], [1280, 0.22]].map(([x, k]) => (
        <use key={x} href="#ie-buque" transform={`translate(${x} ${HORIZONTE + 6}) scale(${k})`} opacity="0.4" />
      ))}
    </>
  );
}

// Plano medio (capa rápida): mar abierto (0–760) y luego el puerto (760–1520).
// El patio se funde con el mar en sus dos bordes (máscara), así el cambio de
// un fondo a otro es gradual y no un corte.
function Cerca() {
  const fuga = MAR + 380;   // punto de fuga de las juntas del patio
  return (
    <>
      <rect x="0" y={ORILLA} width={MAR * 2} height={MUELLE - ORILLA} fill="url(#ie-mar)" />
      {/* Mar: buques más grandes cuanto más cerca (más abajo) */}
      <use href="#ie-buque" transform="translate(60 134) scale(0.55)" opacity="0.7" />
      <use href="#ie-buque" transform="translate(560 140) scale(0.6)" opacity="0.75" />
      <use href="#ie-buque" transform="translate(300 152) scale(0.85)" opacity="0.9" />
      <use href="#ie-buque" transform="translate(16 190) scale(0.75)" />
      <g fill="none" stroke="#ffffff" strokeLinecap="round" opacity="0.85">
        <path d="M40 126 q4 -3 8 0 t8 0 M520 124 q4 -3 8 0 t8 0 M420 130 q4 -3 8 0 t8 0" strokeWidth="1.2" />
        <path d="M180 150 q6 -4 12 0 t12 0 M680 156 q6 -4 12 0 t12 0" strokeWidth="1.8" />
        <path d="M120 178 q9 -5 18 0 t18 0 M620 196 q9 -5 18 0 t18 0 M240 206 q9 -5 18 0 t18 0" strokeWidth="2.4" />
      </g>
      <g fill="none" stroke="#102a43" strokeWidth="1.6" strokeLinecap="round" opacity="0.35">
        <path d="M520 40 q4 -4 8 0 q4 -4 8 0 M548 54 q3 -3 6 0 q3 -3 6 0
                 M120 34 q4 -4 8 0 q4 -4 8 0 M146 48 q3 -3 6 0 q3 -3 6 0
                 M300 22 q5 -5 10 0 q5 -5 10 0 M650 28 q3 -3 6 0 q3 -3 6 0
                 M420 46 q3 -3 6 0 q3 -3 6 0 M690 58 q4 -4 8 0 q4 -4 8 0" />
      </g>

      {/* Puerto: buque atracado y el patio en tierra firme */}
      <use href="#ie-buque" transform={`translate(${MAR + 150} ${ORILLA}) scale(0.85)`} opacity="0.9" />
      <g mask="url(#ie-fundido)">
        <rect x={MAR} y={ORILLA} width={MAR} height={MUELLE - ORILLA} fill="url(#ie-tierra)" />
        <g stroke="#d3dde0" strokeWidth="1.2">
          {[-700, -480, -300, -150, 0, 150, 300, 480, 700].map((dx) => (
            <path key={dx} d={`M${fuga + dx * 0.12} ${ORILLA} L${fuga + dx} ${MUELLE}`} />
          ))}
          {[124, 133, 146, 164, 190].map((y) => <path key={y} d={`M${MAR} ${y} H${MAR * 2}`} />)}
        </g>
        {/* Dentro de la máscara: en los bordes se funden con el mar junto con el patio */}
        <Bloques />
      </g>
      <Grua x={MAR + 180} />
      <Grua x={MAR + 300} />
      <TractoMini x={MAR + 215} color="#087e8b" />
      <TractoMini x={MAR + 430} color="#c9584b" />
    </>
  );
}

// Sol o luna en una de tres posiciones fijas según la hora local del usuario
// (usuario, 2026-11-19):
//   sol:  6:00–11:59 saliendo (izq.) · 12:00–17:59 arriba · 18:00–19:59 atardecer (der.)
//   luna: 20:00–22:59 saliendo (izq.) · 23:00–3:59 arriba · 4:00–5:59 ocultándose (der.)
// El cielo cerca del horizonte se tiñe: durazno al amanecer y al atardecer,
// azulado de noche.
const POSICIONES = { izquierda: 0.15, centro: 0.5, derecha: 0.85 };

function cielo(fecha) {
  const h = fecha.getHours();
  const esDia = h >= 6 && h < 20;
  const lugar = esDia
    ? (h < 12 ? 'izquierda' : h < 18 ? 'centro' : 'derecha')
    : (h >= 20 && h < 23 ? 'izquierda' : (h >= 23 || h < 4) ? 'centro' : 'derecha');
  const t = POSICIONES[lugar];
  const x = 40 + t * 680;
  // Más alto que antes (usuario, 2026-11-19); en el centro no pasa de y≈22
  // para que el halo no se corte con el borde de la escena.
  const y = HORIZONTE - 10 - Math.sin(Math.PI * t) * 68;
  const tinte = !esDia ? '#c9d4ec' : lugar !== 'centro' ? '#f9dcbf' : '#e6f5f4';
  return { esDia, x, y, tinte };
}

export default function InicioEscena({ ahora }) {
  const astro = cielo(ahora ?? new Date());
  return (
    <svg className="inicio-escena" viewBox="0 0 760 260" aria-hidden="true" focusable="false">
      <defs>
        {/* Nervaduras de los contenedores: solo las rayas; el color de cada uno va
            en su propio rect (currentColor en un patrón se toma de <defs>, no
            de quien lo usa, y salían todos negros). */}
        <pattern id="ie-nervios" width="7" height="10" patternUnits="userSpaceOnUse">
          {/* Lámina corrugada: cresta con luz y valle en sombra (usuario, 2026-12-03:
              los contenedores reales no son lisos) */}
          <rect x="0.4" width="2" height="10" fill="#fff" opacity="0.18" />
          <rect x="4.4" width="1.8" height="10" fill="#000" opacity="0.22" />
        </pattern>
        {/* Perspectiva atmosférica: el agua aclara hacia el horizonte */}
        <linearGradient id="ie-mar" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#c4e7e4" />
          <stop offset="1" stopColor="#7fc5c1" />
        </linearGradient>
        <linearGradient id="ie-cielo" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffffff" stopOpacity="0" />
          <stop offset="1" stopColor={astro.tinte} />
        </linearGradient>
        <linearGradient id="ie-tierra" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#eef3f4" />
          <stop offset="1" stopColor="#dbe4e7" />
        </linearGradient>
        <linearGradient id="ie-muelle" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#e4ebee" />
          <stop offset="1" stopColor="#cfdadd" />
        </linearGradient>
        {/* Luz de arriba y sombra abajo, para dar volumen a los contenedores */}
        {/* Cromo de las chimeneas: brillo al centro para que se lean como tubo */}
        <linearGradient id="ie-cromo" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#6f8a93" />
          <stop offset="0.45" stopColor="#eef3f5" />
          <stop offset="1" stopColor="#4f6a73" />
        </linearGradient>
        <linearGradient id="ie-volumen" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffffff" stopOpacity="0.14" />
          <stop offset="1" stopColor="#000000" stopOpacity="0.16" />
        </linearGradient>
        <linearGradient id="ie-fundido-grad" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#000" />
          <stop offset="0.1" stopColor="#fff" />
          <stop offset="0.9" stopColor="#fff" />
          <stop offset="1" stopColor="#000" />
        </linearGradient>
        <mask id="ie-fundido" maskUnits="userSpaceOnUse" x={MAR} y="0" width={MAR} height="260">
          <rect x={MAR} y="0" width={MAR} height="260" fill="url(#ie-fundido-grad)" />
        </mask>
        <filter id="ie-difuso" x="-10%" y="-200%" width="120%" height="500%">
          <feGaussianBlur stdDeviation="3" />
        </filter>
        <radialGradient id="ie-halo">
          <stop offset="0" stopColor={astro.esDia ? '#f5c84c' : '#7f93c4'} stopOpacity={astro.esDia ? 0.45 : 0.55} />
          <stop offset="1" stopColor={astro.esDia ? '#f5c84c' : '#7f93c4'} stopOpacity="0" />
        </radialGradient>
        {/* Luna creciente: un disco al que se le recorta otro desplazado */}
        <mask id="ie-creciente" maskUnits="userSpaceOnUse" x="-20" y="-20" width="40" height="40">
          <circle r="15" fill="#fff" />
          <circle cx="7" cy="-5" r="13" fill="#000" />
        </mask>
        {/* Buque portacontenedores, con la línea de flotación en y=0 */}
        {/* Buque portacontenedores en volumen (usuario, 2026-11-19): cubierta con
            su cara de arriba, contenedores y puente como cajas, y el casco con
            sombreado y la franja roja de la línea de flotación (y=0). */}
        <g id="ie-buque">
          <path d="M0 -10 L7 -15 H203 L196 -10 Z" fill="#2a4a68" />
          {BUQUE_CARGA.map(([x, y, color]) => (
            <Contenedor key={`${x}-${y}`} x={x} y={y} w={20} h={10} color={color} />
          ))}
          <Caja x={4} y={-34} w={14} h={24} d={[5, 4]} frente="#f4f7f8" arriba="#ffffff" canto="#c9d6db" />
          <rect x="6" y="-30" width="10" height="3" fill="#102a43" />
          <Caja x={8} y={-41} w={6} h={7} d={[3, 2]} frente="#c9584b" arriba="#e0857b" canto="#9e3a30" />
          <path d="M0 -10 H196 L186 4 H10 Z" fill="#102a43" />
          <path d="M0 -10 H196 L186 4 H10 Z" fill="url(#ie-volumen)" />
          <path d="M5 -3 H191 L189 0 H7 Z" fill="#c9584b" />
        </g>
      </defs>

      <rect x="0" y="0" width="760" height={HORIZONTE} fill="url(#ie-cielo)" />

      {/* Sol o luna, antes de la costa para que salga y se ponga tras ella */}
      <g className="ie-astro" transform={`translate(${astro.x.toFixed(1)} ${astro.y.toFixed(1)})`}>
        <circle r={astro.esDia ? 38 : 30} fill="url(#ie-halo)" />
        {astro.esDia
          ? <circle r="15" fill="#f5c84c" />
          // Luna: amarillo pálido con contorno dorado y halo azul, para que se
          // distinga del cielo claro (antes era blanca y se perdía).
          : <circle r="15" fill="#fbeeb8" stroke="#c9a03c" strokeWidth="1.5" mask="url(#ie-creciente)" />}
      </g>

      {/* Dos capas en bucle, cada una del doble de ancho y repetida dos veces
          para que el corte no se note (App.css: inicio-panorama). */}
      <g className="ie-lejos">
        <Lejos />
        <g transform={`translate(${MAR * 2} 0)`}><Lejos /></g>
      </g>
      <g className="ie-panorama">
        <Cerca />
        <g transform={`translate(${MAR * 2} 0)`}><Cerca /></g>
      </g>

      {/* Muelle en primer plano, con su canto iluminado */}
      <rect x="0" y={MUELLE} width="760" height={260 - MUELLE} fill="url(#ie-muelle)" />
      <path d={`M0 ${MUELLE} H760`} stroke="#ffffff" strokeWidth="2" />

      <g transform="translate(0 50)">
      <path className="ie-carril" d="M0 190 H760" stroke="#b9c8cd" strokeWidth="3" strokeDasharray="22 16" />
      <Convoy />
      </g>
    </svg>
  );
}
