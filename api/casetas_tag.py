"""Gastos TAG (usuario, 2026-11-26): leer el CSV del proveedor del TAG, guardar
las casetas nuevas y ligarlas al viaje (maniobra + folio) que les toca.

Reglas del usuario para saber donde empieza un viaje (2026-11-26, ajustadas
con el CSV de todo el ano). Las unidades se resguardan en Manzanillo o en Lazaro
Cardenas; el puerto de la maniobra es el de su origen o destino, y Colima usa la
carretera de Manzanillo.

  Puerto      Cruce de salida
  Lazaro      FELICIANO carril CARDENAS-... ; si no se cobro, LAS CANAS carril
              CARDENAS-... justo tras una pausa
  Manzanillo  ARMERIA carril MANZANILLO-... ; o SAN MARCOS II, SAYULA o SAYULA
              REMOTA justo tras una pausa (su carril no dice el sentido: la
              pausa en el puerto si; de regreso van antes de la pausa)

· Pausa: PAUSA horas o mas sin cruzar (cargando o descargando).
· Inicio: el primer cruce de salida de la unidad entre el dia de RUTA INICIO (o
  la fecha PIS si no hay) y los DIAS_INICIO dias siguientes; nunca antes. Si no
  hay ninguno (no se cobro), la primera caseta tras una pausa en esa ventana,
  salvo que la unidad siga en ruta: salio de un puerto en los DIAS_INICIO dias
  anteriores y no ha llegado a ninguno (es el regreso de un viaje sin maniobra).
· El viaje se queda con todo lo que cruza hasta la salida del siguiente viaje de
  la unidad, regreso vacio incluido: carga suelta acaba en cualquier puerto y el
  carril de llegada no siempre se cobra. Si sigue en ruta, la siguiente carga
  completa el resto.
· Folio de la unidad que lo hizo (folio o folio_2 en un Full repartido).
· No se ligan: sin tipo de servicio, sin puerto o sin fecha, ni los fletes
  locales (destino a una BODEGA o al mismo puerto: no salen de la ciudad). Sus
  casetas quedan sin ligar o en el viaje anterior, y cuentan en los dashboards.
"""
import csv
import io
import re
import unicodedata
from datetime import datetime, time, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Q, Sum

from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework_simplejwt.authentication import JWTAuthentication

from .db_context import get_db_alias
from .models import CasetaTag, Gasto, Maniobra, Tracto

ZONA = ZoneInfo('America/Mexico_City')  # la hora del CSV es la de operacion
DIAS_INICIO = 3
PAUSA = timedelta(hours=8)  # ponytail: 4, 8 y 12 h dieron lo mismo con el CSV del ano
TAM_MAXIMO = 2 * 1024 * 1024
COLUMNAS = {'tag': 'TAG', 'unidad': 'NO.ECONOMICO', 'fecha': 'FECHA', 'hora': 'HORA',
            'caseta': 'CASETA', 'carril': 'CARRIL', 'importe': 'IMPORTE', 'consecar': 'CONSECAR'}

MANZANILLO, LAZARO = 'manzanillo', 'lazaro'


def _norm(texto):
    """Mayusculas sin acentos ni espacios de sobra: 'Lázaro C ' -> 'LAZARO C'."""
    sin_acentos = unicodedata.normalize('NFKD', texto or '').encode('ascii', 'ignore').decode()
    return ' '.join(sin_acentos.upper().split())


# ── Lectura del CSV ──────────────────────────────────────────────────────────
def _importe(texto):
    """'-$1,511.00' -> Decimal('1511.00'). El cargo viene en negativo."""
    try:
        return abs(Decimal(re.sub(r'[^\d.\-]', '', texto or '')))
    except InvalidOperation:
        raise ValueError(f'importe no valido: {texto!r}')


def _fecha_hora(fecha, hora):
    """'22/11/2026', '15:41' o '15:41:08' -> datetime con la zona de operacion."""
    d = datetime.strptime(fecha.strip(), '%d/%m/%Y').date()
    partes = [int(p) for p in hora.strip().split(':')]
    if len(partes) not in (2, 3):
        raise ValueError(f'hora no valida: {hora!r}')
    return datetime.combine(d, time(*partes), tzinfo=ZONA)


def leer(contenido):
    """bytes del CSV -> (filas, errores). Cada fila es un dict listo para
    CasetaTag; `errores` son los renglones que no se pudieron leer."""
    texto = contenido.decode('utf-8-sig')
    lector = csv.reader(io.StringIO(texto))
    cabecera = [_norm(c) for c in next(lector, [])]
    faltan = [c for c in COLUMNAS.values() if c not in cabecera]
    if faltan:
        raise ValueError(f'Al CSV le faltan columnas: {", ".join(faltan)}.')
    idx = {k: cabecera.index(v) for k, v in COLUMNAS.items()}
    filas, errores = [], []
    for n, renglon in enumerate(lector, start=2):
        if not any(c.strip() for c in renglon):
            continue
        try:
            v = {k: (renglon[i] if i < len(renglon) else '').strip() for k, i in idx.items()}
            filas.append({
                'tag': v['tag'][:40], 'unidad': _norm(v['unidad']).replace(' ', ''),
                'fecha_hora': _fecha_hora(v['fecha'], v['hora']), 'caseta': v['caseta'][:100],
                'carril': v['carril'][:100], 'importe': _importe(v['importe']),
                'consecar': v['consecar'][:30],
            })
        except (ValueError, TypeError) as e:
            errores.append(f'Renglon {n}: {e}')
    return filas, errores


def _numeros(tag):
    return re.sub(r'\D', '', tag or '')


# Lo que identifica un cobro. Consecar solo no basta: el proveedor lo reusa
# entre unidades, casetas y fechas, y hay cobros dobles reales con el mismo
# (CSV del ano, 2026-11-26). Es el UNIQUE casetatag_cobro_unico.
COBRO = ('tag', 'fecha_hora', 'caseta', 'importe', 'consecar')


def _clave(f):
    return tuple(f[k] for k in COBRO)


def cargar(contenido):
    """Guarda las casetas nuevas de unidades propias y liga sus unidades.
    Devuelve el resumen para la pantalla."""
    filas, errores = leer(contenido)
    # La unidad sale del TAG PASE del tracto (usuario, 2026-11-26): solo cuentan
    # sus numeros ('IMDM28594296..' = '28594296'). TAG sin registrar o repetido
    # en dos tractos: respaldo por las placas de No.Economico.
    por_tag, repetidos = {}, set()
    for tag, placas in Tracto.objects.exclude(tag__isnull=True).values_list('tag', 'placas'):
        n = _numeros(tag)
        if n:
            if n in por_tag:
                repetidos.add(n)
            por_tag[n] = _norm(placas).replace(' ', '')
    for f in filas:
        n = _numeros(f['tag'])
        if n in por_tag and n not in repetidos:
            f['unidad'] = por_tag[n]
    propias = {_norm(p).replace(' ', '') for p in Tracto.objects.values_list('placas', flat=True)}
    ajenas = sorted({f['unidad'] for f in filas if f['unidad'] not in propias})
    filas = [f for f in filas if f['unidad'] in propias]

    with transaction.atomic(using=get_db_alias()):
        ya = set(CasetaTag.objects.filter(fecha_hora__in={f['fecha_hora'] for f in filas})
                 .values_list(*COBRO))
        nuevas = []
        for f in filas:
            if _clave(f) in ya:
                continue
            ya.add(_clave(f))  # tambien descarta el repetido dentro del mismo archivo
            nuevas.append(CasetaTag(**f))
        # ignore_conflicts: si otra carga simultanea ya lo metio, el UNIQUE manda.
        CasetaTag.objects.bulk_create(nuevas, ignore_conflicts=True)
        ligar({f['unidad'] for f in filas})
    return {'nuevas': len(nuevas), 'repetidas': len(filas) - len(nuevas),
            'ajenas': ajenas, 'errores': errores}


# ── Ligado a maniobras ───────────────────────────────────────────────────────
def _puerto(lugar):
    n = _norm(lugar)
    if 'MANZANILLO' in n or 'COLIMA' in n:
        return MANZANILLO
    if n.startswith('LAZARO') or 'CARDENAS' in n:
        return LAZARO
    return None


def puerto_de(maniobra):
    return _puerto(maniobra.origen) or _puerto(maniobra.destino)


def es_local(maniobra):
    """Flete local: no sale de la ciudad (a una bodega o al mismo puerto)."""
    destino = _norm(maniobra.destino)
    if 'BODEGA' in destino:
        return True
    # Colima no es el puerto: Manzanillo -> Colima si sale de la ciudad.
    return 'COLIMA' not in destino + _norm(maniobra.origen) and _puerto(destino) is not None and _puerto(destino) == _puerto(maniobra.origen)


def _sentido(carril):
    """Primera plaza del carril, con '-' o '+': 'CARDENAS-FELICIANO' -> 'CARDENAS'."""
    return _norm(re.split(r'[-+]', carril or '')[0])


MARCAS_MANZANILLO = ('SAN MARCOS II', 'SAYULA', 'SAYULA REMOTA')


def _tras_pausa(casetas, i):
    return i == 0 or casetas[i].fecha_hora - casetas[i - 1].fecha_hora >= PAUSA


def es_llegada(casetas, i):
    """¿En el cruce `i` la unidad llega a un puerto? Las de Manzanillo sin
    sentido cuentan si detras viene una pausa (se quedo en el puerto)."""
    c = casetas[i]
    nombre, carril = _norm(c.caseta), _norm(c.carril).replace('+', '-')
    if 'FELICIANO' in nombre:
        return carril.startswith('FELICIANO-CARDENAS')
    if 'ARMERIA' in nombre:
        return _sentido(c.carril).startswith('ARMERIA')
    return nombre in MARCAS_MANZANILLO and (i + 1 == len(casetas) or _tras_pausa(casetas, i + 1))


def en_ruta(casetas, i):
    """Salio de un puerto en los DIAS_INICIO dias antes de `i` y no ha llegado."""
    limite = casetas[i].fecha_hora - timedelta(days=DIAS_INICIO)
    for j in range(i - 1, -1, -1):
        if casetas[j].fecha_hora < limite or es_llegada(casetas, j):
            return False
        if salida_de(casetas, j):
            return True
    return False


def salida_de(casetas, i):
    """Puerto del que sale la unidad en el cruce `i`, o None si no es salida."""
    c = casetas[i]
    nombre, sentido = _norm(c.caseta), _sentido(c.carril)
    if 'FELICIANO' in nombre and sentido.startswith('CARDENAS'):
        return LAZARO
    if 'ARMERIA' in nombre and sentido.startswith('MANZANILLO'):
        return MANZANILLO
    if not _tras_pausa(casetas, i):
        return None
    if 'LAS CANAS' in nombre and sentido.startswith('CARDENAS'):
        return LAZARO
    return MANZANILLO if nombre in MARCAS_MANZANILLO else None


def _dia_de(maniobra):
    """Dia de referencia del inicio: RUTA INICIO (en hora de operacion) o la
    fecha PIS. `ruta_inicio` es timestamp sin zona guardado en UTC (ver
    views._fecha_de_ruta_inicio)."""
    if maniobra.ruta_inicio:
        instante = maniobra.ruta_inicio
        if instante.tzinfo is None:
            instante = instante.replace(tzinfo=dt_timezone.utc)
        return instante.astimezone(ZONA).date()
    return maniobra.fecha_pis


def _viajes(unidad):
    """(maniobra, folio, puerto, desde, hasta) de cada viaje ligable de la
    unidad, del mas antiguo al mas reciente."""
    viajes = []
    for m in Maniobra.objects.filter(Q(unidad__iexact=unidad) | Q(unidad_2__iexact=unidad),
                                     tipo_servicio__in=('full', 'sencillo', 'carga_suelta')):
        puerto, dia = puerto_de(m), _dia_de(m)
        if not puerto or not dia or es_local(m):
            continue
        desde = datetime.combine(dia, time.min, tzinfo=ZONA)
        folio = m.folio if _norm(m.unidad).replace(' ', '') == unidad else m.folio_2
        viajes.append((m, folio or '', puerto, desde, desde + timedelta(days=DIAS_INICIO + 1)))
    return sorted(viajes, key=lambda v: (v[3], v[0].pk))


def asignar(casetas, viajes):
    """{indice de caseta: (maniobra, folio)}. `casetas` en orden de fecha y
    `viajes` del mas antiguo al mas reciente. Cada viaje empieza despues de la
    salida del anterior, y este se queda con todo hasta ahi."""
    inicios, cursor = [], -1
    for m, folio, puerto, desde, hasta in viajes:
        ventana = []
        for i in range(cursor + 1, len(casetas)):
            if casetas[i].fecha_hora >= hasta:
                break
            if casetas[i].fecha_hora >= desde:
                ventana.append(i)
        salidas = [(i, salida_de(casetas, i)) for i in ventana]
        inicio = next((i for i, p in salidas if p == puerto), None)
        if inicio is None:
            # Respaldo (no se cobro su salida): la primera caseta tras una pausa,
            # antes de que la unidad salga del otro puerto, que ya es otro viaje,
            # y sin quedarse el regreso de otro viaje (en_ruta).
            for i, p in salidas:
                if p is not None:
                    break
                if _tras_pausa(casetas, i) and not en_ruta(casetas, i):
                    inicio = i
                    break
        if inicio is not None:
            inicios.append((inicio, m, folio))
            cursor = inicio
    asignadas = {}
    for k, (inicio, m, folio) in enumerate(inicios):
        hasta = inicios[k + 1][0] if k + 1 < len(inicios) else len(casetas)
        for j in range(inicio, hasta):
            asignadas[j] = (m, folio)
    return asignadas


def ligar(unidades=None):
    """Vuelve a ligar las casetas de esas unidades (todas si None) y actualiza
    gasto_tag de cada maniobra que gano o perdio casetas. Devuelve cuantas
    casetas cambiaron de viaje.

    Todo en una transaccion del alias del hilo (como facturacion.py): un
    atomic() sin `using` abre la de 'default' mientras el router escribe por
    'standard', y no protegeria nada."""
    with transaction.atomic(using=get_db_alias()):
        if unidades is None:
            unidades = set(CasetaTag.objects.values_list('unidad', flat=True).distinct())
        tocadas, cambios = set(), []
        for unidad in unidades:
            casetas = list(CasetaTag.objects.filter(unidad=unidad).order_by('fecha_hora', 'id'))
            asignadas = asignar(casetas, _viajes(unidad))
            for i, c in enumerate(casetas):
                m, folio = asignadas.get(i, (None, ''))
                nuevo = m.pk if m else None
                if (c.maniobra_id, c.folio) != (nuevo, folio):
                    tocadas.update(x for x in (c.maniobra_id, nuevo) if x)
                    c.maniobra_id, c.folio = nuevo, folio
                    cambios.append(c)
        CasetaTag.objects.bulk_update(cambios, ['maniobra', 'folio'])
        volcar_al_gasto(tocadas)
    return len(cambios)


def volcar_al_gasto(maniobra_ids):
    """Gasto.gasto_tag = suma de las casetas ligadas a la maniobra. Es la unica
    via que lo escribe (GastoSerializer lo tiene de solo lectura, usuario
    2026-11-26). Mismo criterio que volcar_diesel_al_gasto: si la maniobra no
    tiene gasto no se crea; sus casetas cuentan en los dashboards como sin gasto."""
    totales = dict(CasetaTag.objects.filter(maniobra_id__in=maniobra_ids)
                   .values_list('maniobra_id').annotate(t=Sum('importe')))
    for gasto in Gasto.objects.filter(maniobra_id__in=maniobra_ids):
        total = totales.get(gasto.maniobra_id)
        if gasto.gasto_tag != total:
            gasto.gasto_tag = total
            gasto.save()  # save() y no update(): recalcula gastos_totales


def sin_gasto():
    """Casetas que NO estan en ningun gasto_tag: sin ligar o de una maniobra sin
    gasto. Son las que los dashboards suman aparte para no perder ninguna."""
    con_gasto = Gasto.objects.values('maniobra_id')
    return CasetaTag.objects.filter(Q(maniobra__isnull=True) | ~Q(maniobra_id__in=con_gasto))


# ── API ──────────────────────────────────────────────────────────────────────


class CasetaTagSerializer(serializers.ModelSerializer):
    class Meta:
        model = CasetaTag
        fields = ('id', 'tag', 'unidad', 'fecha_hora', 'caseta', 'carril', 'importe',
                  'consecar', 'maniobra', 'folio')
        read_only_fields = fields


class CasetaTagViewSet(mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Gastos TAG: consultar y cargar, todos; borrar, solo admin (usuario,
    2026-11-26, mismo criterio que Mantenimiento). Las casetas solo entran por
    el CSV: no hay alta ni edicion a mano."""
    serializer_class       = CasetaTagSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def get_queryset(self):
        qs = CasetaTag.objects.all()  # ordering del modelo: lo mas reciente primero
        p = self.request.query_params
        if p.get('unidad'):
            qs = qs.filter(unidad=p['unidad'])
        if p.get('ligada') in ('si', 'no'):
            qs = qs.filter(maniobra__isnull=p['ligada'] == 'no')
        return qs

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response({'detail': 'No tienes permisos para eliminar registros.'},
                            status=status.HTTP_403_FORBIDDEN)
        caseta = self.get_object()
        with transaction.atomic(using=get_db_alias()):
            caseta.delete()
            if caseta.maniobra_id:
                volcar_al_gasto({caseta.maniobra_id})
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['post'], parser_classes=[MultiPartParser, FormParser])
    def cargar(self, request):
        archivo = request.FILES.get('archivo')
        if not archivo:
            return Response({'detail': 'Falta el CSV.'}, status=status.HTTP_400_BAD_REQUEST)
        if archivo.size > TAM_MAXIMO:
            return Response({'detail': 'El CSV pasa de 2 MB.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            return Response(cargar(archivo.read()))
        except (ValueError, UnicodeDecodeError) as e:
            mensaje = 'El archivo no es un CSV en UTF-8.' if isinstance(e, UnicodeDecodeError) else str(e)
            return Response({'detail': mensaje}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['post'])
    def religar(self, request):
        return Response({'cambios': ligar()})
