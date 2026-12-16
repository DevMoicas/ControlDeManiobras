"""MANTENIMIENTO PREVENTIVO por kilometraje (usuario, 2026-12-16).

Cada unidad propia lleva los km recorridos desde su último mantenimiento
PREVENTIVO y un color según el límite y el margen de su tipo:

    en_orden (sin color) | límite → VERDE → límite + margen/2 → NARANJA →
    límite + margen → ROJO

Los km salen del ODÓMETRO que traen los reportes de viaje (última lectura menos la
del mantenimiento), no de sumar viajes: en la NO.08 la suma veía 15,490 km de los
35,069 que avanzó, porque hay viajes sin reporte y reportes sin km.

Una lectura mal tecleada (9,401,670 por 940,167) inventaría un rojo. Las lecturas
se ordenan y se parten donde hay un SALTO imposible: solo valen las del tramo del
mantenimiento, y las que quedan por encima se devuelven para corregirlas. No usa
las fechas de los reportes, que muchos no tienen: el odómetro ya ordena.
"""
import unicodedata
from collections import defaultdict

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Mantenimiento, ReporteViaje, Tracto

# {tipo del catálogo: (límite, margen)} en km, dictados por el usuario.
LIMITES = {
    'trailer': (22000, 4000),
    'thorton': (15000, 3000),
    'rabon':   (12000, 3000),
    '1 ton':   (10000, 1000),
    '1-2 ton': (10000, 1000),
}

# Medido el 2026-12-16: los huecos reales entre lecturas llegan a 32,000 km y los
# errores de captura saltan más de 480,000.
# ponytail: un error MENOR que esto no se detecta; si pasa, cruzar con las fechas.
SALTO = 50000


def limites(tipo):
    """(límite, margen) del tipo, sin contar acentos ni mayúsculas; None si no tiene."""
    sin_acentos = unicodedata.normalize('NFD', tipo or '').encode('ascii', 'ignore').decode()
    return LIMITES.get(' '.join(sin_acentos.lower().split()))


def color(recorrido, limite, margen):
    if recorrido < limite:
        return 'en_orden'
    if recorrido <= limite + margen / 2:
        return 'verde'
    return 'naranja' if recorrido <= limite + margen else 'rojo'


def _tramos(lecturas):
    """Las lecturas [(km, folio)] ordenadas y partidas en cada SALTO."""
    tramos = []
    for lectura in sorted(lecturas):
        if tramos and lectura[0] - tramos[-1][-1][0] <= SALTO:
            tramos[-1].append(lectura)
        else:
            tramos.append([lectura])
    return tramos


def situacion(tipo, lecturas, km_mantenimiento):
    """Estado de una unidad. `lecturas`: [(km, folio)] de sus reportes de viaje."""
    par = limites(tipo)
    limite, margen = par or (None, None)
    datos = {'limite': limite, 'margen': margen, 'km_actual': None, 'recorrido': None, 'revisar': []}
    if km_mantenimiento is None:
        if lecturas:  # sin mantenimiento que ancle, el tramo con más lecturas
            datos['km_actual'] = max(_tramos(lecturas), key=len)[-1][0]
        return {**datos, 'estado': 'sin_registro'}

    ancla = (km_mantenimiento, '')
    tramos = _tramos([*lecturas, ancla])
    i = next(i for i, t in enumerate(tramos) if ancla in t)
    if len(tramos) > 1 and len(tramos[i]) == 1:
        # Ningún viaje anda cerca: el km del mantenimiento o los reportes están mal.
        return {**datos, 'estado': 'revisar'}
    datos['km_actual'] = tramos[i][-1][0]
    datos['recorrido'] = round(datos['km_actual'] - km_mantenimiento, 2)
    datos['revisar'] = sorted({folio for t in tramos[i + 1:] for _, folio in t})
    return {**datos, 'estado': color(datos['recorrido'], *par) if par else 'sin_limite'}


class MantenimientoPreventivoView(APIView):
    """GET /api/mantenimiento-preventivo/ — todas las unidades propias con su color.
    Para cualquier usuario con sesión, como los demás avisos y Mantenimiento."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        lecturas = defaultdict(list)
        for unidad, folio, *kms in ReporteViaje.objects.values_list(
                'unidad', 'folio', 'km_inicial', 'km_final'):
            lecturas[(unidad or '').strip().upper()] += [
                (float(km), folio or '') for km in kms if km]  # 0: sin capturar
        # El último preventivo de cada unidad: DISTINCT ON se queda con el primero.
        ultimos = {u.strip().upper(): (fecha, float(km)) for u, fecha, km in
                   Mantenimiento.objects.filter(preventivo=True).exclude(unidad='')
                   .order_by('unidad', '-fecha', '-id').distinct('unidad')
                   .values_list('unidad', 'fecha', 'kilometraje')}

        filas = []
        for t in Tracto.objects.order_by('no_eco'):
            placas = t.placas.strip().upper()
            fecha, km = ultimos.get(placas, (None, None))
            filas.append({
                'id': t.id, 'no_eco': t.no_eco, 'unidad': t.unidad, 'placas': t.placas, 'tipo': t.tipo,
                'fecha_mantenimiento': fecha,
                'km_mantenimiento': km,
                **situacion(t.tipo, lecturas[placas], km),
            })
        return Response(filas)
