import re
from datetime import date
from functools import cached_property
from decimal import Decimal, ROUND_HALF_UP
from rest_framework import serializers
from .models import fecha_de_ingreso, Tracto, Remolque, Chofer, Maniobra, Gasto, Vacio, Empleado, Patio, Cliente, ClientePrincipal, Origen, Destino, MovimientoLocal, Transportista, Cargo, UnidadTercero, OperadorTercero, DispositivoConfianza, Folio, CostoExtra, ManiobraCostoExtra, Pendiente, TorreControl, TorreFolio, BOLITAS_POR_UNIDAD, ReporteViaje, CargaCombustible, NominaEmpleado, VacacionDia, GastoMantenimiento, Mantenimiento
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import Token
from django.core.validators import RegexValidator, MinLengthValidator, MaxLengthValidator
from django.db import transaction, models
from django.db.models import Q
from django_otp import devices_for_user, match_token
from .db_context import get_db_alias
from . import confianza
from .facturacion import puede_finanzas, ve_rendimiento

class TractoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tracto
        fields = '__all__'

    def validate_no_eco(self, value):
        MinLengthValidator(1)(value)
        MaxLengthValidator(20)(value)
        return value

    def validate_placas(self, value):
        MinLengthValidator(6)(value)
        MaxLengthValidator(8)(value)
        RegexValidator(
            regex=r'^[A-Z0-9\-]+$',
            message='Las placas solo pueden contener letras mayúsculas, números y guiones.'
        )(value)
        return value

class RemolqueSerializer(serializers.ModelSerializer):
    class Meta:
        model = Remolque
        fields = '__all__'

    def validate_no_eco(self, value):
        # Opcional: '' se guarda como NULL, o dos remolques sin numero chocarian
        # con el UNIQUE de la columna.
        value = (value or '').strip()
        return value or None


class _UnidadORemolqueSerializer(serializers.ModelSerializer):
    """Base de Mantenimiento y GastoMantenimiento: un vehiculo propio O un
    remolque del catalogo, nunca los dos ni ninguno (usuario, 2026-11-25)."""

    class Meta:
        fields = '__all__'
        read_only_fields = ['creado_en']
        # El apiClient del frontend manda null en vez de '' para el que no se
        # eligio: se acepta y se guarda como '' (la columna es NOT NULL).
        extra_kwargs = {'unidad': {'allow_null': True}, 'remolque': {'allow_null': True}}

    # El selector del frontend ya lo limita; esto lo hace cumplir.
    def validate_unidad(self, value):
        value = (value or '').strip()
        if value and not Tracto.objects.filter(placas=value).exists():
            raise serializers.ValidationError('La unidad no es una unidad propia.')
        return value

    def validate_remolque(self, value):
        value = (value or '').strip()
        if value and not Remolque.objects.filter(placas=value).exists():
            raise serializers.ValidationError('El remolque no está en el catálogo.')
        return value

    def validate(self, attrs):
        # En un PATCH que no toca estos campos manda lo que ya tenia el registro.
        unidad = attrs.get('unidad', getattr(self.instance, 'unidad', ''))
        remolque = attrs.get('remolque', getattr(self.instance, 'remolque', ''))
        if bool(unidad) == bool(remolque):
            raise serializers.ValidationError('Elige un vehículo o un remolque, no los dos.')
        return attrs


class MantenimientoSerializer(_UnidadORemolqueSerializer):
    class Meta(_UnidadORemolqueSerializer.Meta):
        model = Mantenimiento
        extra_kwargs = {**_UnidadORemolqueSerializer.Meta.extra_kwargs,
                        'descripcion_pieza': {'required': False, 'allow_blank': True, 'allow_null': True}}

    def validate_descripcion_pieza(self, value):
        return value or ''      # el null que manda el apiClient se guarda como ''

    def validate(self, attrs):
        # La pieza es opcional solo en un preventivo (usuario, 2026-12-16).
        attrs = super().validate(attrs)
        if not (attrs.get('preventivo', getattr(self.instance, 'preventivo', True))
                or attrs.get('descripcion_pieza', getattr(self.instance, 'descripcion_pieza', ''))):
            raise serializers.ValidationError(
                {'detail': 'Describe la pieza: solo es opcional en un mantenimiento preventivo.'})
        return attrs


class GastoMantenimientoSerializer(_UnidadORemolqueSerializer):
    class Meta(_UnidadORemolqueSerializer.Meta):
        model = GastoMantenimiento
        extra_kwargs = {**_UnidadORemolqueSerializer.Meta.extra_kwargs,
                        'proveedor': {'allow_null': True}, 'no_factura': {'allow_null': True},
                        # En stock no hay descripcion; validate() la exige en reparacion.
                        'descripcion': {'required': False, 'allow_null': True}}

    # Opcionales: el null que manda el apiClient se guarda como ''.
    def validate_proveedor(self, value):
        return (value or '').strip()

    def validate_no_factura(self, value):
        return (value or '').strip()

    def validate_descripcion(self, value):
        return (value or '').strip()

    def validate(self, attrs):
        # Stock (usuario, 2026-12-18): sin vehiculo ni remolque y con piezas;
        # la reparacion sigue como estaba y no guarda piezas.
        tipo = attrs.get('tipo', getattr(self.instance, 'tipo', 'reparacion'))
        if tipo != 'stock':
            attrs = super().validate(attrs)
            if not attrs.get('descripcion', getattr(self.instance, 'descripcion', '')):
                raise serializers.ValidationError({'descripcion': 'Describe el gasto.'})
            attrs['piezas'] = []
            return attrs
        if attrs.get('unidad', getattr(self.instance, 'unidad', '')) or \
                attrs.get('remolque', getattr(self.instance, 'remolque', '')):
            raise serializers.ValidationError('Un gasto de stock no lleva vehículo ni remolque.')
        piezas = attrs.get('piezas', getattr(self.instance, 'piezas', None))
        if isinstance(piezas, list) and len(piezas) > 200:
            raise serializers.ValidationError({'piezas': 'Máximo 200 piezas por gasto.'})
        limpias = []
        for p in piezas if isinstance(piezas, list) else [None]:
            nombre = p.get('pieza') if isinstance(p, dict) else None
            cantidad = p.get('cantidad') if isinstance(p, dict) else None
            # bool es int en Python: True no es una cantidad.
            if not (isinstance(nombre, str) and nombre.strip() and len(nombre) <= 255
                    and isinstance(cantidad, int) and not isinstance(cantidad, bool)
                    and 1 <= cantidad <= 1_000_000):
                raise serializers.ValidationError(
                    {'piezas': 'Cada pieza lleva nombre y una cantidad entera mayor que 0.'})
            limpias.append({'pieza': nombre.strip(), 'cantidad': cantidad})
        if not limpias:
            raise serializers.ValidationError({'piezas': 'Añade al menos una pieza.'})
        return {**attrs, 'unidad': '', 'remolque': '', 'descripcion': '', 'piezas': limpias}

class ChoferSerializer(serializers.ModelSerializer):
    class Meta:
        model = Chofer
        fields = '__all__'

    def validate_rfc(self, value):
        if not value:   # opcional: '' o None pasan sin validar formato
            return value
        MinLengthValidator(13)(value)
        MaxLengthValidator(13)(value)
        RegexValidator(
            regex=r'^[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}$',
            message='El RFC no tiene un formato válido.'
        )(value)
        return value

    def validate_licencia(self, value):
        if not value:   # opcional: '' o None pasan sin validar longitud
            return value
        MinLengthValidator(6)(value)
        MaxLengthValidator(20)(value)
        return value

class EmpleadoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Empleado
        fields = '__all__'

    def validate(self, attrs):
        """Una salida nueva no puede ser anterior al ingreso. Solo si CAMBIA: en un
        reingreso el formulario reenvia la salida vieja junto al ingreso nuevo, y
        de quitarla se encarga el trigger (historial_empleados.py)."""
        salida = attrs.get('fecha_salida')
        ingreso = fecha_de_ingreso(Empleado(fecha_ingreso=attrs.get(
            'fecha_ingreso', getattr(self.instance, 'fecha_ingreso', None))))
        if (salida and ingreso and salida < ingreso
                and salida != getattr(self.instance, 'fecha_salida', None)):
            raise serializers.ValidationError(
                {'detail': 'La fecha de salida no puede ser anterior a la de ingreso.'})
        return attrs

class PendienteSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Pendiente
        fields = ('id', 'tablero', 'texto', 'hecho', 'creado_en')
        read_only_fields = ('creado_en',)


class CostoExtraSerializer(serializers.ModelSerializer):
    class Meta:
        model  = CostoExtra
        fields = '__all__'


class ManiobraCostoExtraSerializer(serializers.ModelSerializer):
    """Lo que ve el frontend de un costo extra ya asignado a una maniobra.

    `id` es el del CATÁLOGO, no el del enlace: es lo que el desplegable de
    Maniobras necesita para marcar las casillas. `movimiento` y `costo` salen
    del enlace (tarifa congelada), no del catálogo, que puede haber cambiado.
    """
    id = serializers.IntegerField(source='costo_extra_id', read_only=True)

    class Meta:
        model  = ManiobraCostoExtra
        fields = ('id', 'movimiento', 'costo')


def validar_color_de_fila(valor):
    """Color de relleno de una fila: solo "#rrggbb", o vacío para no pintar.

    Compartido por Maniobras y Vacíos: es una comprobación de seguridad y
    duplicarla es pedir que las dos copias se separen con el tiempo.

    Se valida en el servidor y no solo en la paleta del frontend porque este
    valor acaba dentro del CSS de la tabla: lo que llegue aquí es lo que se pinta
    para todos los usuarios, y la interfaz no es una defensa.
    """
    if not valor:
        return None
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', valor):
        raise serializers.ValidationError('Color inválido: se espera "#rrggbb".')
    return valor.lower()


# Tope de celdas pintadas en una fila. No es una regla de negocio: es lo que
# impide que alguien con sesión engorde el jsonb sin freno. Maniobras tiene 30
# columnas, así que 60 deja sitio de sobra para cualquier tabla futura.
MAX_CELDAS_PINTADAS = 60

# Una clave es el `key` de una columna de la tabla: contenedor, fecha_pis, patio_v…
# Se valida la FORMA y no una lista de nombres A PROPÓSITO: esa lista viviría
# aquí y en COLUMNAS del frontend, y las dos copias se separarían a la primera
# columna nueva. Una clave que no case con ninguna columna no pinta nada — es
# inerte, no un error, y así añadir una columna no exige tocar el servidor.
CLAVE_DE_COLUMNA = re.compile(r'^[a-z][a-z0-9_]{0,39}$')


def validar_colores_de_celda(valor):
    """Relleno por CELDA: {columna: "#rrggbb"}. {} es "ninguna pintada".

    Compartido por Maniobras, Vacíos y Gastos por el mismo motivo que
    validar_color_de_fila: es una comprobación de seguridad y tres copias se
    separarían con el tiempo.

    Se valida entero —tipo, claves, valores y tamaño— porque es un jsonb abierto
    que llega del cliente y cada color acaba DENTRO del CSS de la tabla, que ven
    todos los usuarios. La interfaz no es una defensa.
    """
    if valor in (None, ''):
        return {}
    if not isinstance(valor, dict):
        raise serializers.ValidationError('Debe ser un objeto {columna: color}.')
    if len(valor) > MAX_CELDAS_PINTADAS:
        raise serializers.ValidationError(
            f'Demasiadas celdas pintadas (máximo {MAX_CELDAS_PINTADAS}).'
        )
    limpio = {}
    for columna, color in valor.items():
        if not isinstance(columna, str) or not CLAVE_DE_COLUMNA.match(columna):
            raise serializers.ValidationError(f'Columna inválida: {columna!r}.')
        if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            raise serializers.ValidationError(
                f'Color inválido en "{columna}": se espera "#rrggbb".'
            )
        limpio[columna] = color.lower()
    return limpio


# ── Espejo de Vacios ─────────────────────────────────────────────────────────
# La tabla de Maniobras enseña tres datos que se capturan en la pagina de
# Vacios: fecha de maniobra, fecha de entrega y patio. NO se guardan en
# `maniobras`: se leen de las filas de `vacios` enlazadas por maniobra_id
# (migracion 0061) cada vez que se sirve la maniobra. Al no haber copia, no hay
# nada que se pueda quedar desfasado de lo que se escribio en Vacios, que es
# justo lo que se pedia.
#
# Un Full repartido entre dos operadores tiene DOS vacios: se enseñan los dos
# unidos por " - ", el mismo formato que ya usan Contenedor y Peso en esa fila.
# Van ya formateadas a DD/MM/AAAA porque son celdas de solo lectura: la tabla
# imprime el texto tal cual, sin parsear fechas ni tener que saber que puede
# haber dos valores dentro.

def _texto_de_vacio(valor):
    """Un campo de un vacio, listo para pintar en la tabla de Maniobras."""
    if valor is None or valor == '':
        return ''
    if isinstance(valor, date):
        return valor.strftime('%d/%m/%Y')
    return str(valor).strip()


def _espejo_de_vacios(maniobra, campo):
    """`campo` de los vacios de esta maniobra, unidos por " - ".

    Ordenados por id, que es el orden en que se crearon y por tanto el del
    operador 1 primero. sorted() y no .order_by(): asi funciona sobre la lista
    que ya trae prefetch_related('vacios') sin disparar una consulta por fila.

    El hueco de un vacio sin ese dato se conserva —en un Full la posicion dice
    de quien es cada valor—, pero si NINGUNO lo tiene se devuelve "" para que la
    celda salga vacia en vez de con un guion suelto.
    """
    valores = [_texto_de_vacio(getattr(v, campo, None))
               for v in sorted(maniobra.vacios.all(), key=lambda v: v.id)]
    return " - ".join(valores) if any(valores) else ""


class ManiobraSerializer(serializers.ModelSerializer):
    # Único campo obligatorio para registrar una maniobra.
    solicita = serializers.CharField(required=True, allow_blank=False, allow_null=False, max_length=30)
    # El modelo llama al FK `cliente_fk` (el nombre `cliente` ya lo ocupa el texto
    # libre histórico), pero hacia el front el contrato es `cliente_id`: es la
    # columna real y lo que manda el ClienteSelector. El `exclude` evita exponer
    # el mismo dato dos veces con dos nombres.
    cliente_id = serializers.PrimaryKeyRelatedField(
        source='cliente_fk', queryset=Cliente.objects.all(),
        required=False, allow_null=True,
    )

    # Costos extra de la maniobra. Contrato asimétrico a propósito: se LEE la
    # lista con importe congelado (`costos_extra`) y se ESCRIBE solo la lista de
    # ids elegidos (`costos_extra_ids`). Mandar importes desde el cliente
    # significaría dejar que el navegador fije el precio; aquí lo pone siempre
    # el catálogo del servidor.
    costos_extra = ManiobraCostoExtraSerializer(
        source='costos_extra_links', many=True, read_only=True,
    )
    costos_extra_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        write_only=True, required=False, allow_empty=True,
    )

    # Las tres celdas que la tabla lee de Vacios (ver "Espejo de Vacios" arriba).
    # SerializerMethodField => solo lectura, que es su razon de ser: escribirlas
    # desde Maniobras es exactamente el desfase que vienen a quitar.
    fecha_maniobra_v = serializers.SerializerMethodField()
    fecha_entrega_v = serializers.SerializerMethodField()
    patio_v = serializers.SerializerMethodField()

    def get_fecha_maniobra_v(self, obj):
        return _espejo_de_vacios(obj, 'fecha_maniobra')

    def get_fecha_entrega_v(self, obj):
        return _espejo_de_vacios(obj, 'fecha_entrega')

    def get_patio_v(self, obj):
        """El patio del vacio y, si aun no hay vacio enlazado, el que se tecleo
        en su dia en `maniobras.vacio_patio`.

        Sin ese respaldo, cientos de maniobras viejas —las de antes de la 0061,
        que no tienen vacio al que mirar— perderian en pantalla un dato que hoy
        se ve. En cuanto hay vacio enlazado, manda el vacio.
        """
        return _espejo_de_vacios(obj, 'patio') or (obj.vacio_patio or '')

    class Meta:
        model = Maniobra
        exclude = ('cliente_fk',)

    # ponytail: codigo_pis acepta cualquier texto; el max_length=100 del modelo evita error de columna.

    def validate_color(self, valor):
        return validar_color_de_fila(valor)

    def validate_colores(self, valor):
        return validar_colores_de_celda(valor)

    def validate(self, data):
        # Longitud máxima por campo para evitar payloads enormes
        limites = {
            "solicita": 30, "agencia": 30,
            "terminal": 30, "placas_pis": 20,
            "horario": 50, "cliente": 40,
            "origen": 30, "destino": 30,
            "asignacion_operador": 20,
        }
        for campo, limite in limites.items():
            if campo in data and len(str(data[campo])) > limite:
                raise serializers.ValidationError(
                    {campo: f"Máximo {limite} caracteres permitidos."}
                )

        # Un folio no puede quedar en dos maniobras. El desplegable ya solo ofrece
        # los libres; esto cierra la ventana de dos usuarios eligiendo el mismo a la
        # vez. Solo se comprueba cuando el folio CAMBIA: los registros viejos de la
        # época del campo de texto libre pueden venir duplicados y editarles otra
        # cosa no debe fallar por eso. El error va bajo 'detail' porque es la única
        # clave que lee el apiClient del frontend.
        #
        # Desde el segundo operador hay DOS columnas de folio y cada una se compara
        # contra las dos de las demás filas: sin esto un folio puesto como folio_2
        # se ofrecería otra vez como libre (ver FolioViewSet.disponibles).
        def _folio_efectivo(campo):
            # En un PATCH parcial el campo que no viene se toma de la fila, o el
            # folio_2 nuevo podría chocar con el folio que ya tiene guardado.
            if campo in data:
                return (data.get(campo) or '').strip()
            return (getattr(self.instance, campo, None) or '').strip() if self.instance else ''

        folio   = _folio_efectivo('folio')
        folio_2 = _folio_efectivo('folio_2')

        if folio and folio == folio_2:
            raise serializers.ValidationError(
                {'detail': f'El folio "{folio}" no puede estar en los dos operadores.'}
            )

        for campo, valor in (('folio', folio), ('folio_2', folio_2)):
            if not valor:
                continue
            anterior = (getattr(self.instance, campo, None) or '').strip() if self.instance else ''
            if valor == anterior:
                continue
            otras = Maniobra.objects.filter(Q(folio=valor) | Q(folio_2=valor))
            if self.instance is not None:
                otras = otras.exclude(pk=self.instance.pk)
            if otras.exists():
                raise serializers.ValidationError(
                    {'detail': f'El folio "{valor}" ya está usado en otra maniobra.'}
                )
        return data

    # ── Costos extra ──────────────────────────────────────────────────

    @staticmethod
    def _sincronizar_costos_extra(maniobra, ids):
        """Deja los enlaces de la maniobra exactamente en `ids`.

        Los que YA estaban no se tocan: ahí está la tarifa congelada, y
        reescribirla al reguardar la maniobra sería justo lo que se quiere
        evitar. Solo se borran los que sobran y se crean los que faltan, estos
        con el importe VIGENTE del catálogo.
        """
        ids = list(dict.fromkeys(ids))  # sin duplicados, conservando el orden

        catalogo = {c.id: c for c in CostoExtra.objects.filter(id__in=ids)}
        faltan = [i for i in ids if i not in catalogo]
        if faltan:
            raise serializers.ValidationError(
                {'detail': f'Costo extra inexistente: {faltan}'}
            )

        # Todo dentro de una transacción: un fallo a mitad dejaría la maniobra
        # con los enlaces viejos borrados y los nuevos sin crear.
        with transaction.atomic(using=get_db_alias()):
            enlaces = ManiobraCostoExtra.objects.filter(maniobra=maniobra)
            enlaces.exclude(costo_extra_id__in=ids).delete()
            ya = set(enlaces.values_list('costo_extra_id', flat=True))
            ManiobraCostoExtra.objects.bulk_create([
                ManiobraCostoExtra(
                    maniobra=maniobra,
                    costo_extra=catalogo[i],
                    movimiento=catalogo[i].movimiento,
                    costo=catalogo[i].costo,
                )
                for i in ids if i not in ya
            ])

    def create(self, validated_data):
        ids = validated_data.pop('costos_extra_ids', None)
        maniobra = super().create(validated_data)
        if ids:
            self._sincronizar_costos_extra(maniobra, ids)
        return maniobra

    def update(self, instance, validated_data):
        # `is not None` y no truthy: una lista vacía significa "quita todos",
        # que es distinto de "no vino el campo" (PATCH parcial, no tocar nada).
        ids = validated_data.pop('costos_extra_ids', None)
        maniobra = super().update(instance, validated_data)
        if ids is not None:
            self._sincronizar_costos_extra(maniobra, ids)
        return maniobra


class MFARequerida(AuthenticationFailed):
    """Credenciales correctas, falta el código. El front lo distingue por `codigo`
    para pasar al segundo paso en vez de decir 'usuario o contraseña incorrectos'."""
    def __init__(self):
        super().__init__({
            'detail': 'Introduce el código de verificación.',
            'codigo': 'mfa_requerida',
        })


class MFAInvalida(AuthenticationFailed):
    """Código incorrecto, caducado o ya usado."""
    def __init__(self):
        super().__init__({
            'detail': 'El código de verificación no es válido.',
            'codigo': 'mfa_invalida',
        })


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Inyecta el rol del usuario dentro del payload del JWT y exige el segundo
    factor a los usuarios que tengan un dispositivo TOTP confirmado.
    """
 
    @classmethod
    def get_token(cls, user) -> Token:
        token = super().get_token(user)
 
        # Solo claims no sensibles
        token["username"] = user.username
        # Nombre para mostrar (saludo del inicio, 2026-11-19): el First Name de
        # auth_user, no el usuario con el que se entra. Viaja también en los
        # access renovados, que copian los claims del refresh.
        token["first_name"] = user.first_name
        token["role"] = "admin" if user.is_staff else "standard"

        return token

    def validate(self, attrs):
        # El login por JWT no pasa por django.contrib.auth.login(), así que la
        # señal user_logged_in nunca se dispara: este es el único punto que se
        # ejecuta solo cuando las credenciales fueron correctas.
        data = super().validate(attrs)
        from .utils import client_ip, security_logger

        request = self.context.get('request')
        ip = client_ip(request)

        # Señal para la vista: el token en claro a emitir en la cookie, o None.
        # La vista es quien puede tocar la respuesta HTTP; el serializer decide.
        self.cookie_confianza_a_emitir = None

        # ── Segundo factor (9.1, fase 1) ────────────────────────────────────
        # Solo se exige a quien YA tiene un dispositivo confirmado. Quien no lo
        # tenga entra como hasta ahora: así esto se puede desplegar sin dejar a
        # nadie fuera y dar de alta al equipo poco a poco. El interruptor que
        # lo hace obligatorio para todos es la fase 5, y no está aquí.
        if list(devices_for_user(self.user, confirmed=True)):
            # ── Equipo de confianza (fase 3): salta el código, NUNCA la
            # contraseña (que ya validó super().validate() arriba). ───────────
            cookie = request.COOKIES.get(confianza.COOKIE_CONFIANZA) if request else None
            if cookie and DispositivoConfianza.buscar_vigente(
                self.user, confianza.hash_token(cookie)
            ):
                security_logger.info(
                    "login OK (equipo de confianza) user=%s ip=%s",
                    self.user.username, ip,
                )
                return data
            # Una cookie caducada/revocada se ignora sin más: buscar_vigente ya la
            # rechazó y es inerte. No se borra —exigiría atrapar el 401 en la
            # vista— porque su Max-Age caduca sola a la par que el dispositivo.

            codigo = str(self.initial_data.get('otp_token') or '').strip()

            if not codigo:
                raise MFARequerida()

            # match_token bloquea las filas del dispositivo con select_for_update
            # para que dos peticiones simultáneas no puedan gastar el mismo código.
            # Ese bloqueo exige una transacción abierta y Django corre en
            # autocommit: sin este `atomic` el login devuelve 500 (pasó en
            # producción el 2026-07-23). El alias sale del router, no es 'default':
            # una petición a /api/login/ va contra django_standard_role.
            with transaction.atomic(using=get_db_alias()):
                dispositivo = match_token(self.user, codigo)

            if dispositivo is None:
                # Contraseña correcta + código incorrecto es la señal MÁS valiosa
                # de todo el log: dice exactamente qué cuenta tiene la contraseña
                # comprometida, mientras el atacante sigue fuera.
                security_logger.warning(
                    "login MFA FALLIDO (contrasena correcta) user=%s ip=%s",
                    self.user.username, ip,
                )
                raise MFAInvalida()

            # Código correcto. Si pidió recordar el equipo, se crea la confianza
            # y la vista emitirá la cookie. Solo aquí, tras verificar el segundo
            # factor: un atacante que solo tenga la contraseña nunca llega.
            if confianza.quiere_recordar(self.initial_data.get('recordar_equipo')):
                token = confianza.generar_token()
                ua = (request.META.get('HTTP_USER_AGENT', '') if request else '')[:400]
                DispositivoConfianza.objects.create(
                    usuario=self.user,
                    token_hash=confianza.hash_token(token),
                    ip_alta=confianza.ip_valida(ip),
                    user_agent_alta=ua,
                    etiqueta=confianza.etiqueta_desde_ua(ua),
                )
                self.cookie_confianza_a_emitir = token

        security_logger.info(
            "login OK user=%s rol=%s ip=%s",
            self.user.username,
            "admin" if self.user.is_staff else "standard",
            ip,
        )
        return data


class DispositivoConfianzaSerializer(serializers.ModelSerializer):
    """Solo lectura para la lista del perfil. NUNCA expone token_hash ni ip."""
    class Meta:
        model = DispositivoConfianza
        fields = ('id', 'etiqueta', 'creado_en', 'expira_en')
        read_only_fields = fields


# Campos de la fila de gastos donde tiene sentido escribir una suma desglosada
# ("=150+230+430", cinco casetas pagadas por separado). Son los de dinero: en un
# campo de texto como `descripcion_gastos` una fórmula convertiría la nota de la
# persona en un número. `gastos_totales` no está porque es read_only: lo calcula
# Gasto.save() sumando el resto.
CAMPOS_CON_FORMULA = frozenset({
    'casetas_ida', 'casetas_regreso', 'gastos_adicionales', 'entregado',
    'gasto_tag', 'gasto_diesel', 'comision_operador', 'reparaciones', 'facturado',
})

# La misma gramática que aplica el front (utils/formulaSuma.mjs): '=' y a partir
# de ahí solo cifras separadas por + o -. Aquí se revalida porque `formulas` es
# un jsonb que llega del cliente y el front no es una frontera de confianza.
FORMULA_VALIDA = re.compile(r'^=\s*[-+]?\s*\d+(?:\.\d+)?(?:\s*[-+]\s*\d+(?:\.\d+)?)*$')

# Tope de longitud: 200 caracteres dan para ~25 sumandos y evitan que la fila se
# use como almacén de texto arbitrario.
FORMULA_MAX = 200


def validar_formulas(valor, campos):
    """El desglose de las celdas que se capturan sumando: {campo: "=150+230"}.

    Se guarda solo para volver a enseñarlo al editar, nunca se recalcula a partir
    de él: el número que manda es el de la columna. Aun así se valida entero
    —claves, tipo, gramática y longitud— porque es un jsonb abierto y cualquiera
    con sesión podría escribir en él.

    Compartido por Gastos y Nómina, igual que validar_color_de_fila: es una
    comprobación de SEGURIDAD y duplicarla es pedir que las dos copias se
    separen con el tiempo. `campos` es lo único que cambia entre las dos.
    """
    if not isinstance(valor, dict):
        raise serializers.ValidationError('Debe ser un objeto {campo: fórmula}.')
    for campo, formula in valor.items():
        if campo not in campos:
            raise serializers.ValidationError(f'"{campo}" no admite fórmula.')
        if not isinstance(formula, str) or len(formula) > FORMULA_MAX:
            raise serializers.ValidationError(f'Fórmula demasiado larga en "{campo}".')
        if not FORMULA_VALIDA.match(formula):
            raise serializers.ValidationError(f'Fórmula inválida en "{campo}": {formula!r}')
    return valor


# El margen del viaje: solo staff y CARGOS_FINANZAS (GastoSerializer.get_fields).
CAMPOS_MARGEN = ('facturado', 'comision_operador')


class GastoSerializer(serializers.ModelSerializer):
    folio = serializers.CharField(source='maniobra.folio', read_only=True)
    # Operador y destino del folio elegido. Se leen de la maniobra enlazada en vez
    # de copiarse a `gastos`: así no se desincronizan si la maniobra cambia y no
    # hacen falta columnas nuevas. read_only → un PUT que los traiga los ignora.
    # El N+1 ya lo cubre el select_related('maniobra') del GastoViewSet.
    operador = serializers.CharField(source='maniobra.asignacion_operador_status', read_only=True)
    destino = serializers.CharField(source='maniobra.destino', read_only=True)
    # Las placas de la maniobra, igual que operador y destino: solo se cambian en
    # Maniobras (usuario, 2026-10-14). Tapa a la columna `gastos.unidad`, que era
    # texto libre y se queda en la base sin leerse. Un Full lleva las dos.
    unidad = serializers.SerializerMethodField()

    def get_unidad(self, obj):
        m = obj.maniobra
        return ' / '.join(u for u in (m.unidad, m.unidad_2) if u) if m else ''

    class Meta:
        model = Gasto
        fields = '__all__'
        # gastos_totales es calculado en Gasto.save() (suma de los campos). Se marca
        # read_only para que el valor del cliente nunca lo sobrescriba: el servidor es
        # la única fuente de verdad. Se sigue devolviendo en la respuesta (solo lectura).
        # gasto_diesel lo escribe SOLO el reporte de viaje (volcar_diesel_al_gasto,
        # usuario 2026-09-29): un PUT/PATCH que lo traiga lo ignora.
        # gasto_tag, igual: lo escribe SOLO Gastos TAG con las casetas ligadas al
        # viaje (casetas_tag.volcar_al_gasto, usuario 2026-11-26).
        read_only_fields = ('gastos_totales', 'gasto_diesel', 'gasto_tag')
        extra_kwargs = {
            'maniobra': {'required': False}  # para que PUT no lo exija
        }

    @cached_property
    def _oculta_margen(self):
        """¿Hay que esconderle CAMPOS_MARGEN a quien pide? Una consulta (perfil
        → empleado) por serializer, no por fila: el hijo de un ListSerializer es
        una sola instancia. Sin `request` (usos internos, pruebas del serializer
        suelto) no hay usuario al que ocultar nada."""
        peticion = self.context.get('request')
        return peticion is not None and not puede_finanzas(peticion.user)

    def get_fields(self):
        """INGRESOS (`facturado`) y COMISIÓN OP. solo para staff y los cargos
        de Finanzas (comercial y dirección: CARGOS_FINANZAS, la misma regla que
        Facturación).

        La utilidad del viaje es el margen del negocio y no la ve cualquiera. Se
        quita AQUI y no solo en la tabla porque la interfaz no es una defensa:
        cualquiera con la consola abierta lee la respuesta del endpoint. La
        columna Utilidad Bruta no existe en la base —la calcula el front
        restando `gastos_totales` a `facturado`—, asi que desaparece con ella.

        Quitarlo del serializer lo quita tambien de la ESCRITURA: un PUT de un
        usuario estandar manda la fila entera, y DRF ignora el campo que no
        conoce, asi que el importe guardado se queda como estaba en vez de
        borrarse. `gastos_totales` no se toca: ese lo ve todo el mundo.
        """
        campos = super().get_fields()
        if self._oculta_margen:
            for campo in CAMPOS_MARGEN:
                campos.pop(campo, None)
        return campos

    def to_representation(self, instance):
        # El desglose ("=1500+300") enseña el importe igual que la columna.
        datos = super().to_representation(instance)
        if self._oculta_margen and datos.get('formulas'):
            datos['formulas'] = {k: v for k, v in datos['formulas'].items()
                                 if k not in CAMPOS_MARGEN}
        return datos

    def validate_color(self, valor):
        return validar_color_de_fila(valor)

    def validate_colores(self, valor):
        return validar_colores_de_celda(valor)

    def validate_formulas(self, valor):
        valor = validar_formulas(valor, CAMPOS_CON_FORMULA)
        if self._oculta_margen:
            # Quien no ve esas columnas no les escribe fórmula, y su PUT (que
            # manda `formulas` entero, sin ellas) no borra las que ya había.
            valor = {k: v for k, v in valor.items() if k not in CAMPOS_MARGEN}
            if self.instance is not None:
                valor.update({k: v for k, v in (self.instance.formulas or {}).items()
                              if k in CAMPOS_MARGEN})
        return valor

    def get_maniobra_info(self, obj):
        return {
            "id": obj.maniobra.id if obj.maniobra else None,
            "cliente": obj.maniobra.cliente if obj.maniobra else None,
            "origen": obj.maniobra.origen if obj.maniobra else None,
            "destino": obj.maniobra.destino if obj.maniobra else None,
        }

class VacioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vacio
        fields = '__all__'
        # El enlace con la maniobra lo pone el servidor al crear el vacio
        # (_crear_vacios_del_folio) y no hay pantalla que lo cambie: de lectura,
        # para no abrir un PATCH que reasigne un vacio a otro viaje.
        read_only_fields = ('maniobra',)

    def validate_color(self, valor):
        return validar_color_de_fila(valor)

    def validate_colores(self, valor):
        return validar_colores_de_celda(valor)

class PatioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Patio
        fields = '__all__'


class ClienteSerializer(serializers.ModelSerializer):
    # Para pintar el principal en la tabla de Direcciones sin otra consulta. Se
    # escribe por `cliente_principal` (el id); este es solo de lectura.
    cliente_principal_nombre = serializers.CharField(
        source='cliente_principal.nombre', default=None, read_only=True)

    class Meta:
        model = Cliente
        fields = '__all__'


class ClientePrincipalSerializer(serializers.ModelSerializer):
    # Opcional: no a todos los clientes se les da crédito. Vacío = 0 días, o sea
    # la factura vence el día de su emisión. Se guarda 0 y no NULL para que el
    # vencimiento de Cuentas por cobrar no tenga que tratar un caso aparte.
    dias_credito = serializers.IntegerField(min_value=0, required=False, allow_null=True)

    def validate_dias_credito(self, valor):
        return valor or 0

    class Meta:
        model = ClientePrincipal
        fields = ['id', 'nombre', 'dias_credito']


class OrigenSerializer(serializers.ModelSerializer):
    class Meta:
        model = Origen
        fields = '__all__'


class DestinoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Destino
        fields = '__all__'


class MovimientoLocalSerializer(serializers.ModelSerializer):
    class Meta:
        model  = MovimientoLocal
        fields = '__all__'


class TransportistaSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Transportista
        fields = '__all__'


class CargoSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Cargo
        fields = '__all__'


class UnidadTerceroSerializer(serializers.ModelSerializer):
    class Meta:
        model  = UnidadTercero
        fields = '__all__'


class OperadorTerceroSerializer(serializers.ModelSerializer):
    class Meta:
        model  = OperadorTercero
        fields = '__all__'


class FolioSerializer(serializers.ModelSerializer):
    # allow_null porque sanitizarPayload() del apiClient manda null (no "") al
    # vaciar una celda; validate_asignacion lo normaliza de vuelta a "" para no
    # tener dos estados de "vacío" en la columna (NULL y '').
    asignacion = serializers.CharField(
        max_length=40, required=False, allow_blank=True, allow_null=True
    )

    # `codigo` lo siembra el generador, pero es editable a mano: a veces hay que
    # añadirle algo que no sale automático. Se declara explícito con
    # validators=[] para quitar el UniqueValidator que DRF añade solo — así el
    # choque de duplicados se responde en validate(), bajo la clave 'detail',
    # que es la ÚNICA que lee el apiClient del frontend (un error de campo le
    # llegaría como un inútil "HTTP 400").
    codigo = serializers.CharField(
        max_length=30, required=False, allow_blank=True, allow_null=True, validators=[]
    )

    class Meta:
        model  = Folio
        fields = '__all__'
        # `numero` sigue siendo de solo lectura aunque `codigo` ya no lo sea: es
        # el contador real del que sale el siguiente lote. Renombrar un folio no
        # debe poder mover la secuencia.
        read_only_fields = ['tabla', 'numero', 'letra']

    def validate_asignacion(self, value):
        return value or ''

    def validate(self, attrs):
        if 'codigo' not in attrs:
            return attrs

        codigo = (attrs['codigo'] or '').strip()
        if not codigo:
            raise serializers.ValidationError({'detail': 'El folio no puede quedar vacío.'})

        duplicados = Folio.objects.filter(codigo=codigo)
        if self.instance is not None:
            duplicados = duplicados.exclude(pk=self.instance.pk)
        if duplicados.exists():
            raise serializers.ValidationError({'detail': f'El folio "{codigo}" ya existe.'})

        attrs['codigo'] = codigo
        return attrs


class TorreFolioSerializer(serializers.ModelSerializer):
    """La unidad, su folio y lo que dice la maniobra de ese folio."""
    no_eco   = serializers.CharField(source='tracto.no_eco', read_only=True)
    servicio = serializers.SerializerMethodField()

    class Meta:
        model  = TorreFolio
        fields = ('id', 'tracto', 'folio', 'no_eco', 'servicio')

    def get_servicio(self, asignacion):
        """Lo que dice la maniobra de ese folio. Se LEE cada vez, nunca se copia.

        Por eso editar el destino o el operador en Maniobras se refleja aquí sin
        que nadie sincronice nada: no hay una segunda copia que pueda quedarse
        vieja.

        Un Full repartido gasta un folio por operador, así que el folio puede
        estar en `folio` o en `folio_2` — y de eso depende cuál de los dos
        operadores lo lleva.

        ponytail: una consulta por unidad asignada, acotado al número de tractos
        (11 hoy). Si algún día pesa, resolverlas todas de golpe en el list().
        """
        folio = asignacion.folio
        maniobra = (
            Maniobra.objects
            .filter(Q(folio=folio) | Q(folio_2=folio))
            .order_by('-id')
            .first()
        )
        if maniobra is None:
            return None

        es_segundo = maniobra.folio_2 == folio
        return {
            'id':          maniobra.id,
            'origen':      maniobra.origen or '',
            'destino':     maniobra.destino or '',
            'cliente':     maniobra.cliente or '',
            'operador':    (maniobra.operador_2 if es_segundo
                            else maniobra.asignacion_operador_status) or '',
            # Se mandan tal cual: el frontend decide si las pinta y si acomoda
            # las bolitas con ellas. Vacías, no muestra nada.
            'ruta_inicio': maniobra.ruta_inicio,
            'ruta_fin':    maniobra.ruta_fin,
        }


class TorreControlSerializer(serializers.ModelSerializer):
    # La bolita se pinta con su No. Eco. Va aquí para que el frontend no tenga
    # que cruzar esta lista con la de tractos en cada render.
    no_eco = serializers.CharField(source='tracto.no_eco', read_only=True)

    class Meta:
        model  = TorreControl
        fields = ('id', 'tracto', 'indice', 'fecha', 'no_eco')

    def validate_indice(self, valor):
        """El CHECK de la base admite 1 y 2; cuántas se ofrecen HOY lo dice la
        constante. Sin esto, un cliente podría crear la segunda bolita antes de
        que exista en la interfaz — la interfaz no es una defensa."""
        if not 1 <= valor <= BOLITAS_POR_UNIDAD:
            raise serializers.ValidationError(
                f"Solo hay {BOLITAS_POR_UNIDAD} bolita(s) por unidad."
            )
        return valor

class CargaCombustibleSerializer(serializers.ModelSerializer):
    """Un renglón del bloque EN TRAYECTO.

    `total` es el del diésel y sale calculado (litros × precio). El de la urea NO:
    el papel no trae precio por litro para ella, así que `total_urea` se captura.
    """
    total = serializers.SerializerMethodField()

    class Meta:
        model  = CargaCombustible
        fields = ('orden', 'litros_diesel', 'precio_litro',
                  'litros_urea', 'total_urea', 'total')
        # `reporte` no viaja: las cargas siempre entran anidadas dentro de su
        # reporte, que es quien las asigna. Sin esto DRF montaría el validador de
        # UNIQUE(reporte, orden) sobre un campo que el cliente no manda.
        validators = []

    def to_representation(self, carga):
        """Las columnas guardan 10 decimales: sin esto un "300" capturado volvería
        a la pantalla como "300.0000000000". Sale con centavos y, si hay más, solo
        los que significan algo. format 'f' y no str: str(1E-7) es notación
        científica."""
        datos = super().to_representation(carga)
        for campo in ('litros_diesel', 'precio_litro', 'litros_urea', 'total_urea'):
            valor = getattr(carga, campo)
            if valor is not None:
                centavos = valor.quantize(Decimal('0.01'))
                datos[campo] = format(centavos if centavos == valor else valor.normalize(), 'f')
        return datos

    def get_total(self, carga):
        if carga.litros_diesel is None or carga.precio_litro is None:
            return None
        # str y no Decimal: los demás decimales del payload viajan como cadena
        # (COERCE_DECIMAL_TO_STRING, el valor por defecto de DRF, que settings no
        # toca). Devolver un número aquí mezclaría los dos tipos en el mismo JSON,
        # que es justo lo que se descubre tarde y en el navegador.
        return str((carga.litros_diesel * carga.precio_litro)
                   .quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

    def validate_orden(self, value):
        """Sin tope superior: los renglones se añaden desde la pantalla. El CHECK
        de la base rechaza el 0 igual, pero con un IntegrityError que el usuario
        ve como un 500; aquí sale un 400 que dice qué pasó."""
        if value < 1:
            raise serializers.ValidationError('El renglón empieza en 1.')
        return value


class ReporteViajeSerializer(serializers.ModelSerializer):
    """El reporte de viaje del coordinador, con sus cargas de combustible.

    Las cargas viajan anidadas: el frontend manda el reporte entero (o un PATCH
    parcial con `cargas`) en UNA escritura, y aquí se hace upsert por `orden`.
    Sin esto haría falta una petición por renglón y una pantalla a medio guardar
    dejaría el reporte descuadrado.
    """
    cargas      = CargaCombustibleSerializer(many=True, required=False)
    km_totales  = serializers.SerializerMethodField()
    # El descuadre del diesel, para el aviso de la tabla de reportes. Los tres
    # van juntos a proposito: el aviso hay que poder LEERLO ("reporte 9,890 /
    # gastos 10,000"), no solo verlo encendido. `diesel_coincide` lo decide el
    # servidor y no el front para que la pantalla no pueda decir que cuadra
    # mientras el volcado se niega a escribir por lo contrario.
    diesel_reporte  = serializers.SerializerMethodField()
    diesel_gasto    = serializers.SerializerMethodField()
    diesel_coincide = serializers.SerializerMethodField()
    # Lo mismo para reparaciones (Fase 5, P60): el reporte no pisa lo capturado
    # a mano en Gastos, así que aquí el descuadre sí puede aparecer.
    reparacion_reporte  = serializers.SerializerMethodField()
    reparacion_gasto    = serializers.SerializerMethodField()
    reparacion_coincide = serializers.SerializerMethodField()
    # rendimiento NO es un SerializerMethodField: es una columna de verdad, que
    # el modelo recalcula en cada escritura. read_only para que nadie la mande
    # desde fuera — el frontend manda el reporte entero y ahí viaja su copia
    # calculada en vivo, que aquí se ignora.
    # validators=[] desactiva el UniqueValidator automático de `folio`: su mensaje
    # viaja bajo la clave del campo y el apiClient del frontend solo lee 'detail'.
    # La comprobación se hace en validate(), con un mensaje legible. Mismo motivo
    # que en FolioSerializer.codigo.
    # allow_blank: sin esto DRF rechaza la cadena vacia a nivel de campo y el
    # mensaje sale bajo la clave 'folio', que el frontend no lee. Se deja pasar
    # para que validate() la rechace con un 'detail' legible.
    folio = serializers.CharField(max_length=100, allow_blank=True, validators=[])
    # Lo lleno de cada bloque y el total (ReporteViaje.avance): la barra de la lista.
    avance     = serializers.SerializerMethodField()
    porcentaje = serializers.SerializerMethodField()

    class Meta:
        model  = ReporteViaje
        fields = '__all__'
        # diesel_volcado es memoria interna del volcado: si se pudiera mandar
        # desde fuera, cualquiera desactivaria la proteccion de lo capturado a
        # mano con solo declarar el importe que quisiera pisar.
        read_only_fields = ('creado_en', 'actualizado_en', 'rendimiento',
                            'diesel_volcado', 'reparacion_volcado')

    # Los CharField/TextField del modelo son blank=True, default='': NOT NULL en
    # la base. Se derivan del modelo y no se listan a mano para que añadir un
    # campo de texto mañana no obligue a acordarse de esta lista.
    _TEXTOS = tuple(
        f.name for f in ReporteViaje._meta.get_fields()
        if isinstance(f, (models.CharField, models.TextField))
    )

    def get_fields(self):
        """`rendimiento` (el del sistema) solo para staff y dirección: el
        coordinador captura el suyo en `rendimiento_diesel` sin verlo (usuario,
        2026-10-13). Se quita aquí y no solo en la pantalla, que no es defensa:
        la respuesta se lee en la consola. Sin `request` (usos internos) sale.
        Afecta también al Excel/PDF, que se llena con este serializer."""
        campos = super().get_fields()
        peticion = self.context.get('request')
        if peticion is not None and not ve_rendimiento(peticion.user):
            campos.pop('rendimiento', None)
        return campos

    def _tipos_tracto(self):
        # Una consulta por respuesta, no por reporte: con many=True el contexto
        # es el mismo dict para todas las filas.
        if 'tipos_tracto' not in self.context:
            self.context['tipos_tracto'] = Tracto.tipos()
        return self.context['tipos_tracto']

    def get_avance(self, obj):
        return obj.avance(self._tipos_tracto())

    def get_porcentaje(self, obj):
        return ReporteViaje.porcentaje(self.get_avance(obj))

    def to_internal_value(self, data):
        """Un null en un campo de texto es vacío, no un error.

        Ninguno de estos campos es obligatorio: hay viajes que no los usan y hay
        datos que no se saben hasta días después, así que el reporte se guarda a
        medias y se completa luego (usuario, 2026-08-24). Además el apiClient del
        frontend convierte "" en null al escribir, así que limpiar un campo llega
        aquí como null. Mismo criterio que Folio.asignacion.
        """
        if isinstance(data, dict):
            data = {clave: ('' if clave in self._TEXTOS and valor is None else valor)
                    for clave, valor in data.items()}
        return super().to_internal_value(data)

    # ── Diesel: reporte contra gastos ───────────────────────────────────────
    # ponytail: dos consultas por reporte (maniobra y gasto). Con la lista
    # paginada son pocas; si algun dia pesa, resolver los folios de la pagina de
    # una vez en el ViewSet y pasarlos por contexto.
    def _diesel(self, reporte):
        if not hasattr(reporte, '_cache_diesel'):
            reporte._cache_diesel = reporte.diesel_descuadrado()
        return reporte._cache_diesel

    def get_diesel_reporte(self, reporte):
        total = self._diesel(reporte)[0]
        return str(total) if total is not None else None

    def get_diesel_gasto(self, reporte):
        actual = self._diesel(reporte)[1]
        return str(actual) if actual is not None else None

    def get_diesel_coincide(self, reporte):
        return self._diesel(reporte)[2]

    def _reparacion(self, reporte):
        if not hasattr(reporte, '_cache_reparacion'):
            reporte._cache_reparacion = reporte.reparacion_descuadrada()
        return reporte._cache_reparacion

    def get_reparacion_reporte(self, reporte):
        costo = self._reparacion(reporte)[0]
        return str(costo) if costo is not None else None

    def get_reparacion_gasto(self, reporte):
        actual = self._reparacion(reporte)[1]
        return str(actual) if actual is not None else None

    def get_reparacion_coincide(self, reporte):
        return self._reparacion(reporte)[2]

    # ── Calculados. No se guardan: ver el docstring del modelo ──────────────
    def get_km_totales(self, reporte):
        # Este sí se calcula al vuelo: es una resta de dos columnas de la misma
        # fila, así que no puede quedarse desfasado de sus operandos.
        return reporte.km_totales()

    # ── Un reporte por folio ────────────────────────────────────────────────
    def validate(self, attrs):
        if 'folio' not in attrs:
            return attrs
        folio = (attrs['folio'] or '').strip()
        if not folio:
            raise serializers.ValidationError({'detail': 'El folio no puede quedar vacío.'})
        otros = ReporteViaje.objects.filter(folio=folio)
        if self.instance is not None:
            otros = otros.exclude(pk=self.instance.pk)
        if otros.exists():
            raise serializers.ValidationError(
                {'detail': f'El folio "{folio}" ya tiene un reporte de viaje.'}
            )
        attrs['folio'] = folio
        return attrs

    # ── Escritura anidada ───────────────────────────────────────────────────
    @staticmethod
    def _guardar_cargas(reporte, cargas):
        """Upsert por `orden`: mandar el renglón 2 lo crea o lo pisa, y no toca
        los otros cuatro. Es lo que necesita una pantalla que se llena por etapas
        —el coordinador captura una parada hoy y otra pasado mañana."""
        for carga in cargas:
            datos = dict(carga)
            CargaCombustible.objects.update_or_create(
                reporte=reporte, orden=datos.pop('orden'), defaults=datos,
            )

    def create(self, validated_data):
        cargas = validated_data.pop('cargas', [])
        # atomic con el alias del router: el reporte y sus cargas son una sola
        # escritura, como en FolioViewSet.perform_update.
        with transaction.atomic(using=get_db_alias()):
            reporte = ReporteViaje.objects.create(**validated_data)
            self._guardar_cargas(reporte, cargas)
            # Después de las cargas: las dos cosas las necesitan.
            reporte.refrescar_rendimiento()
            reporte.volcar_diesel_al_gasto(self._usuario())
            reporte.volcar_reparacion_al_gasto(self._usuario())
            reporte.volcar_ruta_a_la_maniobra(self._usuario())
        return reporte

    def update(self, instance, validated_data):
        # pop con None y no con []: "no mandó cargas" (PATCH de otro campo) no es
        # lo mismo que "mandó una lista vacía".
        cargas = validated_data.pop('cargas', None)
        # Lo que tenia el reporte antes: si borran la salida o la llegada, la
        # maniobra solo se borra si seguia con ese valor.
        previos = {c: getattr(instance, c) for c, _ in ReporteViaje.RUTA_DEL_REPORTE}
        with transaction.atomic(using=get_db_alias()):
            for campo, valor in validated_data.items():
                setattr(instance, campo, valor)
            instance.save()
            if cargas is not None:
                self._guardar_cargas(instance, cargas)
            # En CADA escritura, vengan cargas o no: el rendimiento también
            # cambia al tocar el kilometraje.
            instance.refrescar_rendimiento()
            instance.volcar_diesel_al_gasto(self._usuario())
            instance.volcar_reparacion_al_gasto(self._usuario())
            # Salida real y llegada a Manzanillo vuelven a la maniobra. En CADA
            # escritura, como el diesel: el reporte se llena por etapas y
            # cualquiera de las dos puede llegar en cualquiera de ellas.
            instance.volcar_ruta_a_la_maniobra(self._usuario(), previos)
        return instance

    def _usuario(self):
        peticion = self.context.get('request')
        return getattr(getattr(peticion, 'user', None), 'username', '') or ''


# ── Nómina ───────────────────────────────────────────────────────────────────
# Solo DÍAS TOMADOS admitía fórmula. Desde el 2026-10-14 se calcula del
# calendario y ya no se escribe, pero se sigue aceptando la clave: las filas
# viejas la guardan y la pantalla reenvía `formulas` entero en cada PATCH, así
# que quitarla tumbaría con un 400 hasta el guardado de un sueldo.
CAMPOS_CON_FORMULA_NOMINA = frozenset({'dias_tomados'})


class NominaEmpleadoSerializer(serializers.ModelSerializer):
    """Una fila de la tabla de Nómina.

    Serializa instancias que pueden NO estar guardadas: la nómina lista el
    CATÁLOGO de empleados, y a quien todavía no tiene nada capturado se le
    fabrica aquí un NominaEmpleado en blanco (ver NominaViewSet.list). Por eso
    `id` puede llegar en null, y la clave con la que trabaja el frontend es
    `empleado`, que siempre está.

    Nombre y puesto se leen del catálogo y son read_only: la nómina no renombra
    a nadie ni le cambia el puesto — eso se hace en Catálogos, que es donde vive
    el dato, y así no hay dos versiones del mismo nombre.
    """
    nombre        = serializers.CharField(source='empleado.nombre_trabajador', read_only=True)
    puesto        = serializers.CharField(source='empleado.cargo', read_only=True)
    fecha_ingreso = serializers.CharField(source='empleado.fecha_ingreso', read_only=True)
    fecha_salida  = serializers.DateField(source='empleado.fecha_salida', read_only=True)

    # Calculados en cada lectura, nunca guardados: ver el docstring del modelo.
    # La prima cambia sola el día que el empleado cumple otro año, y una columna
    # guardada al lado de sus operandos acabaría contradiciéndolos.
    antiguedad_anios = serializers.SerializerMethodField()
    dias_vacaciones  = serializers.SerializerMethodField()
    prima_vacacional = serializers.SerializerMethodField()
    sueldo_diario    = serializers.SerializerMethodField()
    # Los días del calendario de vacaciones en el año de aniversario, sin los
    # feriados de ley (usuario, 2026-10-14). Tapa a la columna `dias_tomados`,
    # que se capturaba a mano y se queda en la base sin leerse.
    dias_tomados     = serializers.SerializerMethodField()

    class Meta:
        model  = NominaEmpleado
        # En el ORDEN de la pantalla, que es el que pidió el usuario: NOMBRE,
        # PUESTO, SUELDO SEMANAL, SUELDO DIARIO, PRIMA, DÍAS DE VACACIONES,
        # DÍAS TOMADOS, FINIQUITO.
        fields = ('id', 'empleado', 'nombre', 'puesto',
                  'sueldo', 'sueldo_diario', 'prima_vacacional', 'dias_vacaciones', 'dias_tomados',
                  'finiquito',
                  'fecha_ingreso', 'fecha_salida', 'antiguedad_anios', 'formulas')
        # `empleado` no se manda: la fila se direcciona por él en la URL.
        read_only_fields = ('id', 'empleado')

    def get_antiguedad_anios(self, obj):
        return obj.anios()

    def get_dias_vacaciones(self, obj):
        return obj.dias_vacaciones()

    def get_dias_tomados(self, obj):
        # La lista pasa {empleado_id: [fechas]} en el contexto: una consulta para
        # toda la tabla en vez de una por empleado.
        por_empleado = self.context.get('vacaciones')
        fechas = None if por_empleado is None else por_empleado.get(obj.empleado_id, [])
        return obj.dias_tomados_calendario(fechas)

    def get_prima_vacacional(self, obj):
        # str() y no un número: DRF serializa los DecimalField como cadena
        # (COERCE_DECIMAL_TO_STRING, el valor por defecto que settings no toca).
        # Devolver un número aquí mezclaría los dos tipos en el mismo JSON.
        prima = obj.prima_vacacional()
        return str(prima) if prima is not None else None

    def get_sueldo_diario(self, obj):
        # str() por lo mismo que la prima.
        diario = obj.sueldo_diario()
        return str(diario) if diario is not None else None

    def validate_formulas(self, valor):
        return validar_formulas(valor, CAMPOS_CON_FORMULA_NOMINA)


class VacacionDiaSerializer(serializers.ModelSerializer):
    """Un día del calendario de vacaciones.

    `empleado_nombre` viaja resuelto para que el calendario pinte el nombre sin
    cruzar nada en el navegador: el mes entero son 31 filas y el catálogo de
    empleados es otra petición.
    """
    empleado_nombre = serializers.CharField(source='empleado.nombre_trabajador', read_only=True)
    # validators=[] desactiva el UniqueValidator automático de `fecha`: su mensaje
    # es genérico ("already exists") y no dice DE QUIÉN es el día, que es justo lo
    # que hay que saber para reprogramar. La comprobación se hace en validate(),
    # con un mensaje legible y bajo la clave 'detail', que es la única que lee el
    # apiClient del frontend. Mismo motivo que en ReporteViajeSerializer.folio.
    fecha = serializers.DateField(validators=[])
    # allow_null en los dos: el apiClient del frontend convierte "" en null al
    # escribir, así que dejar la nota vacía o quitar el color llega aquí como
    # null — y las dos columnas son NOT NULL con default ''. Sin esto, guardar un
    # evento sin nota daría un 400 que solo se descubre en el navegador. Mismo
    # caso que ReporteViajeSerializer, que lo resuelve en to_internal_value
    # porque allí son treinta campos; aquí son dos.
    nota  = serializers.CharField(max_length=255, required=False,
                                  allow_blank=True, allow_null=True, default='')
    color = serializers.CharField(max_length=7, required=False,
                                  allow_blank=True, allow_null=True, default='')

    class Meta:
        model  = VacacionDia
        fields = ('id', 'fecha', 'empleado', 'empleado_nombre', 'nota', 'color')
        # Sin el UniqueTogetherValidator automático del UniqueConstraint: su
        # mensaje no dice de quién es el día. Lo hace validate().
        validators = []

    def validate_nota(self, valor):
        return valor or ''

    def validate_color(self, valor):
        # La columna es NOT NULL con default '': el validador compartido
        # devuelve None para "sin color" y aquí eso es la cadena vacía.
        return validar_color_de_fila(valor) or ''

    def validate(self, attrs):
        """El mismo empleado no puede tener dos veces el mismo día.

        Que OTRO empleado ya lo tenga se permite desde la 0080: el calendario
        avisa antes de guardar, y aquí no se vuelve a preguntar. El UNIQUE
        (fecha, empleado) es lo que de verdad lo impide; esto convierte su
        IntegrityError (un 500) en un 400 que se puede leer.
        """
        fecha = attrs.get('fecha', getattr(self.instance, 'fecha', None))
        empleado = attrs.get('empleado', getattr(self.instance, 'empleado', None))
        if fecha is None or empleado is None:
            return attrs
        repetidos = VacacionDia.objects.filter(fecha=fecha, empleado=empleado)
        if self.instance is not None:
            repetidos = repetidos.exclude(pk=self.instance.pk)
        if repetidos.exists():
            raise serializers.ValidationError({
                'detail': '%s ya tiene vacaciones el %s.' % (
                    empleado.nombre_trabajador, fecha.strftime('%d/%m/%Y')),
            })
        return attrs
