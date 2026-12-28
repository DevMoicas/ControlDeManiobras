"""Inventario de piezas (usuario, 2026-12-18 y 2026-12-23).

    disponible = comprado (gastos de Stock) - usado (Mantenimiento) + ajustes

Se calcula al consultar, sin contador guardado: editar o borrar un registro
corrige el inventario solo. Las piezas se comparan por nombre sin importar
mayusculas ni espacios. Diseno: docs/planes/PLAN_INVENTARIO_SALIDAS.md (main).
"""
import re

from django.db import connections, transaction
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .dashboards import normalizar
from .db_context import get_db_alias
from .facturacion import ZONA_OPERACION, cargo_de
from .models import AjusteInventario, GastoMantenimiento, Mantenimiento

# Sin acentos: empleados.cargo es texto libre ('Mecánico', 'MECANICO').
CARGOS_AJUSTE = {'MECANICO', 'COORDINADOR', 'COORDINADOR NOCTURNO'}
MAXIMO = 1_000_000
# Numero propio del candado de PostgreSQL; ningun otro sitio usa advisory locks.
_CANDADO = 20261223


def puede_ajustar(usuario):
    return usuario.is_staff or normalizar(cargo_de(usuario)) in CARGOS_AJUSTE


def clave(nombre):
    return ' '.join(nombre.split()).casefold()


def limpiar_piezas(piezas):
    """[{'pieza', 'cantidad'}] validada y recortada; la usan compras y salidas."""
    if not isinstance(piezas, list):
        raise serializers.ValidationError('Las piezas van en una lista.')
    if len(piezas) > 200:
        raise serializers.ValidationError('Máximo 200 piezas por registro.')
    limpias = []
    for p in piezas:
        nombre = p.get('pieza') if isinstance(p, dict) else None
        cantidad = p.get('cantidad') if isinstance(p, dict) else None
        # bool es int en Python: True no es una cantidad. PostgreSQL no guarda \x00
        # ni sustitutos Unicode sueltos.
        if not (isinstance(nombre, str) and nombre.strip() and len(nombre) <= 255
                and not re.search('[\x00\ud800-\udfff]', nombre)
                and isinstance(cantidad, int) and not isinstance(cantidad, bool)
                and 1 <= cantidad <= MAXIMO):
            raise serializers.ValidationError('Cada pieza lleva nombre y una cantidad entera mayor que 0.')
        limpias.append({'pieza': nombre.strip(), 'cantidad': cantidad})
    return limpias


def existencias():
    """{clave: {'pieza', 'cantidad'}}. El nombre se ensena como se escribio la
    primera vez al comprarla o ajustarla.
    ponytail: suma en Python sobre todos los registros con piezas; pasar a SQL o
    a una tabla de piezas si crecen a miles."""
    total = {}

    def sumar(nombre, cantidad):
        fila = total.setdefault(clave(nombre), {'pieza': nombre.strip(), 'cantidad': 0})
        fila['cantidad'] += cantidad

    for lista in GastoMantenimiento.objects.filter(tipo='stock').order_by('id').values_list('piezas', flat=True):
        for p in lista or []:
            sumar(p['pieza'], p['cantidad'])
    for nombre, cantidad in AjusteInventario.objects.order_by('id').values_list('pieza', 'cantidad'):
        sumar(nombre, cantidad)
    for lista in Mantenimiento.objects.filter(piezas__isnull=False).order_by('id').values_list('piezas', flat=True):
        for p in lista or []:
            sumar(p['pieza'], -p['cantidad'])
    return total


def _bloquear():
    """Hasta el fin de la transaccion, nadie mas mueve el inventario: dos
    registros a la vez no gastan la misma pieza."""
    with connections[get_db_alias()].cursor() as c:
        c.execute('SELECT pg_advisory_xact_lock(%s)', [_CANDADO])


def mover(escribir):
    """Ejecuta `escribir()` y lo deshace con un 400 si deja una pieza en negativo.

    Escribir y luego comprobar cubre con una regla crear, editar, renombrar,
    cambiar de tipo y borrar. Solo cuenta lo que ESTE cambio empeora: un negativo
    que viniera de tocar la base a mano no bloquea los demas registros."""
    with transaction.atomic(using=get_db_alias()):
        _bloquear()
        antes = existencias()
        registro = escribir()
        for k, fila in existencias().items():
            previo = antes.get(k, {'cantidad': 0})['cantidad']
            if fila['cantidad'] >= 0 or fila['cantidad'] >= previo:
                continue
            nombre = antes.get(k, fila)['pieza']
            if not isinstance(registro, Mantenimiento):
                raise ValidationError({'detail': f'«{nombre}» ya se usó en mantenimientos: '
                                                 f'este cambio la dejaría en {fila["cantidad"]}.'})
            if k not in antes:
                raise ValidationError({'detail': f'«{nombre}» no está en el inventario.'})
            # Lo que este registro puede usar: lo que quedaria sin contarlo a el.
            suyas = sum(p['cantidad'] for p in registro.piezas if clave(p['pieza']) == k)
            raise ValidationError({'detail': f'No alcanza «{nombre}»: quedan {max(fila["cantidad"] + suyas, 0)}.'})
        return registro


class MueveInventario:
    """Para los viewsets cuyos registros suman o restan piezas."""

    # El candado va antes de leer el registro: con uno leido antes, guardar otro
    # campo devolveria las piezas a lo que eran o resucitaria uno recien borrado.
    def update(self, request, *args, **kwargs):
        with transaction.atomic(using=get_db_alias()):
            _bloquear()
            return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        with transaction.atomic(using=get_db_alias()):
            _bloquear()
            return super().destroy(request, *args, **kwargs)

    def perform_create(self, serializer):
        mover(serializer.save)

    def perform_update(self, serializer):
        mover(serializer.save)

    def perform_destroy(self, instance):
        mover(lambda: instance.delete() and None)


class AjusteSerializer(serializers.Serializer):
    pieza = serializers.CharField(max_length=255)
    contada = serializers.IntegerField(min_value=0, max_value=MAXIMO)
    motivo = serializers.CharField(max_length=255)


class InventarioViewSet(viewsets.ViewSet):
    """Pestana Inventario: todos consultan; ajustar, puede_ajustar()."""

    def list(self, request):
        total = existencias()
        return Response([total[k] for k in sorted(total)])

    @action(detail=False, methods=['get'])
    def acceso(self, request):
        return Response({'ajustar': puede_ajustar(request.user)})

    @action(detail=False, methods=['get'])
    def historial(self, request):
        """Compras, usos y ajustes de ?pieza=, lo mas reciente primero."""
        k = clave(request.query_params.get('pieza', ''))
        filas = []

        def apuntar(fecha, creado, movimiento, cantidad, detalle):
            filas.append((fecha, creado, {'fecha': fecha, 'movimiento': movimiento,
                                          'cantidad': cantidad, 'detalle': detalle}))

        for g in GastoMantenimiento.objects.filter(tipo='stock'):
            for p in g.piezas or []:
                if clave(p['pieza']) == k:
                    apuntar(g.fecha, g.creado_en, 'Compra', p['cantidad'], g.proveedor)
        for m in Mantenimiento.objects.filter(piezas__isnull=False):
            for p in m.piezas or []:
                if clave(p['pieza']) == k:
                    apuntar(m.fecha, m.creado_en, 'Uso', -p['cantidad'], m.unidad or m.remolque)
        for a in AjusteInventario.objects.all():
            if clave(a.pieza) == k:
                apuntar(timezone.localtime(a.creado_en, ZONA_OPERACION).date(), a.creado_en,
                        'Ajuste', a.cantidad, f'{a.motivo} · {a.usuario}')
        filas.sort(key=lambda f: f[:2], reverse=True)
        return Response([f[2] for f in filas])

    @action(detail=False, methods=['post'])
    def ajustar(self, request):
        """Se manda lo CONTADO y se guarda la diferencia, calculada con el
        inventario bloqueado. Sin editar ni borrar: un error se corrige con otro."""
        if not puede_ajustar(request.user):
            raise PermissionDenied('No tienes permiso para ajustar el inventario.')
        datos = AjusteSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        datos = datos.validated_data
        with transaction.atomic(using=get_db_alias()):
            _bloquear()
            fila = existencias().get(clave(datos['pieza']), {'pieza': datos['pieza'], 'cantidad': 0})
            diferencia = datos['contada'] - fila['cantidad']
            if not diferencia:
                raise ValidationError({'detail': f'«{fila["pieza"]}» ya tiene {fila["cantidad"]}: no hay nada que ajustar.'})
            AjusteInventario.objects.create(pieza=fila['pieza'], cantidad=diferencia, motivo=datos['motivo'],
                                            usuario=request.user.get_username())
        return Response({'pieza': fila['pieza'], 'cantidad': datos['contada']}, status=status.HTTP_201_CREATED)
