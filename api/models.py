import calendar
import re
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.validators import MinLengthValidator, MinValueValidator
from django.db import models
from django.utils import timezone

class Tracto(models.Model):
    no_eco = models.CharField(max_length=255, unique=True)
    unidad = models.CharField(max_length=255)
    anio = models.IntegerField()
    placas = models.CharField(max_length=255, unique=True, validators=[MinLengthValidator(6)])
    tipo = models.CharField(max_length=255)
    # Coordinador que lleva esta unidad (usuario, 2026-12-03: antes iba en el
    # chofer; cada coordinador tiene sus unidades sea cual sea el operador). Por
    # NOMBRE, como Vacio.coordinador y ReporteViaje.coordinador. De aqui lo
    # toman el reporte de viaje y los vacios que nacen al asignar el folio
    # (_coordinador_de_la_unidad en views.py). Columna real en la 0094.
    coordinador = models.CharField(max_length=255, null=True, blank=True)
    tag = models.CharField(max_length=100, null=True, blank=True)  # en pantalla, "TAG PASE"
    # TAG ANAM: la fecha de EXPEDICION; vale un año y avisa 30 dias antes de
    # vencer (usuario, 2026-10-30). Justo detras de `tag`: es el orden de la tabla.
    fecha_tag_anam = models.DateField(null=True, blank=True)
    # Número de póliza, alfanumérico. Declarado JUSTO antes de su fecha a
    # propósito: el serializer usa fields='__all__' y CatalogosPage pinta las
    # columnas en el orden que llegan, así que este orden ES el de la tabla.
    poliza = models.CharField(max_length=100, null=True, blank=True)
    fecha_vencimiento_poliza = models.DateField(null=True, blank=True)
    # Vencimientos con documento adjunto. La fecha vive aqui y el archivo en
    # FotoRegistro ('tracto_full', 'tracto_fisico', 'tracto_humo'), que es donde
    # el proyecto ya guarda bytes: en la misma tabla obligaria a arrastrar los
    # archivos en CADA lectura del catalogo.
    #
    # Avisan a 60 dias, no a 30 como la poliza: renovar un permiso Full o una
    # verificacion lleva tramite, y con un mes encima ya no da tiempo. Las
    # anteriores se quedan con el suyo, que es el que le sirve al usuario.
    #
    # La Tarjeta de Circulacion NO esta aqui a proposito: es solo el documento
    # ('tracto_tarjeta'), sin fecha ni aviso.
    fecha_vencimiento_permisos_full = models.DateField(null=True, blank=True)
    fecha_vencimiento_fisico_mecanica = models.DateField(null=True, blank=True)
    fecha_vencimiento_humo = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"{self.no_eco} - {self.placas}"
    
    class Meta:
        managed = False  # Esto le dice a Django: "Yo cree la tabla, no la toques"
        db_table = 'tractos'

    @classmethod
    def tipos(cls):
        """{PLACAS: tipo en minúsculas}. La unidad de maniobras y reportes son las placas."""
        return {p.strip().upper(): (t or '').strip().lower()
                for p, t in cls.objects.values_list('placas', 'tipo')}

class Remolque(models.Model):
    # No. Eco del remolque (usuario, 2026-11-25): opcional y unico. Primero a
    # proposito: Catalogos pinta las columnas en el orden del modelo. Nullable para
    # que los remolques existentes sin numero no choquen con el UNIQUE (Postgres
    # admite varios NULL); el serializer convierte '' en None. Columna real en la 0090.
    no_eco = models.CharField(max_length=255, unique=True, null=True, blank=True)
    color = models.CharField(max_length=255)
    tipo = models.CharField(max_length=255)
    placas = models.CharField(max_length=255, unique=True)
    # Los mismos dos vencimientos del tracto, con la misma reparticion: la fecha
    # aqui, el archivo en FotoRegistro ('remolque_full', 'remolque_fisico').
    fecha_vencimiento_permisos_full = models.DateField(null=True, blank=True)
    fecha_vencimiento_fisico_mecanica = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.placas
    class Meta:
        managed = False  # Esto le dice a Django: "Yo cree la tabla, no la toques"
        db_table = 'remolques'

class Chofer(models.Model):
    nombre = models.CharField(max_length=255)
    rfc = models.CharField(max_length=13, unique=True, null=True, blank=True, validators=[MinLengthValidator(13)])
    licencia = models.CharField(max_length=255, unique=True, null=True, blank=True)
    fecha_vencimiento_licencia = models.DateField(null=True, blank=True)
    # El coordinador ya no va en el chofer sino en la unidad (Tracto.coordinador,
    # usuario 2026-12-03). La columna choferes.coordinador sigue en la base con
    # lo que tenia, pero el modelo ya no la lee (0094, solo estado).

    def __str__(self):
        return self.nombre
    class Meta:
        managed = False  # Esto le dice a Django: "Yo cree la tabla, no la toques"
        db_table = 'choferes'

# --- NUEVO MODELO ---
class Maniobra(models.Model):
    solicita = models.CharField(max_length=255, null=True, blank=True)
    agencia = models.CharField(max_length=255, null=True, blank=True)
    codigo_pis = models.CharField(max_length=100, null=True, blank=True)
    terminal = models.CharField(max_length=100, null=True, blank=True)
    placas_pis = models.CharField(max_length=100, null=True, blank=True)
    saca = models.CharField(max_length=100, null=True, blank=True)
    fecha_pis = models.DateField(max_length=50, null=True, blank=True, db_index=True)
    horario = models.CharField(max_length=50, null=True, blank=True)
    
    # Nuevos campos agregados
    tipo_y_peso = models.CharField(max_length=255, null=True, blank=True)
    # Tipo de servicio explícito (lo elige el usuario, ya no se infiere del texto).
    # null/blank: los registros anteriores a este campo no lo tienen — los documentos
    # caen a la heurística previa (ver _generar_pdf_cta_port en views.py).
    TIPO_SERVICIO_CHOICES = [
        ('sencillo', 'Sencillo'),
        ('full', 'Full'),
        ('carga_suelta', 'Carga suelta'),
    ]
    tipo_servicio = models.CharField(
        max_length=20, choices=TIPO_SERVICIO_CHOICES, null=True, blank=True
    )
    tipo = models.CharField(max_length=100, null=True, blank=True)
    # CharField (no DecimalField) para permitir dos pesos "23412 - 22000".
    # Los documentos los suman via _sumar_peso; no hay agregaciones numéricas en BD.
    peso = models.CharField(max_length=50, null=True, blank=True)
    contenedor = models.CharField(max_length=255, null=True, blank=True)
    referencia = models.CharField(max_length=255, null=True, blank=True)
    pedimento = models.CharField(max_length=255, null=True, blank=True)
    cliente = models.CharField(max_length=100, null=True, blank=True)
    # Cliente real del catálogo. `cliente` (arriba) solo guarda el nombre y no
    # distingue homónimos: dos "YAZAKI" con distinta dirección son dos filas de
    # api_cliente y el nombre resuelve siempre a la misma. Se llama cliente_fk
    # porque `cliente` ya ocupa ese nombre; la columna real es cliente_id, que la
    # añade la migración 0028 vía RunSQL (la tabla es managed=False).
    # ponytail: sin índice en cliente_id; solo se usa vía select_related (JOIN por
    # la PK de api_cliente). Añadirlo si algún día se listan maniobras por cliente.
    cliente_fk = models.ForeignKey(
        'api.Cliente', null=True, blank=True, on_delete=models.SET_NULL,
        db_column='cliente_id', related_name='maniobras',
    )
    origen = models.CharField(max_length=100, null=True, blank=True)
    destino = models.CharField(max_length=100, null=True, blank=True)
    # Texto libre: en que situacion esta la carga mientras sigue en piso.
    # Columna real anadida por la 0054 (maniobras es managed=False).
    status_piso = models.CharField(max_length=255, null=True, blank=True)
    # PENDIENTE DE PROGRAMAR: la casilla que se marca en el desglose de
    # PENDIENTES de la pantalla de inicio. Se guarda en la base y no en el
    # navegador porque el repaso es COMPARTIDO: lo que marca una persona lo
    # tienen que ver las demas (decision del usuario, 2026-08-26).
    #
    # Columna propia y no un valor mas de `status`: marcarla no saca el servicio
    # de pendiente, solo anota que ya se reviso. Meterlo en status obligaria a
    # inventar combinaciones y perderia el estado real al desmarcar — mismo
    # razonamiento que llevo a `vacios.reprogramado` a tener columna (ADR-0002).
    #
    # Columna real en la migracion 0057 (maniobras es managed=False).
    pendiente_programar = models.BooleanField(default=False)
    transportista = models.CharField(max_length=255, null=True, blank=True)
    asignacion_operador_status = models.CharField(max_length=100, null=True, blank=True)

    #ultimos 7 campos agregados
    unidad = models.CharField(max_length=100, null=True, blank=True)
    remolque = models.CharField(max_length=255, null=True, blank=True)  # guarda las placas del remolque
    remolque_2 = models.CharField(max_length=100, null=True, blank=True)
    folio = models.CharField(max_length=100, null=True, blank=True)
    vacio_patio = models.CharField(max_length=255, null=True, blank=True)
    status_vacio = models.CharField(max_length=100, null=True, blank=True)
    fecha_entrega_mercancia = models.DateField(max_length=50, null=True, blank=True, db_index=True)
    # Hora de la entrega, aparte de la fecha y como TEXTO 'HH:mm' — mismo par que
    # fecha_pis + horario. Separadas a proposito: la fecha viaja como 'YYYY-MM-DD'
    # al autollenado de la Carta Porte y al gasto automatico, y meterla en un
    # timestamp obligaria a decidir la zona horaria en el servidor (USE_TZ=True,
    # TIME_ZONE='UTC'), con lo que una entrega de la tarde se registraria como del
    # dia siguiente. Columna real anadida por la 0055 (maniobras es managed=False).
    hora_entrega = models.CharField(max_length=50, null=True, blank=True)
    no_factura = models.CharField(max_length=100, null=True, blank=True)
    # Texto libre. Va declarada junto a ccp por ser su vecina en la tabla; el
    # orden de las columnas de Maniobras lo fija COLUMNAS en el frontend, no el
    # serializer, así que aquí es solo cuestión de que se lea bien.
    dd = models.CharField(max_length=100, null=True, blank=True)
    ccp = models.CharField(max_length=100, null=True, blank=True)
    ruta_inicio = models.DateTimeField(null=True, blank=True)
    ruta_fin    = models.DateTimeField(null=True, blank=True)

    # ── Segundo operador (migración 0035) ────────────────────────────────────
    # Un Full puede repartirse entre dos operadores: cada uno se lleva UN
    # contenedor con su propio tracto y sus remolques. El reparto es posicional
    # y fijo: folio/contenedor/tipo/peso + unidad + remolque/remolque_2 son del
    # operador 1; los campos _2 y remolque_3/4 son del operador 2.
    #
    # La carga va en columnas propias (no partiendo la cadena "A / B" del
    # formato viejo) porque facturación y nóminas necesitan saber qué operador
    # se llevó qué contenedor sin partir texto en SQL. Los registros anteriores
    # a esta migración conservan los dos valores dentro de la columna 1: NO hay
    # backfill, el frontend lee los dos formatos y migra cada fila al editarla.
    operador_2 = models.CharField(max_length=100, null=True, blank=True)
    unidad_2 = models.CharField(max_length=100, null=True, blank=True)
    folio_2 = models.CharField(max_length=100, null=True, blank=True)
    remolque_3 = models.CharField(max_length=255, null=True, blank=True)
    remolque_4 = models.CharField(max_length=100, null=True, blank=True)
    tipo_2 = models.CharField(max_length=100, null=True, blank=True)
    peso_2 = models.CharField(max_length=50, null=True, blank=True)
    contenedor_2 = models.CharField(max_length=255, null=True, blank=True)
    # CCP del operador 2 (migración 0036). La remisión del documento es
    # "folio / ccp", así que cada operador necesita el suyo o la carta porte del
    # segundo saldría con el CCP del primero.
    ccp_2 = models.CharField(max_length=100, null=True, blank=True)
    # Cuándo se asignó cada folio (migración 0093). Ordena el selector de folios:
    # el último asignado, arriba. Los pone _marcar_asignacion_folios (views.py)
    # cuando el folio pasa a uno nuevo; editable=False → read_only en la API.
    folio_asignado_en = models.DateTimeField(null=True, blank=True, editable=False)
    folio_2_asignado_en = models.DateTimeField(null=True, blank=True, editable=False)

    # Una maniobra puede tener hasta 2 status a la vez. Se guardan en este mismo
    # campo separados por coma, SIEMPRE en orden de prioridad descendente:
    #     quemada > cancelado > pendiente > por_salir > activo
    # (mismo orden que PRIORITY_ORDER en el frontend, src/config/statusConfig.js).
    # Jerarquía cambiada el 2026-09-25 a pedido del usuario: antes por_salir (Lázaro)
    # ganaba a todo; ahora QUEMADA/EN FALSO es la que pinta sobre las demás.
    #
    # Ese orden canónico hace dos cosas gratis:
    #   1. El primer segmento antes de la coma es siempre el color que gana en la fila.
    #   2. Un combo mal ordenado ("pendiente,cancelado") no está en la lista → DRF lo
    #      rechaza con 400 automáticamente, sin escribir validación.
    #
    # Los combos más largos, "cancelado,por_salir" y "pendiente,por_salir", miden 19
    # caracteres: caben en el max_length=20 que ya tenía la columna, así que cambiar
    # la jerarquía tampoco necesita tocar el esquema.
    STATUS_CHOICES = [
        ("activo",    "Activo / En viaje"),
        ("pendiente", "Pendiente"),
        ("quemada",   "Quemada"),
        ("por_salir", "Por salir"),
        # CANCELADO va junto a QUEMADA en la prioridad y comparte su color: los dos
        # son finales de viaje que no salieron bien, y en la fila se leen igual.
        ("cancelado", "Cancelado"),
        # ENTREGADO no entra en NINGUNA combinacion a proposito: va solo. Al
        # marcarlo, el selector deja la maniobra solo con el (STATUS_EXCLUSIVO en
        # src/config/statusConfig.js del frontend) y, como "entregado,activo" no
        # es un choice valido, DRF rechaza con 400 cualquier combo que llegue
        # saltandose el front. En la tabla pinta la fila del color por defecto.
        ("entregado", "Entregado"),
        # Combinaciones de 2 (orden canónico: mayor prioridad primero)
        ("quemada,cancelado",   "Quemada + Cancelado"),
        ("quemada,pendiente",   "Quemada + Pendiente"),
        ("quemada,por_salir",   "Quemada + Por salir"),
        ("quemada,activo",      "Quemada + Activo"),
        ("cancelado,pendiente", "Cancelado + Pendiente"),
        ("cancelado,por_salir", "Cancelado + Por salir"),
        ("cancelado,activo",    "Cancelado + Activo"),
        ("pendiente,por_salir", "Pendiente + Por salir"),
        ("pendiente,activo",    "Pendiente + Activo"),
        ("por_salir,activo",    "Por salir + Activo"),
        # ponytail: los 6 de abajo son el orden canónico ANTERIOR al cambio de
        # jerarquía del 2026-09-25. Se quedan por dos razones, las dos temporales:
        #   1. El frontend en producción sigue mandando este orden hasta que se
        #      despliegue el suyo — sin estos, guardar un combo daría 400.
        #   2. Las filas ya guardadas en `maniobras` los tienen, y así siguen
        #      siendo choices válidos si algo revalida el objeto completo.
        # Se pueden borrar cuando el frontend nuevo esté publicado y las filas
        # viejas se hayan reguardado. Leerlas nunca dependió del orden:
        # getPredominantStatusId recalcula la prioridad venga como venga.
        ("por_salir,quemada",   "Por salir + Quemada (orden anterior)"),
        ("por_salir,cancelado", "Por salir + Cancelado (orden anterior)"),
        ("por_salir,pendiente", "Por salir + Pendiente (orden anterior)"),
        ("activo,quemada",      "Activo + Quemada (orden anterior)"),
        ("activo,cancelado",    "Activo + Cancelado (orden anterior)"),
        ("activo,pendiente",    "Activo + Pendiente (orden anterior)"),
    ]
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        null=True,
        blank=True,
        db_index=True,   # permite filtrar por status eficientemente en el futuro dashboard
    )

    # Marca "TERCERO": bandera independiente del `status` combinado de arriba, NO se
    # mezcla con él. Un botón aparte (columna Tercero, a un lado de Transportista) la
    # activa/desactiva; guarda "tercero" o NULL. La columna real la añade la migración
    # 0017 vía RunSQL porque la tabla es managed=False (vive en pgAdmin).
    tercero = models.CharField(max_length=20, null=True, blank=True)

    # Color de relleno de la fila, elegido a mano como en una hoja de cálculo.
    # Manda sobre el color que pinta `status`, y NULL significa "sin pintar": la
    # fila vuelve al color de su status sin que haya que recordar cuál era.
    # Formato "#rrggbb" — el serializer lo valida, porque este valor acaba en el
    # CSS de la tabla. Columna real en la migración 0047 (tabla managed=False).
    color = models.CharField(max_length=7, null=True, blank=True)

    # Relleno de CELDAS sueltas: {columna: "#rrggbb"}. Es el otro balde, aparte
    # del `color` de arriba que pinta la fila entera: para senalar UN dato,
    # pintar la fila tapa los otros treinta. El de la celda GANA al de la fila,
    # que a su vez gana al del status. Una clave que no sea una columna de la
    # tabla no pinta nada: es inerte, no un error.
    #
    # Un solo jsonb y no una columna por celda, igual que `Gasto.formulas`:
    # ninguna necesita indexarse ni filtrarse por su color. El valor lo valida
    # el serializer porque acaba dentro del CSS de la tabla. Columna real en la
    # migracion 0062 (maniobras es managed=False).
    colores = models.JSONField(default=dict, blank=True)

    # ── Auditoría (quién/cuándo). editable=False / auto_now → read_only en el
    # serializer; created_by/updated_by se rellenan en perform_create/update. ──
    created_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    def __str__(self):
        return f"{self.solicita} - {self.codigo_pis}"

    class Meta:
        managed = False  # Para que use tu tabla de pgAdmin
        db_table = 'maniobras'
        
class Gasto(models.Model):
    maniobra = models.OneToOneField(Maniobra, on_delete=models.CASCADE, related_name='gasto')
    fecha_entrega_mercancia = models.CharField(max_length=50, null=True, blank=True)
    casetas_ida = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    casetas_regreso = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    gastos_adicionales = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    entregado = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    gasto_tag = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    gasto_diesel = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    comision_operador = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    reparaciones = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    gastos_totales = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    facturado = models.CharField(max_length=50, null=True, blank=True)
    descripcion_gastos = models.TextField(null=True, blank=True)
    # Texto libre propio del gasto. NO es la `unidad` de la maniobra (placas del
    # tracto): se escribe a mano en la fila y no se deriva del folio.
    unidad = models.CharField(max_length=100, null=True, blank=True)

    # Relleno elegido a mano para la fila, "#rrggbb", o NULL si no se ha pintado.
    # Mismo contrato que Maniobra.color y Vacio.color (migraciones 0047 y 0048):
    # el valor acaba dentro del CSS de la tabla, así que lo valida el serializer.
    color = models.CharField(max_length=7, null=True, blank=True)

    # Relleno de CELDAS sueltas: {columna: "#rrggbb"}. Es el otro balde, aparte
    # del `color` de arriba que pinta la fila entera: para senalar UN dato,
    # pintar la fila tapa los otros treinta. El de la celda GANA al de la fila,
    # que a su vez gana al del status. Una clave que no sea una columna de la
    # tabla no pinta nada: es inerte, no un error.
    #
    # Un solo jsonb y no una columna por celda, igual que `Gasto.formulas`:
    # ninguna necesita indexarse ni filtrarse por su color. El valor lo valida
    # el serializer porque acaba dentro del CSS de la tabla. Columna real en la
    # migracion 0062 (gastos es managed=False).
    colores = models.JSONField(default=dict, blank=True)

    # Desglose tal cual se escribió en cada celda de dinero, por campo:
    # {"casetas_ida": "=150+230+430"}. La columna de dinero guarda el TOTAL —es
    # lo que suma save()—; esto solo sirve para volver a enseñar la fórmula al
    # editar, como hace Excel. Sin fórmula, la clave no está.
    #
    # Un solo jsonb en vez de una columna por campo: son 8 campos de dinero y
    # ninguno necesita indexarse ni filtrarse por su fórmula.
    formulas = models.JSONField(default=dict, blank=True)

    # ── Auditoría (quién/cuándo) ──
    created_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    def save(self, *args, **kwargs):
        campos = [
            self.casetas_ida or 0,
            self.casetas_regreso or 0,
            self.gastos_adicionales or 0,
            self.gasto_tag or 0,
            self.gasto_diesel or 0,
            self.comision_operador or 0,
            self.reparaciones or 0,
        ]
        self.gastos_totales = sum(campos)
        super().save(*args, **kwargs)
        
    def __str__(self):
        return f"Carta Porte: {self.carta_porte}"

    class Meta:
        managed = False
        db_table = 'gastos'

class Vacio(models.Model):
    # De que maniobra salio este vacio. Lo pone _crear_vacios_del_folio al dar de
    # alta la fila, que es el unico momento en que se sabe con certeza. Un vacio
    # creado a mano en la pagina de Vacios se queda en NULL, que es la verdad: no
    # viene de ninguna maniobra.
    #
    # Antes de esta columna (migracion 0061) el enlace se adivinaba por el
    # contenedor y solo entre los pendientes (_vacio_pendiente en views.py). Esa
    # via sigue en pie para NO duplicar vacios al asignar el folio; lo que ya no
    # depende de ella es la lectura, porque el mismo contenedor vuelve a pasar
    # meses despues y no distingue un viaje del otro.
    #
    # La columna real la añade la 0061 via RunSQL (vacios es managed=False),
    # igual que Maniobra.cliente_fk en la 0028.
    maniobra = models.ForeignKey(
        'api.Maniobra', null=True, blank=True, on_delete=models.SET_NULL,
        db_column='maniobra_id', related_name='vacios',
    )
    contenedor = models.CharField(max_length=255, null=True, blank=True)
    # Tipo del contenedor (40HC, 20DC…). Texto libre: no hay catálogo de tipos y
    # el histórico de Maniobra.tipo tampoco lo tiene.
    tipo_contenedor = models.CharField(max_length=100, null=True, blank=True)
    # Empleado con cargo 'Coordinador' que lleva el vacío. Se guarda el NOMBRE y
    # no una FK, igual que operador/transportista en esta misma tabla: `vacios`
    # es managed=False y el resto de sus referencias a personas ya son por texto.
    coordinador = models.CharField(max_length=255, null=True, blank=True)
    patio = models.CharField(max_length=255, null=True, blank=True)
    fecha_maniobra = models.DateField(null=True, blank=True)
    fecha_entrega = models.DateField(null=True, blank=True)
    fecha_notificacion_cliente = models.CharField(max_length=50, null=True, blank=True)
    status = models.CharField(max_length=100, null=True, blank=True)
    # STATUS EIR: en qué punto está el EIR físico del vacío. Va aparte de `status`
    # (que es el del vacío en sí) porque son dos cosas independientes: un vacío
    # entregado puede seguir con el EIR pendiente. Columna real en la migración
    # 0032 (managed=False). Con `choices`, DRF valida solo y rechaza cualquier
    # otro valor con un 400 — no hace falta escribir la validación.
    STATUS_EIR_CHOICES = [
        ('enviado',        'Enviado'),
        ('pendiente',      'Pendiente'),
        ('sin_eir_fisico', 'Sin EIR Físico'),
    ]
    status_eir = models.CharField(
        max_length=20, choices=STATUS_EIR_CHOICES, null=True, blank=True
    )
    # Reprogramación. Columna PROPIA y no un valor más de `status`: es un estado
    # INDEPENDIENTE de Pendiente/Entregado, no los sustituye. Un vacío entregado
    # puede estar reprogramado y al quitarle la reprogramación su Entregado sigue
    # intacto — con un solo campo compartido, ese valor se habría perdido.
    # Por eso el filtro REPROGRAMADOS pregunta por esta columna y no por status.
    reprogramado = models.BooleanField(default=False)
    # Solo tiene sentido con reprogramado=True; la UI oculta el campo si no lo
    # está. NO se borra al desmarcar: es un dato que escribió una persona.
    fecha_reprogramacion = models.DateField(null=True, blank=True)
    # La cita de la reprogramación (usuario, 2026-12-09): fecha y hora, como
    # `cita`. Mismas reglas que fecha_reprogramacion: solo se ve reprogramado y
    # no se borra al desmarcar.
    cita_reprogramacion = models.DateTimeField(null=True, blank=True)
    operador = models.CharField(max_length=255, null=True, blank=True)
    # Vacíos: transportista del vacío y segundo operador ("Entregó"), que se filtra
    # por ese transportista (mismo patrón que Maniobra). Nullable → las filas
    # existentes quedan en NULL. Columnas reales en la migración 0025 (managed=False).
    transportista = models.CharField(max_length=255, null=True, blank=True)
    operador_entrega = models.CharField(max_length=255, null=True, blank=True)
    # La hora a la que hay que estar en la terminal. Fue texto libre hasta la
    # 0063, donde se convirtio: nadie la habia usado nunca.
    #
    # Un instante y no fecha + hora en dos columnas. El par separado
    # (Maniobra.fecha_entrega_mercancia + hora_entrega) existe para las fechas
    # que se RECORTAN a dia y viajan como 'YYYY-MM-DD' a documentos y gastos;
    # esta no se recorta, se lee entera, y para imprimirla ya esta
    # _fecha_hora_doc, que la pasa a la hora de operacion. Mismo tipo que
    # ReporteViaje.cita, que es esta misma idea en otra tabla.
    cita = models.DateTimeField(null=True, blank=True)
    cd = models.CharField(max_length=255, null=True, blank=True)

    # Color de relleno de la fila, elegido a mano. Mismo contrato que
    # Maniobra.color: "#rrggbb" o NULL, validado en el serializer porque el valor
    # acaba en el CSS de la tabla. Aquí no hay color por status que sobreescribir
    # —las filas de Vacios no se pintan solas—, así que NULL devuelve la fila al
    # fondo normal. Columna real en la migracion 0048 (tabla managed=False).
    color = models.CharField(max_length=7, null=True, blank=True)

    # Relleno de CELDAS sueltas: {columna: "#rrggbb"}. Es el otro balde, aparte
    # del `color` de arriba que pinta la fila entera: para senalar UN dato,
    # pintar la fila tapa los otros treinta. El de la celda GANA al de la fila,
    # que a su vez gana al del status. Una clave que no sea una columna de la
    # tabla no pinta nada: es inerte, no un error.
    #
    # Un solo jsonb y no una columna por celda, igual que `Gasto.formulas`:
    # ninguna necesita indexarse ni filtrarse por su color. El valor lo valida
    # el serializer porque acaba dentro del CSS de la tabla. Columna real en la
    # migracion 0062 (vacios es managed=False).
    colores = models.JSONField(default=dict, blank=True)

    # ── Auditoría (quién/cuándo) ──
    created_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    def __str__(self):
        return str(self.contenedor) if self.contenedor else "Vacio sin contenedor"

    class Meta:
        managed = False
        db_table = 'vacios'

class Patio(models.Model):
    nombre = models.CharField(max_length=100)
    # CON CITA: este patio exige una hora concreta para recibir el vacio, y esa
    # hora se captura en Vacios.cita. El que NO la exige recibe a cita abierta,
    # y eso es lo que la columna CITA de Vacios enseña sola mientras nadie
    # escriba una hora: es un dato DERIVADO del catalogo, no se guarda en el
    # vacio, asi que marcar el patio corrige de golpe todos los suyos.
    con_cita = models.BooleanField(default=False)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Empleado(models.Model):
    nombre_trabajador = models.CharField(max_length=255)
    # OJO: el modelo MIENTE sobre el tipo. Aqui pone CharField, pero la columna
    # real es `date` (la tabla es managed=False, la creo pgAdmin, y cambiar el
    # modelo nunca altero el esquema — mismo caso que Maniobra.fecha_pis). Django
    # devuelve un objeto date, no una cadena.
    #
    # No se corrige a DateField para no tocar lo que ya lee este campo. Quien
    # necesite la fecha usa `fecha_de_ingreso()`, que acepta las dos formas.
    fecha_ingreso = models.CharField(max_length=50, null=True, blank=True)
    nss = models.CharField(max_length=255, null=True, blank=True)
    cargo = models.CharField(max_length=255, null=True, blank=True)
    telefono = models.CharField(max_length=20, null=True, blank=True)
    # Fecha de BAJA. DateField de verdad —y no varchar como fecha_ingreso—
    # porque la columna la crea la migracion 0067 y no pgAdmin: no hay historico
    # de texto libre que respetar. Con ella puesta, la nomina sigue enseñando al
    # empleado pero marcado de baja, para poder capturarle el finiquito despues
    # (usuario, 2026-09-03). Columna real en la 0067 (tabla managed=False).
    fecha_salida = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.nombre_trabajador

    class Meta:
        managed = False  # Usa tu propia tabla de pgAdmin
        db_table = 'empleados'
        ordering = ['id']


class EmpleadoPeriodo(models.Model):
    """Un paso de un empleado por la empresa: ingreso y salida. Lo escribe SOLO
    el trigger de `empleados` (ver historial_empleados.py); una fecha mal
    capturada que ya quedo en un periodo anterior se corrige en el /admin.

    `empleado_id` no es ForeignKey a proposito: el periodo sobrevive al borrado
    del empleado, y de ahi que guarde su nombre y cargo.
    """
    empleado_id    = models.BigIntegerField(db_index=True)
    nombre         = models.CharField(max_length=255)
    cargo          = models.CharField(max_length=255, blank=True, default='')
    ingreso        = models.DateField(null=True, blank=True)
    salida         = models.DateField(null=True, blank=True)
    salida_quitada = models.DateField(null=True, blank=True, editable=False)

    class Meta:
        managed  = True
        ordering = ['nombre', 'empleado_id', '-id']
        verbose_name = 'periodo de empleado'
        verbose_name_plural = 'historial de empleados'

    def __str__(self):
        return f"{self.nombre}: {self.ingreso or '?'} a {self.salida or '—'}"


# ── Nomina ───────────────────────────────────────────────────────────────────
# La tabla de Finanzas > Nomina. Lee el catalogo de empleados y le añade lo que
# se captura: sueldo, dias tomados y finiquito.

# Dias de vacaciones por año cumplido. Es la tabla que dicto el usuario
# (2026-09-03), que sigue a la Ley Federal del Trabajo reformada en 2023.
#
# De 31 años en adelante NO se dijo nada y aqui se queda en 30: es el ultimo
# tramo conocido. Si algun dia hay que seguir subiendo (la ley suma dos dias por
# cada cinco años), el sitio es este.
def dias_de_vacaciones(anios):
    """Los dias que le tocan a quien lleva `anios` años cumplidos."""
    if anios < 1:
        return 0
    if anios <= 5:
        return 10 + anios * 2       # 1→12, 2→14, 3→16, 4→18, 5→20
    if anios <= 10:
        return 22
    if anios <= 15:
        return 24
    if anios <= 20:
        return 26
    if anios <= 25:
        return 28
    return 30


def fecha_de_ingreso(empleado):
    """La fecha de ingreso como `date`, o None si no hay una legible.

    Acepta las DOS formas a proposito, y no por prudencia gratuita: el modelo
    declara `fecha_ingreso` como CharField pero la columna REAL es `date`, asi
    que Django devuelve un objeto date. Fiarse del modelo aqui costo un 500 en la
    primera lectura contra la base de verdad, y las pruebas no lo veian porque
    settings_test crea la tabla DESDE el modelo — o sea, como texto.

    El camino de la cadena se queda igualmente: si en otro entorno la columna es
    varchar, lo que no case con 'YYYY-MM-DD' cuenta como sin fecha y ese empleado
    sale con 0 dias de vacaciones en vez de con un numero inventado.
    """
    valor = empleado.fecha_ingreso
    if isinstance(valor, date):
        return valor
    casa = re.match(r'^(\d{4})-(\d{2})-(\d{2})$', (valor or '').strip())
    if not casa:
        return None
    try:
        return date(int(casa.group(1)), int(casa.group(2)), int(casa.group(3)))
    except ValueError:      # '2026-02-31' y demas fechas que no existen
        return None


def anios_cumplidos(ingreso, hoy=None):
    """Años COMPLETOS trabajados. Es lo que decide los dias de vacaciones.

    Cumplidos y no empezados: quien entro el 30/01/2022 lleva 4 años hasta el
    29/01/2027 y 5 a partir del 30. De ahi que la prima vacacional se actualice
    sola el dia del aniversario, sin que nadie toque nada.
    """
    if ingreso is None:
        return 0
    hoy = hoy or date.today()
    anios = hoy.year - ingreso.year
    if (hoy.month, hoy.day) < (ingreso.month, ingreso.day):
        anios -= 1
    return max(anios, 0)


def _lunes(anio, mes, n):
    """El n-esimo lunes del mes."""
    primero = date(anio, mes, 1)
    return primero + timedelta(days=(-primero.weekday()) % 7 + 7 * (n - 1))


def feriados_de_ley(anio):
    """Descanso obligatorio del art. 74 de la LFT (usuario, 2026-10-14).

    Semana Santa NO esta: no es de ley. Tampoco las jornadas electorales
    (fraccion IX), que no tienen fecha fija: si un dia de esos cae en unas
    vacaciones, se descuenta.
    """
    dias = {
        date(anio, 1, 1),
        _lunes(anio, 2, 1),      # Constitucion
        _lunes(anio, 3, 3),      # Natalicio de Benito Juarez
        date(anio, 5, 1),
        date(anio, 9, 16),
        _lunes(anio, 11, 3),     # Revolucion
        date(anio, 12, 25),
    }
    if (anio - 2024) % 6 == 0:   # transmision del Ejecutivo Federal: 2024, 2030...
        dias.add(date(anio, 10, 1))
    return dias


def _aniversario(ingreso, anio):
    try:
        return ingreso.replace(year=anio)
    except ValueError:           # entro un 29 de febrero
        return date(anio, 2, 28)


def periodo_vacacional(ingreso, hoy=None):
    """[inicio, fin) del año de aniversario en curso: es lo que renueva los dias
    de vacaciones. Sin fecha de ingreso, el año natural."""
    hoy = hoy or date.today()
    if ingreso is None:
        return date(hoy.year, 1, 1), date(hoy.year + 1, 1, 1)
    inicio = _aniversario(ingreso, hoy.year)
    if inicio > hoy:
        inicio = _aniversario(ingreso, hoy.year - 1)
    return inicio, _aniversario(ingreso, inicio.year + 1)


def contar_dias_tomados(fechas, ingreso, hoy=None):
    """Dias del calendario de vacaciones dentro del año de aniversario, sin los
    feriados de ley: el feriado se marca en el calendario para que se vea el
    periodo entero, pero no gasta vacaciones (usuario, 2026-10-14). Cuenta
    tambien los dias ya programados de ese año que aun no llegan."""
    inicio, fin = periodo_vacacional(ingreso, hoy)
    return sum(1 for f in fechas
               if inicio <= f < fin and f not in feriados_de_ley(f.year))


class NominaEmpleado(models.Model):
    """Lo que la nomina CAPTURA de cada empleado. Uno por empleado.

    Aqui vive solo lo que escribe una persona. El nombre y el puesto se leen del
    catalogo en cada lectura, y la antiguedad, los dias de vacaciones y la prima
    se CALCULAN en el serializer: guardar un dato al lado de sus operandos es
    garantizar que algun dia se contradigan, y ademas la prima tiene que cambiar
    sola el dia que el empleado cumple otro año.

    La fila nace la primera vez que se escribe algo (get_or_create en el
    ViewSet). Un empleado al que nadie le ha puesto sueldo no necesita fila para
    salir en la tabla: la nomina lista el CATALOGO, no esta tabla.
    """
    # db_constraint=False por el mismo motivo que ManiobraCostoExtra.maniobra:
    # `api` corre sin migraciones en la base de test, donde `empleados`
    # (managed=False) no existe, y un constraint contra ella romperia la creacion
    # de la BD de pruebas. El CASCADE del ORM sigue actuando en los borrados por
    # Django, que es por donde se borra un empleado.
    empleado = models.OneToOneField(
        'api.Empleado', on_delete=models.CASCADE,
        db_column='empleado_id', related_name='nomina', db_constraint=False,
    )
    # Sueldo SEMANAL (usuario, 2026-09-03). La prima vacacional usa este entre 7;
    # el SUELDO DIARIO de la tabla es otro calculo (ver sueldo_diario). Va en el nombre de la columna de la
    # pantalla para que nadie capture aqui un mensual: descuadraria la prima de
    # esa persona sin avisar de nada.
    sueldo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Dias de vacaciones ya disfrutados. Con decimales porque la celda acepta la
    # misma suma desglosada que las de Gastos (=5+3) y esa devuelve 2 decimales.
    dias_tomados = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    finiquito = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    # El texto de la formula de `dias_tomados`, para poder volver a enseñarlo al
    # editar. Un solo jsonb y no una columna por celda, igual que Gasto.formulas.
    formulas = models.JSONField(default=dict, blank=True)

    creado_en      = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        managed  = True
        ordering = ['empleado_id']

    def __str__(self):
        return f"Nomina de {self.empleado.nombre_trabajador}"

    # ── Calculados. No se guardan: ver el docstring ─────────────────────────
    def anios(self, hoy=None):
        return anios_cumplidos(fecha_de_ingreso(self.empleado), hoy)

    def dias_vacaciones(self, hoy=None):
        return dias_de_vacaciones(self.anios(hoy))

    def dias_tomados_calendario(self, fechas=None, hoy=None):
        """`fechas` las pasa la lista ya agrupadas, para no consultar una vez
        por empleado; sin ellas se leen aqui."""
        if fechas is None:
            fechas = VacacionDia.objects.filter(
                empleado_id=self.empleado_id).values_list('fecha', flat=True)
        return contar_dias_tomados(fechas, fecha_de_ingreso(self.empleado), hoy)

    def sueldo_mensual(self):
        """Semanal × 4 (usuario, 2026-10-06). Es tambien lo que cuesta al mes en
        la utilidad: cuatro semanas fijas, sin repartir semanas entre meses."""
        return None if self.sueldo is None else self.sueldo * 4

    def sueldo_diario(self, hoy=None):
        """Mensual entre los dias del mes EN CURSO: cambia solo al cambiar de mes.

        No lo usa la prima, que sigue con semanal ÷ 7 (usuario, 2026-10-06).
        """
        if self.sueldo is None:
            return None
        hoy = hoy or date.today()
        dias = calendar.monthrange(hoy.year, hoy.month)[1]
        return (self.sueldo_mensual() / dias).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    def prima_vacacional(self, hoy=None):
        """Salario diario × dias de vacaciones × 0.25.

        None y no 0 cuando falta el sueldo: "todavia no se ha capturado" no es
        "no le toca prima", y en la pantalla se leen distinto.
        """
        if self.sueldo is None:
            return None
        diario = self.sueldo / Decimal(7)
        prima = diario * self.dias_vacaciones(hoy) * Decimal('0.25')
        return prima.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


class SueldoHistorial(models.Model):
    """Cada sueldo semanal que ha tenido un empleado y desde cuando (usuario, 2026-10-06).

    Lo usa SOLO la utilidad: un mes cuenta el sueldo vigente su ultimo dia, asi
    que subir un sueldo en noviembre no mueve agosto. La tabla de Nomina sigue
    leyendo NominaEmpleado.sueldo, que es el actual.

    Lo escribe el PATCH de la nomina: un renglon por dia de cambio, y una
    correccion el mismo dia pisa el suyo. Corregir un dia anterior es cosa del
    /admin. `desde` null = desde siempre: los sueldos que ya existian al crear
    esta tabla (0076). `sueldo` null = se borro el sueldo ese dia.
    """
    # db_constraint=False por lo mismo que NominaEmpleado.empleado.
    empleado = models.ForeignKey(
        'api.Empleado', on_delete=models.CASCADE,
        db_column='empleado_id', related_name='sueldos', db_constraint=False,
    )
    sueldo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    desde  = models.DateField(null=True, blank=True)

    class Meta:
        managed  = True
        ordering = ['empleado_id', 'desde']
        verbose_name_plural = 'historial de sueldos'
        constraints = [models.UniqueConstraint(fields=['empleado', 'desde'],
                                               name='sueldo_unico_por_dia')]

    def __str__(self):
        return f"{self.empleado_id}: {self.sueldo} desde {self.desde or 'siempre'}"


class VacacionDia(models.Model):
    """Un dia de vacaciones de un empleado en el calendario de la nomina.

    UNA fila por DIA y EMPLEADO, y no un rango: asi la base impide que alguien
    tenga el mismo dia dos veces y contar los dias tomados es contar filas. El
    modal captura un rango y crea sus dias de una vez.

    Hasta la 0080 `fecha` era unica —dos empleados no podian salir el mismo
    dia—. Ya no (usuario, 2026-10-14): hay temporadas en que salen varios, y el
    calendario solo AVISA antes de juntar a dos.
    """
    fecha = models.DateField()
    # db_constraint=False por lo mismo que NominaEmpleado.empleado.
    empleado = models.ForeignKey(
        'api.Empleado', on_delete=models.CASCADE,
        db_column='empleado_id', related_name='vacaciones', db_constraint=False,
    )
    nota = models.CharField(max_length=255, blank=True, default='')
    # "#rrggbb" o vacio. Mismo contrato que Maniobra.color y validado en el
    # serializer por el mismo motivo: el valor acaba en el CSS del calendario.
    color = models.CharField(max_length=7, blank=True, default='')

    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed  = True
        ordering = ['fecha', 'id']
        constraints = [models.UniqueConstraint(fields=['fecha', 'empleado'],
                                               name='vacacion_un_dia_por_empleado')]

    def __str__(self):
        return f"{self.fecha} — {self.empleado.nombre_trabajador}"


class ClientePrincipal(models.Model):
    """El cliente de verdad, que agrupa varias direcciones (Fase 2 de
    PLAN_MODULO_FINANZAS.md, D4). Las ventas por cliente se agrupan aquí y de
    aquí salen los días de crédito de las cuentas por cobrar (P28, P47)."""
    nombre = models.CharField(max_length=255, unique=True)
    # Días naturales desde la fecha de emisión de la factura (P28, P36).
    dias_credito = models.PositiveIntegerField(default=0)

    class Meta:
        managed = True
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Cliente(models.Model):
    # En pantalla este catálogo se llama DIRECCIONES (D4). La tabla no se
    # renombra: `maniobras.cliente_fk` y todo lo que ya la lee siguen igual.
    nombre_cliente = models.CharField(max_length=255)
    domicilio = models.TextField(blank=True, default='')
    colonia = models.CharField(max_length=255, blank=True, default='')
    ciudad = models.CharField(max_length=255, blank=True, default='')
    # Sin principal = "sin cliente asignado" en los dashboards (P48).
    cliente_principal = models.ForeignKey(
        ClientePrincipal, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='direcciones',
    )

    class Meta:
        managed = True
        ordering = ['nombre_cliente']

    def __str__(self):
        return self.nombre_cliente


class Folio(models.Model):
    MANZANILLO = 'manzanillo'
    LAZARO     = 'lazaro'
    TABLA_CHOICES = [
        (MANZANILLO, 'Folios Manzanillo'),
        (LAZARO,     'Folios Lázaro C'),
    ]

    tabla      = models.CharField(max_length=20, choices=TABLA_CHOICES, db_index=True)
    numero     = models.IntegerField()
    letra      = models.CharField(max_length=1)
    codigo     = models.CharField(max_length=30, unique=True)
    asignacion = models.CharField(max_length=40, blank=True, default='')

    class Meta:
        managed  = True
        ordering = ['tabla', 'numero']
        constraints = [
            models.UniqueConstraint(fields=['tabla', 'numero'], name='uniq_folio_tabla_numero'),
        ]

    def __str__(self):
        return self.codigo


# Ciclo de 14 letras "FRABA"+"CONTAINER". Cada lote de AÑADIR FOLIOS reinicia
# siempre en F (confirmado con el usuario) — el índice dentro del lote define
# la letra, no numero % 14.
LETRAS_CICLO = ['F', 'R', 'A', 'B', 'A', 'C', 'O', 'N', 'T', 'A', 'I', 'N', 'E', 'R']
BATCH_SIZE   = len(LETRAS_CICLO)  # 14

START_NUMERO = {Folio.MANZANILLO: 2279, Folio.LAZARO: 323}
FORMATO_CODIGO = {
    Folio.MANZANILLO: '{letra}-{numero}',
    Folio.LAZARO:     '{letra}-LCR-{numero}',
}

# ponytail: sin campos de auditoría (created_by/updated_by). El único dato
# editable es `asignacion` y no hay borrado en la UI; se añaden con el mismo
# bloque de 4 líneas de Maniobra/Gasto/Vacio si algún día hace falta.


class Origen(models.Model):
    ciudad = models.CharField(max_length=255)

    class Meta:
        managed = True
        ordering = ['ciudad']

    def __str__(self):
        return self.ciudad


class Destino(models.Model):
    ciudad = models.CharField(max_length=255)

    class Meta:
        managed = True
        ordering = ['ciudad']

    def __str__(self):
        return self.ciudad


class FotoRegistro(models.Model):
    # Los dos primeros son fotos de trabajo, que el navegador recomprime a JPEG
    # hasta caber en 2 MB. Los seis de catalogos son DOCUMENTOS: entran tal cual,
    # admiten PDF y llegan hasta 10 MB, porque una tarjeta de circulacion
    # recomprimida deja de servir para lo que se guarda.
    #
    # Va aqui y no en una tabla nueva porque es el mismo problema ya resuelto:
    # bytes con su mime, colgados de (tipo, registro_id). 'Permisos Full' usa los
    # dos huecos —el permiso suele venir en dos hojas—; el resto solo el primero.
    TIPO_CHOICES = [
        ('maniobra', 'Maniobra'),
        ('vacio', 'Vacío'),
        ('tracto_tarjeta', 'Tracto · Tarjeta de Circulación'),
        ('tracto_full', 'Tracto · Permisos Full'),
        ('tracto_fisico', 'Tracto · Físico Mecánica'),
        ('tracto_humo', 'Tracto · Humo'),
        ('remolque_full', 'Remolque · Permisos Full'),
        ('remolque_fisico', 'Remolque · Físico Mecánica'),
    ]
    tipo        = models.CharField(max_length=20, choices=TIPO_CHOICES)
    registro_id = models.IntegerField()
    foto_1      = models.BinaryField(null=True, blank=True)
    foto_1_mime = models.CharField(max_length=30, null=True, blank=True)
    foto_2      = models.BinaryField(null=True, blank=True)
    foto_2_mime = models.CharField(max_length=30, null=True, blank=True)

    class Meta:
        managed = True
        unique_together = [('tipo', 'registro_id')]

    def __str__(self):
        return f"Fotos {self.tipo} #{self.registro_id}"


class MovimientoLocal(models.Model):
    PENDIENTE = 'pendiente'
    PAGADO    = 'pagado'
    STATUS_CHOICES = [
        (PENDIENTE, 'Pendiente'),
        (PAGADO,    'Pagado'),
    ]

    fecha      = models.DateField(null=True, blank=True)
    operador   = models.CharField(max_length=255, null=True, blank=True)
    movimiento = models.CharField(max_length=500, null=True, blank=True)
    unidad     = models.CharField(max_length=255, null=True, blank=True)
    contenedor = models.CharField(max_length=255, null=True, blank=True)
    status     = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=PENDIENTE,
        db_index=True,
    )

    # ── Auditoría (quién/cuándo) ──
    created_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        managed  = True
        ordering = ['-id']

    def __str__(self):
        return f"Movimiento #{self.id} - {self.operador or 's/operador'}"


class Transportista(models.Model):
    nombre = models.CharField(max_length=255, unique=True)

    class Meta:
        managed  = True
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Cargo(models.Model):
    nombre = models.CharField(max_length=255, unique=True)

    class Meta:
        managed  = True
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class UnidadTercero(models.Model):
    """Placas de una unidad de transportista tercero, con el transportista
    (por nombre) asignado — mismo patrón que Maniobra.transportista."""
    placas        = models.CharField(max_length=255)
    transportista = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        managed  = True
        ordering = ['placas']

    def __str__(self):
        return self.placas


class OperadorTercero(models.Model):
    """Operador (chofer) de un transportista tercero, con el transportista
    (por nombre) asignado."""
    nombre        = models.CharField(max_length=255)
    transportista = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        managed  = True
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class CostoExtra(models.Model):
    """Catálogo de conceptos de costo extra (Finanzas → Costos extra).

    `costo` es Decimal y no CharField como el `peso` de Maniobra: aquí Sí se
    suman importes en BD (el reporte por folio que vendrá después), y sumar
    texto obliga a castear en cada consulta. MinValueValidator(0) lo aplica DRF
    solo, sin escribir validación en el serializer.
    """
    movimiento = models.CharField(max_length=255)
    costo      = models.DecimalField(
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(Decimal('0'))],
    )

    class Meta:
        managed  = True
        ordering = ['id']

    def __str__(self):
        return f"{self.movimiento} (${self.costo})"


class ManiobraCostoExtra(models.Model):
    """Un costo extra seleccionado en una maniobra, con la tarifa CONGELADA.

    `movimiento` y `costo` se copian del catálogo al seleccionar y no vuelven a
    tocarse: subir la tarifa de "Grúa" de 500 a 600 no debe reescribir lo que
    costó un servicio de agosto. Por eso hay columnas propias aquí y no un
    simple JOIN al catálogo (decisión del usuario, 2026-08-20).

    Tabla de enlace y no una columna JSON en `maniobras` porque el reporte que
    vendrá después ("recuperarlo con el folio") es un SUM sobre un JOIN, no un
    recorrido de arrays JSON.
    """
    # db_constraint=False en las dos FK por el mismo motivo que
    # DispositivoConfianza.usuario: `api` corre sin migraciones en la base de
    # test, donde las tablas managed=False (maniobras) no existen, y un
    # constraint contra ellas rompería la creación de la BD de pruebas.
    # El CASCADE del ORM sigue actuando en los borrados por Django.
    maniobra = models.ForeignKey(
        Maniobra, on_delete=models.CASCADE,
        related_name='costos_extra_links', db_constraint=False,
    )
    # SET_NULL y no CASCADE/PROTECT: si el admin borra el concepto del catálogo,
    # lo que ya se cobró en una maniobra no puede evaporarse (CASCADE) ni dejar
    # el catálogo imborrable (PROTECT). El enlace sobrevive huérfano con su
    # importe congelado; solo deja de ofrecerse para nuevas selecciones.
    costo_extra = models.ForeignKey(
        CostoExtra, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', db_constraint=False,
    )
    movimiento = models.CharField(max_length=255)
    costo      = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        managed  = True
        ordering = ['id']
        constraints = [
            # Un mismo concepto no puede estar dos veces en la misma maniobra.
            # Postgres permite varios NULL aquí, así que los enlaces huérfanos
            # (costo_extra borrado del catálogo) no chocan entre sí.
            models.UniqueConstraint(
                fields=['maniobra', 'costo_extra'],
                name='uniq_maniobra_costo_extra',
            ),
        ]

    def __str__(self):
        return f"Maniobra #{self.maniobra_id} · {self.movimiento} (${self.costo})"


class Pendiente(models.Model):
    """Una línea de la lista de pendientes de un tablero.

    Cinco tableros fijos con nombre de persona, compartidos por toda la empresa:
    no hay noción de dueño ni de usuario, todos ven y marcan lo mismo. Van como
    `choices` y no como tabla de catálogo porque son cinco valores que no cambian
    — una tabla, su ABM y su pantalla serían andamiaje para nada. Añadir un sexto
    tablero es una línea aquí y otra en PendientesPage.jsx.

    Se borran a mano, con el botón de la lista, y NO caducan solos: el borrado
    lo puede hacer cualquier usuario autenticado (decidido con el usuario el
    2026-08-25).
    """
    TABLERO_CHOICES = [
        ('ali',     'Ali'),
        ('enrique', 'Enrique'),
        ('mari',    'Mari'),
        ('shell',   'Shell'),
        ('edson',   'Edson'),
    ]
    # Con `choices`, DRF rechaza solo cualquier otro tablero con un 400: no hace
    # falta escribir la validación.
    tablero   = models.CharField(max_length=20, choices=TABLERO_CHOICES, db_index=True)
    texto     = models.CharField(max_length=500)
    hecho     = models.BooleanField(default=False)
    # db_index: cada listado filtra y barre por esta columna.
    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        managed  = True
        # Ascendente = orden de creación: el primero arriba, el último abajo.
        ordering = ['id']

    def __str__(self):
        return f"[{self.tablero}] {self.texto[:40]}"


# ── 9.1 fase 3: dispositivo de confianza ────────────────────────────────────
DIAS_CONFIANZA = 14  # decisión 5: ventana ABSOLUTA, no desliza.


def _caducidad_por_defecto():
    # Encapsulado aquí para que ningún sitio que cree un dispositivo pueda
    # equivocarse con la ventana. Se fija al ALTA y no se toca después.
    return timezone.now() + timedelta(days=DIAS_CONFIANZA)


class DispositivoConfianza(models.Model):
    """Equipo marcado como de confianza: salta el segundo factor (no la
    contraseña) durante 14 días absolutos desde el alta.

    La cookie lleva el token EN CLARO; aquí solo vive su hash SHA-256. Un
    vistazo a esta tabla —o un backup filtrado— no permite entrar en ningún
    sitio, porque del hash no se recupera el token. Es la misma razón por la
    que la cookie es httpOnly: esta credencial salta el MFA y no puede quedar
    al alcance de un XSS (ver tarea 9.3).

    Revocar es un UPDATE de `revocado_en`, no un DELETE: el proyecto reserva el
    DELETE para el admin (decisión A1) y esto encaja en los permisos que el rol
    estándar ya tiene, dejando además rastro de auditoría.
    """
    usuario         = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='dispositivos_confianza',
        # Sin constraint de FK a nivel de BD. `api` corre sin migraciones en la
        # base de test (las managed=False no se pueden crear ahí), y entonces sus
        # tablas se crean por syncdb ANTES que auth_user, así que un constraint a
        # auth_user rompería la creación de la BD de test. El cascade del ORM
        # sigue actuando en los borrados por Django; un huérfano solo sería
        # posible por un DELETE en SQL crudo, y sería inerte (buscar_vigente
        # exige que el usuario coincida). Ver config/settings_test.py.
        db_constraint=False,
    )
    token_hash      = models.CharField(max_length=64, unique=True)  # SHA-256 hex
    etiqueta        = models.CharField(max_length=120, blank=True, default='')
    ip_alta         = models.GenericIPAddressField(null=True, blank=True)
    user_agent_alta = models.CharField(max_length=400, blank=True, default='')
    creado_en       = models.DateTimeField(auto_now_add=True)
    expira_en       = models.DateTimeField(default=_caducidad_por_defecto)
    revocado_en     = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed  = True
        ordering = ['-creado_en']

    def __str__(self):
        cad = self.expira_en.strftime('%Y-%m-%d') if self.expira_en else '?'
        return f"{self.usuario} · {self.etiqueta or 'equipo'} (expira {cad})"

    @property
    def vigente(self):
        return self.revocado_en is None and self.expira_en > timezone.now()

    @classmethod
    def buscar_vigente(cls, usuario, token_hash):
        """Ruta crítica: el dispositivo que permite saltar el MFA. Tiene que
        ser del usuario, no estar revocado y no haber caducado. Devuelve None
        si falla cualquiera — nunca lanza."""
        if not token_hash:
            return None
        return (
            cls.objects
            .filter(
                usuario=usuario,
                token_hash=token_hash,
                revocado_en__isnull=True,
                expira_en__gt=timezone.now(),
            )
            .first()
        )


class PerfilUsuario(models.Model):
    """Qué empleado es cada usuario (Fase 0 de PLAN_MODULO_FINANZAS.md).

    Sin esto el sistema no sabe el cargo de quien inicia sesión. El cargo NO se
    copia aquí: se lee de `empleado.cargo`, así que cambiarlo en Catálogos cambia
    lo que ese usuario puede hacer. Se asigna en el admin de Django.

    Un empleado borrado a mano en pgAdmin deja el perfil apuntando a nada:
    `perfil.empleado` lanza DoesNotExist y quien lo lea debe tratarlo como
    "sin empleado".
    """
    # db_constraint=False en las dos, por los motivos de siempre: hacia auth_user
    # el de DispositivoConfianza.usuario; hacia `empleados` (managed=False) el de
    # NominaEmpleado.empleado.
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='perfil', db_constraint=False,
    )
    # OneToOne y no FK: dos usuarios con el mismo empleado serían dos cuentas de
    # una persona, y el cargo de una abriría la otra.
    empleado = models.OneToOneField(
        'api.Empleado', on_delete=models.DO_NOTHING,
        db_column='empleado_id', related_name='perfil', db_constraint=False,
        null=True, blank=True,
    )

    class Meta:
        managed = True
        verbose_name = 'perfil de usuario'
        verbose_name_plural = 'perfiles de usuario'

    def __str__(self):
        return f"{self.usuario} → {self.empleado_id or 'sin empleado'}"


class Factura(models.Model):
    """Una factura emitida: la página FACTURACIÓN (usuario, 2026-10-15). Es la
    que manda: Cuentas por cobrar, Dashboards e Ingresos de Gastos salen de aquí.

    Nace VACÍA al asignar el folio a la maniobra (como el reporte de viaje), la
    serie y el folio los pone el No. Factura de Control de viajes, y el resto lo
    rellena el XML del CFDI. Por eso casi todo admite vacío: una fila sin XML es
    una factura por emitir y no suma en ningún sitio.

    Sin borrado (P65): se CANCELA. La excepción es la fila vacía que sobra al
    quitar una factura del No. Factura (ver sincronizar_facturas).
    """
    EMPRESAS = [('fraba', 'Fraba'), ('soluciones', 'Soluciones')]
    ESTADOS  = [('activa', 'Activa'), ('cancelada', 'Cancelada')]

    empresa = models.CharField(max_length=20, choices=EMPRESAS, blank=True, default='')
    serie   = models.CharField(max_length=20, blank=True, default='')
    folio   = models.CharField(max_length=40, blank=True, default='')
    # El UUID fiscal es la clave de duplicados (P3, D3) y la marca de "ya tiene
    # XML". Se guarda y NO se muestra nunca (P16): el serializer no lo expone.
    uuid    = models.CharField(max_length=36, unique=True, null=True, blank=True)
    nombre  = models.CharField(max_length=255, blank=True, default='')
    rfc     = models.CharField(max_length=20, blank=True, default='')
    # Solo la fecha: el mes de la venta y la semana de cobranza salen de aquí
    # (P9, P70), y guardar la hora obligaría a decidir la zona horaria.
    fecha_emision = models.DateField(null=True, blank=True)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    iva      = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    # El Total del CFDI: con IVA y ya restada la retención (usuario, 2026-10-15).
    total    = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    moneda   = models.CharField(max_length=5, default='MXN')
    # De los Conceptos del XML; varios conceptos se unen con " / ".
    no_identificacion = models.TextField(blank=True, default='')
    descripcion       = models.TextField(blank=True, default='')
    estado   = models.CharField(max_length=10, choices=ESTADOS, default='activa')
    # ponytail: `cobrada` ya no se lee; la sustituyó fecha_cobro (0081). Sigue
    # en la base para que el backend viejo funcione entre el migrate y el
    # despliegue. Borrarla en la siguiente migración de Finanzas.
    cobrada  = models.BooleanField(default=False)
    fecha_cobro   = models.DateField(null=True, blank=True)
    # Uso por definir (usuario, 2026-10-15): de momento texto alfanumérico.
    clave_rastreo = models.CharField(max_length=50, blank=True, default='')
    # Suma de los abonos activos de Compensación (usuario, 2026-10-22). Al
    # cubrir el total pone fecha_cobro y clave_rastreo (ver registrar_abono).
    # Las cobradas a mano antes de Compensación nacen con abonado = total (0087).
    abonado = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    # NOTAS DE CRÉDITO (usuario, 2026-12-09): CFDI de egreso, relación 01. Van
    # en esta misma tabla con su serie y folio (DEV 5…) y sus importes en
    # NEGATIVO, ligadas a la maniobra de su factura: así ventas, utilidad e
    # ingresos restan solos en el mes de la nota. La factura guarda en `notas`
    # lo que le restan (positivo); su saldo es total − notas − abonado.
    TIPOS = [('I', 'Factura'), ('E', 'Nota de crédito')]
    # db_default: el migrate va antes que el despliegue y el backend viejo inserta
    # filas sin estas columnas; la base las llena.
    tipo = models.CharField(max_length=1, choices=TIPOS, default='I', db_default='I')
    # De la nota: la factura a la que resta. Vacía mientras el XML de esa
    # factura no llega; `uuid_relacionado` (el CfdiRelacionado) la liga entonces.
    aplica_a = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT,
                                 related_name='notas_credito')
    uuid_relacionado = models.CharField(max_length=36, blank=True, default='', db_default='')
    notas = models.DecimalField(max_digits=14, decimal_places=2, default=0, db_default=0)
    # La liga la decide `maniobras.no_factura` (D1). db_constraint=False:
    # `maniobras` es managed=False y no existe en la base de test (mismo motivo
    # que Vacio.maniobra).
    maniobra = models.ForeignKey(
        'api.Maniobra', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='facturas', db_constraint=False,
    )

    created_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        ordering = ['-fecha_emision', '-id']
        indexes = [models.Index(fields=['serie', 'folio'])]

    def __str__(self):
        return f"{self.serie} {self.folio}"


class Banco(models.Model):
    """Bancos de México: la lista del pago MANUAL de Compensación (usuario,
    2026-10-22). El del CSV llega como texto y no se compara con esta lista."""
    nombre = models.CharField(max_length=80, unique=True)

    class Meta:
        managed = True
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Pago(models.Model):
    """Un pago recibido en el banco: la mitad de arriba de COMPENSACIÓN
    (usuario, 2026-10-22). Su monto es lo que dice el comprobante y es lo que
    suma la Cobranza semanal; se reparte a mano en abonos a varias facturas.
    Llega del CSV del banco o a mano. La clave de rastreo es única por
    movimiento: no puede haber dos pagos activos con la misma.
    Sin borrado: se cancela, y con él sus abonos."""
    ESTADOS = Factura.ESTADOS

    fecha   = models.DateField()
    # La hora de la transacción (usuario, 2026-12-09): la columna Hora del CSV
    # o la que se capture a mano. Aparte de `fecha` y opcional: la fecha sigue
    # mandando en la cobranza semanal y en la fecha de cobro.
    hora    = models.TimeField(null=True, blank=True)
    monto   = models.DecimalField(max_digits=14, decimal_places=2)
    clave_rastreo = models.CharField(max_length=50, blank=True, default='')
    # Texto: el "Banco Participante" del CSV tal cual, o el nombre elegido de
    # la lista de bancos en el pago manual.
    banco   = models.CharField(max_length=80)
    # El ordenante: RFC (el que casa con las facturas) y nombre (del CSV, o el
    # de las facturas en el pago manual). Vacío = sin cliente.
    rfc     = models.CharField(max_length=20, blank=True, default='')
    nombre  = models.CharField(max_length=255, blank=True, default='')
    # Referencia de la transacción y cuenta del ordenante (usuario, 2026-12-10):
    # las columnas Referencia y Cta Ordenante del CSV, o capturadas a mano.
    referencia    = models.CharField(max_length=40, blank=True, default='', db_default='')
    cta_ordenante = models.CharField(max_length=20, blank=True, default='', db_default='')
    estado  = models.CharField(max_length=10, choices=ESTADOS, default='activa')

    created_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        ordering = ['-fecha', '-id']
        constraints = [models.UniqueConstraint(
            fields=['clave_rastreo'], name='pago_clave_rastreo_unica',
            condition=models.Q(estado='activa') & ~models.Q(clave_rastreo=''))]

    def __str__(self):
        return f"{self.fecha} {self.monto}"


class Abono(models.Model):
    """Lo que un pago abona a UNA factura (usuario, 2026-10-22). La fecha y la
    clave de rastreo son las del pago. Sin borrado: se cancela."""
    ESTADOS = Factura.ESTADOS

    pago    = models.ForeignKey(Pago, on_delete=models.PROTECT, related_name='abonos')
    factura = models.ForeignKey(Factura, on_delete=models.PROTECT, related_name='abonos')
    monto   = models.DecimalField(max_digits=14, decimal_places=2)
    parcialidad = models.PositiveSmallIntegerField(default=1)
    estado  = models.CharField(max_length=10, choices=ESTADOS, default='activa')

    created_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        ordering = ['factura', 'parcialidad', 'id']

    def __str__(self):
        return f"{self.factura} #{self.parcialidad}"


class FacturaExcel(models.Model):
    """Una factura del Excel de facturación: la página AUDITORÍA. No alimenta
    nada; existe para compararla 1-1 con Facturación y ver si quien captura lo
    hace bien. La liga con la maniobra y el vencimiento los toma de su pareja en
    Facturación (misma serie y folio).
    """
    empresa = models.CharField(max_length=20, choices=Factura.EMPRESAS)
    serie   = models.CharField(max_length=20)
    folio   = models.CharField(max_length=40)
    uuid    = models.CharField(max_length=36, unique=True)
    nombre  = models.CharField(max_length=255, blank=True, default='')
    rfc     = models.CharField(max_length=20, blank=True, default='')
    fecha_emision = models.DateField()
    subtotal = models.DecimalField(max_digits=14, decimal_places=2)
    iva      = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total    = models.DecimalField(max_digits=14, decimal_places=2)
    moneda   = models.CharField(max_length=5, default='MXN')
    estado   = models.CharField(max_length=10, choices=Factura.ESTADOS, default='activa')

    created_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        ordering = ['-fecha_emision', '-id']
        indexes = [models.Index(fields=['serie', 'folio'])]

    def __str__(self):
        return f"{self.serie} {self.folio}"


# ── Cuentas por pagar y capturas manuales (Fase 4 de PLAN_MODULO_FINANZAS.md) ─
class CuentaPorPagar(models.Model):
    """La factura de un proveedor (P34, P35).

    Flete y local cuelgan de una maniobra de tercero; mantenimiento no tiene
    maniobra. Se CANCELA, no se borra, para que los meses cerrados no se muevan
    (P55). `pagada` se marca a mano (decidido con el usuario el 2026-09-30):
    lo pagado sale de lo pendiente pero sigue siendo costo de su mes.
    """
    ORIGENES = [('flete', 'Flete'), ('local', 'Local'), ('mantenimiento', 'Mantenimiento')]

    origen = models.CharField(max_length=15, choices=ORIGENES)
    # db_constraint=False: `maniobras` es managed=False (mismo motivo que Factura).
    maniobra = models.ForeignKey(
        'api.Maniobra', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='cuentas_por_pagar', db_constraint=False,
    )
    # La entrega de un vacío que hizo un tercero también es un local (usuario,
    # 2026-10-15): cuelga del vacío y no de su maniobra, que puede tener ya la
    # cuenta de su PIS. db_constraint=False: `vacios` es managed=False.
    vacio = models.ForeignKey(
        'api.Vacio', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='cuentas_por_pagar', db_constraint=False,
    )
    empresa = models.CharField(max_length=20, choices=Factura.EMPRESAS)
    no_factura = models.CharField(max_length=100, blank=True, default='')
    total = models.DecimalField(max_digits=14, decimal_places=2)
    concepto = models.CharField(max_length=255, blank=True, default='')
    fecha = models.DateField()
    # Opcional como en los clientes: vacío = 0, vence el día de la factura.
    dias_credito = models.PositiveIntegerField(default=0)
    estado = models.CharField(max_length=10, choices=Factura.ESTADOS, default='activa')
    pagada = models.BooleanField(default=False)

    created_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        ordering = ['-fecha', '-id']
        # Una cuenta activa por maniobra y origen: la fila de la maniobra en
        # Fletes o Locales tiene UNA factura de proveedor. Cancelarla deja
        # capturar otra.
        constraints = [models.UniqueConstraint(
            fields=['maniobra', 'origen'],
            condition=models.Q(maniobra__isnull=False, estado='activa'),
            name='cxp_una_activa_por_maniobra_y_origen',
        ), models.UniqueConstraint(
            fields=['vacio'],
            condition=models.Q(vacio__isnull=False, estado='activa'),
            name='cxp_una_activa_por_vacio',
        )]


class GastoFijo(models.Model):
    """La parte fija de la rejilla de gastos fijos (P19, P20, P30): renta,
    luz, internet, costo de patio… El monto es de referencia; lo pagado de
    verdad cada mes vive en GastoFijoPago (P31)."""
    PERIODICIDADES = [(1, 'Mensual'), (2, 'Bimestral'), (3, 'Trimestral'),
                      (6, 'Semestral'), (12, 'Anual')]  # P68, P71

    empresa = models.CharField(max_length=20, choices=Factura.EMPRESAS)
    concepto = models.CharField(max_length=255)
    dia_pago = models.PositiveSmallIntegerField(null=True, blank=True)
    monto = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    periodicidad = models.PositiveSmallIntegerField(choices=PERIODICIDADES, default=1)
    # Variable: cada mes se captura lo pagado. Fijo: siempre es `monto`, asi que
    # el mes solo se marca como pagado y se guarda ese monto (usuario, 2026-10-14).
    TIPOS = [('variable', 'Variable'), ('fijo', 'Fijo')]
    tipo = models.CharField(max_length=10, choices=TIPOS, default='variable')

    created_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        ordering = ['empresa', 'concepto']


class GastoFijoPago(models.Model):
    """Una celda de la rejilla: lo pagado de un gasto fijo en un mes (P30).
    `monto` NULL = no pagado. Vaciar la celda la deja en NULL en vez de borrar
    la fila, así nadie más que el admin necesita permiso de borrado."""
    gasto_fijo = models.ForeignKey(GastoFijo, on_delete=models.CASCADE, related_name='pagos')
    mes = models.DateField()  # siempre día 1
    monto = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        ordering = ['mes']
        constraints = [models.UniqueConstraint(fields=['gasto_fijo', 'mes'],
                                               name='gasto_fijo_un_pago_por_mes')]


class CapturaMensual(models.Model):
    """Lo que se captura a mano cada mes en Gastos financieros (P23–P25, P53).
    Tres tipos, cada uno se resta en su paso de la utilidad; un mes sin
    capturas vale 0 (las comisiones empiezan vacías, P25)."""
    TIPOS = [('financiero', 'Gasto financiero'), ('impuesto', 'Impuesto'),
             ('comision', 'Comisión de ventas')]

    mes = models.DateField()  # siempre día 1
    tipo = models.CharField(max_length=15, choices=TIPOS)
    concepto = models.CharField(max_length=255)
    monto = models.DecimalField(max_digits=14, decimal_places=2)

    created_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        ordering = ['mes', 'tipo', 'id']


# Dos bolitas por unidad: la 1 es la VERDE (día en que sale) y la 2 la ROJA
# (día en que vuelve). El CHECK de TorreControl ya admitía las dos, así que
# pasar de 1 a 2 no tocó el esquema — para eso estaba.
#
# El frontend tiene su propia copia en src/utils/torreControl.mjs: son dos
# repositorios distintos y un valor que cambia una vez en la vida no justifica
# un endpoint de configuración. Si se cambia aquí, cambiar allí.
BOLITAS_POR_UNIDAD = 2

INDICE_INICIO = 1   # bolita verde
INDICE_FIN    = 2   # bolita roja


class TorreControl(models.Model):
    """Una bolita ocupada del tablero de la torre de control.

    Una fila es una unidad ocupada, pegada a un día del calendario. Sin fila, la
    unidad está libre. No hay columna `ocupada` que pueda contradecir al tablero:
    colocar o mover una bolita es un UPDATE de `fecha` y liberarla es borrar la
    fila, así que los dos estados no pueden desincronizarse.

    La ocupación NO caduca. Nada la libera al cambiar de día ni de mes: se queda
    donde la dejaron hasta que alguien arrastre la bolita a UNIDADES LIBRES. Lo
    que quedó en un mes pasado lo delata el aviso del frontend, que lo deriva de
    `fecha` — por eso aquí no hace falta ninguna columna de estado ni de caducidad.
    """
    # db_constraint=False por el mismo motivo que ManiobraCostoExtra.maniobra:
    # `api` corre sin migraciones en la base de test, donde las tablas
    # managed=False (tractos) no existen, y un constraint contra ellas rompería
    # la creación de la BD de pruebas. El CASCADE del ORM sigue actuando.
    tracto = models.ForeignKey(
        Tracto, on_delete=models.CASCADE,
        related_name='bolitas', db_constraint=False,
    )
    # 1 hoy, 2 cuando se suba BOLITAS_POR_UNIDAD. El CHECK deja el esquema listo
    # para las dos; quien decide cuántas se pintan es la constante, no la base.
    indice = models.PositiveSmallIntegerField(default=1)
    fecha  = models.DateField()

    class Meta:
        managed  = True
        ordering = ['id']
        constraints = [
            # "Una bolita por unidad" vive aquí y no en el código: dos peticiones
            # simultáneas no pueden colar una bolita duplicada.
            models.UniqueConstraint(
                fields=['tracto', 'indice'],
                name='uniq_torre_control_tracto_indice',
            ),
            # De paso acota la tabla a nº de tractos × 2 filas: nadie puede
            # inflarla mandando índices arbitrarios.
            models.CheckConstraint(
                condition=models.Q(indice__gte=1, indice__lte=2),
                name='torre_control_indice_1_o_2',
            ),
        ]

    def __str__(self):
        return f"{self.tracto.no_eco}#{self.indice} → {self.fecha}"


class TorreFolio(models.Model):
    """El folio de la maniobra que está haciendo una unidad, puesto a mano.

    Es el ÚNICO vínculo entre la torre y Maniobras. Se descartó cruzar por las
    placas y por `ruta_inicio`/`ruta_fin`: esas columnas hoy están vacías y el
    tablero no puede depender de un hábito que todavía no existe. El folio, en
    cambio, ya se captura siempre.

    No guarda nada de la maniobra —ni cliente, ni destino, ni fechas—. Todo eso
    se lee del folio cada vez, así que editar la maniobra se refleja aquí solo y
    no hay dos copias que puedan contradecirse.
    """
    # OneToOne y no FK: un Eco lleva un folio a la vez. La unicidad la pone la
    # base, no el codigo, asi que dos peticiones simultaneas no pueden colar dos.
    # db_constraint=False por lo mismo que TorreControl.tracto: `tractos` es
    # managed=False y no existe en la base de pruebas.
    tracto = models.OneToOneField(
        Tracto, on_delete=models.CASCADE,
        related_name='folio_torre', db_constraint=False,
    )
    # unique: al asignar un folio a un Eco queda bloqueado para los demas
    # (decision del usuario, 2026-08-21). Un folio es una maniobra y la maniobra
    # ya tiene su unidad: repetirlo es un error de dedo, no un caso de uso.
    folio = models.CharField(max_length=100, unique=True)

    class Meta:
        managed  = True
        ordering = ['id']

    def __str__(self):
        return f"{self.tracto.no_eco} → folio {self.folio}"


# ── Reporte de viaje (coordinadores) ─────────────────────────────────────────
# El formato en papel que llena el coordinador por cada viaje. Ver
# docs/planes/PLAN_REPORTE_COORDINADORES.md (rama main) y la plantilla
# api/documentos/templates/REPORTE COORDINADORES.xlsx.

def _mismo_instante(a, b):
    """Compara un datetime de `maniobras` (timestamp SIN zona, guardado en UTC)
    con uno del reporte (con zona): sin esto, naive contra aware revienta."""
    from datetime import timezone as _tz
    a = a.replace(tzinfo=_tz.utc) if a.tzinfo is None else a
    b = b.replace(tzinfo=_tz.utc) if b.tzinfo is None else b
    return a == b


class ReporteViaje(models.Model):
    """Un reporte de viaje. Uno por folio.

    Al revés que TorreFolio —que lee la maniobra en vivo y nunca copia—, aquí lo
    que viene del folio se COPIA al crear el reporte y desde ese momento vive
    aquí. El motivo es que el reporte se FIRMA: si leyera en vivo y alguien
    corrigiera la maniobra la semana siguiente, el papel firmado y la pantalla
    dejarían de decir lo mismo, y el que vale es el papel. Un reporte es una foto
    de lo que pasó, no una vista de lo que hay.

    Los Sí/No van como BooleanField(null=True) y no con default=False: "todavía
    no contestado" no es "No", y este formato se llena por etapas a lo largo de
    varios días. Ese null es además lo que deja el "SI / NO" impreso intacto en
    el Excel, para rodearlo a mano.

    Sin columnas calculadas: KM TOTALES, RENDIMIENTO y el TOTAL de cada carga
    salen del serializer. Guardar un dato al lado de sus operandos es garantizar
    que algún día se contradigan.
    """
    RECOLECCION_CHOICES = [
        ('propio',  'Propio'),
        ('tercero', 'Tercero'),
    ]

    # unique: la regla "un reporte por folio" la pone la base y no el código, así
    # que dos peticiones simultáneas no pueden colar dos. Sin db_index aparte:
    # unique ya crea el suyo.
    folio       = models.CharField(max_length=100, unique=True)
    fecha       = models.DateField(null=True, blank=True)
    coordinador = models.CharField(max_length=255, blank=True, default='')

    # ── Identificación. Lo marcado ← lo precarga el folio, pero es editable ──
    servicio    = models.CharField(max_length=20, blank=True, default='')   # ← tipo_servicio
    cliente     = models.CharField(max_length=255, blank=True, default='')  # ←
    recoleccion = models.CharField(max_length=10, choices=RECOLECCION_CHOICES,
                                   blank=True, default='')
    origen      = models.CharField(max_length=100, blank=True, default='')  # ←
    destino     = models.CharField(max_length=100, blank=True, default='')  # ←
    operador    = models.CharField(max_length=255, blank=True, default='')  # ←

    cita           = models.DateTimeField(null=True, blank=True)
    salida_puerto  = models.DateTimeField(null=True, blank=True)
    inicio_pactado = models.DateTimeField(null=True, blank=True)  # ← ruta_inicio
    salida_real    = models.DateTimeField(null=True, blank=True)

    # ── Información del viaje ──
    unidad          = models.CharField(max_length=100, blank=True, default='')  # ←
    remolque_1      = models.CharField(max_length=255, blank=True, default='')  # ←
    remolque_2      = models.CharField(max_length=255, blank=True, default='')  # ←
    # Decimal y no entero: el odómetro marca décimas y el capturista las copia
    # tal cual. MinValueValidator conserva el "no negativo" que daba el
    # PositiveIntegerField anterior (migración 0068).
    km_inicial      = models.DecimalField(max_digits=10, decimal_places=2,
                                          null=True, blank=True,
                                          validators=[MinValueValidator(0)])
    km_final        = models.DecimalField(max_digits=10, decimal_places=2,
                                          null=True, blank=True,
                                          validators=[MinValueValidator(0)])
    llegada_cliente = models.DateTimeField(null=True, blank=True)
    descarga        = models.DateTimeField(null=True, blank=True)

    # ── En trayecto. Las 5 cargas de combustible viven en CargaCombustible ──
    litros_aceite    = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    precio_aceite    = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    reparacion       = models.BooleanField(null=True)
    reparacion_que   = models.CharField(max_length=255, blank=True, default='')
    reparacion_costo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    rescate          = models.BooleanField(null=True)
    rescate_unidad   = models.CharField(max_length=100, blank=True, default='')
    rescate_operador = models.CharField(max_length=255, blank=True, default='')

    # ── Regreso ──
    llegada_manzanillo = models.DateTimeField(null=True, blank=True)  # ← ruta_fin
    # Tres respuestas y no un Sí/No: la carga suelta no devuelve contenedor, así
    # que ahí no es "No", es "No aplica" (usuario, 2026-10-12). Lo pone
    # completar_regreso() en cada guardado; null = aún sin saber.
    MANIOBRA_VACIO_CHOICES = [
        ('si',        'Sí'),
        ('no',        'No'),
        ('no_aplica', 'No aplica'),
    ]
    maniobra_vacio     = models.CharField(max_length=10, choices=MANIOBRA_VACIO_CHOICES,
                                          null=True, blank=True)
    # Cita y patio van SEPARADOS aunque en el papel compartan renglón
    # (confirmado con el usuario, 2026-08-24).
    patio_entrega  = models.CharField(max_length=100, blank=True, default='')
    cita_vacio     = models.DateTimeField(null=True, blank=True)
    unidad_vacio   = models.CharField(max_length=100, blank=True, default='')
    operador_vacio = models.CharField(max_length=255, blank=True, default='')
    estadias       = models.BooleanField(null=True)
    estadias_horas = models.PositiveSmallIntegerField(null=True, blank=True)

    comentarios = models.TextField(blank=True, default='')

    # ── El rendimiento SÍ se guarda ──────────────────────────────────────
    # Es la excepción a la regla de no guardar calculados, y es a propósito: los
    # informes que vendrán después necesitan agregar rendimientos de muchos
    # viajes, y recalcularlos en cada consulta obligaría a arrastrar las cargas
    # de combustible de cada reporte (decisión del usuario, 2026-08-24).
    #
    # El riesgo asumido es el de siempre con un calculado guardado: si alguien
    # corrige el kilometraje, la cifra vieja se queda. Se acota recalculando en
    # CADA escritura —nadie escribe este campo a mano, es read_only en el
    # serializer— y el usuario planea cerrar el resto con permisos por rol.
    #
    # max_digits=6: hasta 9999.99 km/lt. Un camión real anda por 2-4.
    rendimiento = models.DecimalField(max_digits=6, decimal_places=2,
                                      null=True, blank=True, editable=False)
    # El que calcula el coordinador A MANO, sin ver el de arriba (que solo ven
    # staff y dirección): sirve para comparar su trabajo con el del sistema
    # (usuario, 2026-10-13). Nunca se recalcula.
    rendimiento_diesel = models.DecimalField(max_digits=6, decimal_places=2,
                                             null=True, blank=True,
                                             validators=[MinValueValidator(0)])
    # "¿Con cuánto diésel llegó?": texto libre y sin límite por ahora
    # (cliente, 2026-10-16).
    diesel_llegada = models.TextField(blank=True, default='')

    # SIN USO desde el 2026-09-29, cuando el reporte paso a mandar siempre sobre
    # gastos.gasto_diesel (ver volcar_diesel_al_gasto). Era la memoria que
    # distinguia "ese importe lo puse yo" de "lo capturo una persona". Se deja la
    # columna para no meter una migracion solo para borrarla.
    diesel_volcado = models.DecimalField(max_digits=10, decimal_places=2,
                                         null=True, blank=True)

    # Lo ULTIMO que este reporte escribio en gastos.reparaciones (Fase 5 de
    # PLAN_MODULO_FINANZAS.md, P60). Es la memoria que distinguia el diesel
    # antes del 2026-09-29, recuperada para reparaciones: Reparaciones sigue
    # editable en Gastos, asi que el reporte NO pisa lo capturado a mano, pero
    # si su propio volcado anterior (llenado por etapas).
    reparacion_volcado = models.DecimalField(max_digits=10, decimal_places=2,
                                             null=True, blank=True)

    creado_en      = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        managed  = True
        ordering = ['-id']

    def __str__(self):
        return f"Reporte de viaje {self.folio}"

    def save(self, *args, **kwargs):
        # Solo en el guardado completo: los save(update_fields=...) internos
        # (rendimiento, huecos del folio) no tocan el Regreso.
        if kwargs.get('update_fields') is None:
            self.completar_regreso()
        super().save(*args, **kwargs)

    def completar_regreso(self):
        """¿Maniobra de vacío?, patio y cita del Regreso, sacados de Vacíos.

        La respuesta se RECALCULA siempre: es un hecho de Vacíos, no algo que el
        coordinador decida. SÍ en cuanto el vacío del viaje tiene FECHA MANIOBRA,
        NO mientras no la tenga, NO APLICA en carga suelta (usuario, 2026-10-12).
        Patio y cita solo rellenan el hueco, como _completar_reportes_del_folio:
        lo que se haya escrito en el reporte manda.
        """
        if self.servicio == 'carga_suelta':
            self.maniobra_vacio = 'no_aplica'
            return
        maniobra = self.maniobra_del_folio()
        if maniobra is None:
            return  # folio sin maniobra: se contesta a mano
        vacios = list(maniobra.vacios.order_by('id'))
        # Full repartido: dos folios, un vacío por operador. Cada reporte mira el
        # suyo. ponytail: casa por nombre; si no casa ninguno, mira todos.
        mio = (self.operador or '').strip().upper()
        vacios = [v for v in vacios if (v.operador or '').strip().upper() == mio] or vacios
        self.maniobra_vacio = 'si' if any(v.fecha_maniobra for v in vacios) else 'no'
        if not self.patio_entrega:
            self.patio_entrega = next((v.patio for v in vacios if v.patio), '')[:100]
        if not self.cita_vacio:
            self.cita_vacio = next((v.cita for v in vacios if v.cita), None)

    # ── Los cálculos viven aquí, no en el serializer ─────────────────────
    # Así el recálculo al guardar y lo que se sirve por la API salen del MISMO
    # sitio: dos copias de esta división acabarían dando cifras distintas.
    def km_totales(self):
        if self.km_inicial is None or self.km_final is None:
            return None
        return self.km_final - self.km_inicial

    # ── Avance: cuánto del reporte está lleno, en % ─────────────────────────
    # Cada bloque del papel vale 25 y se reparte entre los campos que cuentan
    # (usuario, 2026-10-12). Lo que NO cuenta, a propósito:
    #   · Identificación: "Fecha" (aún sin uso definido), Folio y Servicio
    #     (llegan solos con el folio).
    #   · Información del viaje: Km totales (calculado). Las dos portas son UN
    #     campo: con una basta. En carga suelta con un tracto de Fraba que NO es
    #     trailer la porta cuenta como llena: esas unidades no llevan porta. Si
    #     la unidad no está en el catálogo no se sabe su tipo y sigue pendiente.
    #   · En trayecto: solo el diésel, que es lo que siempre se llena.
    #   · Regreso: solo la llegada a Manzanillo.
    # Vive aquí y no en el front: el contador de completos de la lista cuenta
    # TODOS los reportes filtrados, no la página, y tiene que usar la misma regla.
    def avance(self, tipos_tracto):
        """Lo lleno de cada bloque, de 0 a 25, en el orden del papel.
        `tipos_tracto`: {PLACAS: tipo} del catálogo de tractos."""
        def lleno(v):
            return v is not None and v != ''

        tipo = tipos_tracto.get(self.unidad.strip().upper())
        sin_porta = self.servicio == 'carga_suelta' and tipo is not None and tipo != 'trailer'
        bloques = [
            [self.coordinador, self.cliente, self.recoleccion, self.origen, self.destino,
             self.operador, self.cita, self.salida_puerto, self.inicio_pactado, self.salida_real],
            [self.unidad, True if sin_porta else (self.remolque_1 or self.remolque_2),
             self.km_inicial, self.km_final, self.llegada_cliente, self.descarga],
            [any(lleno(c.litros_diesel) for c in self.cargas.all()) or None],
            [self.llegada_manzanillo],
        ]
        return [25 * sum(map(lleno, campos)) / len(campos) for campos in bloques]

    @staticmethod
    def porcentaje(avance):
        # Redondeo a la mitad hacia arriba, como Math.round; round() de Python
        # redondea al par y 62.5 daría 62.
        return int(sum(avance) + 0.5)

    def calcular_rendimiento(self):
        """Kilómetros por litro de diésel del viaje entero. None si falta algo.

        Se suman los litros de las cinco cargas: el rendimiento es de todo el
        diésel cargado, no del de una parada. La urea no cuenta — no es
        combustible de tracción y el papel tampoco la mete en el cálculo.
        """
        km = self.km_totales()
        # .exclude() y no .all(): el ViewSet trae el reporte con prefetch_related
        # ('cargas'), y sobre un prefetch, .all() devuelve la CACHÉ — o sea las
        # cargas de antes de la escritura. Con eso, añadir un renglón dejaba el
        # rendimiento con el valor viejo, sin fallar. Cualquier método distinto
        # de .all() construye una consulta nueva y lee lo que hay ahora.
        litros = (self.cargas.exclude(litros_diesel__isnull=True)
                      .aggregate(total=models.Sum('litros_diesel'))['total']
                  or Decimal('0'))
        if km is None or not litros:
            return None
        return (Decimal(km) / litros).quantize(Decimal('0.01'),
                                               rounding=ROUND_HALF_UP)

    def maniobra_del_folio(self):
        """La maniobra de la que sale este reporte, o None.

        El folio puede estar en cualquiera de las dos columnas: un Full repartido
        gasta un folio por operador. Mismo criterio que la torre, que tambien se
        enlaza por el folio y no por placas ni fechas.
        """
        return Maniobra.objects.filter(
            models.Q(folio=self.folio) | models.Q(folio_2=self.folio)).first()

    def gasto_del_folio(self):
        """El gasto al que le toca el diesel de este reporte, o None."""
        maniobra = self.maniobra_del_folio()
        if maniobra is None:
            return None
        return Gasto.objects.filter(maniobra=maniobra).first()

    # Lo que el reporte manda a la maniobra: (campo del reporte, de la maniobra).
    RUTA_DEL_REPORTE = (('salida_real', 'ruta_inicio'), ('llegada_manzanillo', 'ruta_fin'))

    def ruta_de_los_reportes(self, maniobra):
        """(ruta_inicio, ruta_fin) que le tocan a la maniobra segun sus reportes:
        la salida mas temprana y la llegada mas tardia (un Full repartido tiene
        dos). Este reporte cuenta con lo que tiene en memoria."""
        folios = {(f or '').strip() for f in (maniobra.folio, maniobra.folio_2)} - {''}
        reportes = [r for r in ReporteViaje.objects.filter(folio__in=folios) if r.pk != self.pk] + [self]
        salida = []
        for (campo, _), elegir in zip(self.RUTA_DEL_REPORTE, (min, max)):
            valores = [getattr(r, campo) for r in reportes if getattr(r, campo) is not None]
            salida.append(elegir(valores) if valores else None)
        return salida

    def volcar_ruta_a_la_maniobra(self, usuario='', previos=None):
        """Copia FECHA Y HORA REAL DE SALIDA a RUTA INICIO y FECHA Y HORA DE
        LLEGADA A MANZANILLO a RUTA FIN de la maniobra. Devuelve si escribio.

        El capturista anota en Maniobras el dia de salida sin saber la hora, asi
        que RUTA INICIO queda a las 00:00 —que es "todavia no se sabe"—. Dias
        despues el coordinador escribe en su reporte lo que paso de verdad. Sin
        este volcado las fechas se quedan distintas para siempre.

        Pisa SIEMPRE y entero, dia incluido (usuario, 2026-09-03 y 2026-11-25):
        el reporte es lo que paso de verdad y manda sobre lo que hubiera en
        Maniobras. `ruta_inicio` alimenta la Torre de Control, asi que si la
        salida real cae en otro dia, la maniobra se mueve de dia tambien alli.

        Borrar el dato en el reporte lo borra en la maniobra, pero SOLO si la
        maniobra seguia con el valor que puso el reporte (`previos`: los valores
        del reporte antes de esta escritura). Asi no se pierde una fecha que el
        capturista puso a mano antes de que hubiera reporte.

        Un Full repartido tiene DOS reportes y una sola columna de cada: RUTA
        INICIO es la salida MAS TEMPRANA y RUTA FIN la llegada MAS TARDIA (cuando
        arranca el primer tracto y cuando llega el ultimo). Antes mandaba el
        ultimo que se guardara, y la maniobra cambiaba segun el orden de captura.
        """
        maniobra = self.maniobra_del_folio()
        if maniobra is None:
            return False
        cambios = []
        for (del_reporte, de_maniobra), nuevo in zip(self.RUTA_DEL_REPORTE, self.ruta_de_los_reportes(maniobra)):
            actual = getattr(maniobra, de_maniobra)
            if nuevo is None:
                anterior = (previos or {}).get(del_reporte)
                # Solo se borra lo que el propio reporte habia puesto. La columna
                # de la maniobra es naive (UTC): se compara como instante.
                if anterior is None or actual is None or not _mismo_instante(actual, anterior):
                    continue
            elif actual is not None and _mismo_instante(actual, nuevo):
                continue
            setattr(maniobra, de_maniobra, nuevo)
            cambios.append(de_maniobra)
        if not cambios:
            return False
        if usuario:
            maniobra.updated_by = usuario
        # update_fields con updated_at dentro: es auto_now, asi que se refresca y
        # el sondeo de Maniobras (CambiosMixin) repinta la fila sola en las demas
        # pantallas abiertas. Sin el campo en la lista, no se escribiria.
        maniobra.save(update_fields=[*cambios, 'updated_by', 'updated_at'])
        return True

    def diesel_descuadrado(self):
        """(total del reporte, importe en Gastos, si coinciden).

        `coinciden` es None cuando no hay nada que comparar —el reporte aun no
        tiene precios, no hay gasto, o el gasto no tiene diesel capturado—, y en
        ese caso la pantalla no avisa de nada: no hay dos cifras que discrepen.
        """
        total = self.total_diesel()
        gasto = self.gasto_del_folio()
        actual = gasto.gasto_diesel if gasto else None
        if total is None or actual is None:
            return total, actual, None
        return total, actual, actual == total

    def total_diesel(self):
        """Lo que costo el diesel del viaje: suma de litros x precio de las cinco
        cargas. None si ninguna tiene los dos datos — no es lo mismo que cero.

        Cuenta solo el diesel. La urea tiene su propio total en el papel y no es
        combustible de traccion.
        """
        total = Decimal('0')
        for carga in self.cargas.exclude(litros_diesel__isnull=True).exclude(
                precio_litro__isnull=True):
            total += carga.litros_diesel * carga.precio_litro
        if not total:
            return None
        return total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    def volcar_diesel_al_gasto(self, usuario=''):
        """Escribe el costo del diesel en el gasto del folio. Devuelve si escribio.

        El reporte SIEMPRE manda (usuario, 2026-09-29). La columna Diesel de
        Gastos es de solo lectura (GastoSerializer) y este volcado es la unica
        via para llenarla: se acaba el trabajo doble y el descuadre entre las dos
        cifras. Sustituye a la regla del 2026-08-27, que no pisaba lo capturado a
        mano: con la columna bloqueada, un importe manual se quedaria fijo para
        siempre sin nadie que pudiera corregirlo.

        Si no hay gasto no se crea ninguno: los folios antiguos son manuales y los
        viajes de terceros no llevan gasto. El reporte se guarda igual.
        """
        total = self.total_diesel()
        if total is None:
            return False
        gasto = self.gasto_del_folio()
        if gasto is None or gasto.gasto_diesel == total:
            return False
        gasto.gasto_diesel = total
        if usuario:
            gasto.updated_by = usuario
        # save() completo y no update(): gastos_totales se recalcula en
        # Gasto.save(), asi que un UPDATE directo dejaria el total desfasado.
        gasto.save()
        return True

    # ── Reparaciones: la regla vieja del diesel (P60, usuario 2026-09-30) ──
    def reparacion_descuadrada(self):
        """(costo del reporte, importe en Gastos, si coinciden). `coinciden` es
        None si falta una de las dos cifras: no hay nada que comparar."""
        costo = self.reparacion_costo
        gasto = self.gasto_del_folio()
        actual = gasto.reparaciones if gasto else None
        if costo is None or actual is None:
            return costo, actual, None
        return costo, actual, actual == costo

    def _recordar_reparacion(self, costo):
        if self.reparacion_volcado != costo:
            self.reparacion_volcado = costo
            self.save(update_fields=['reparacion_volcado', 'actualizado_en'])

    def volcar_reparacion_al_gasto(self, usuario=''):
        """Pasa el costo de la reparacion al gasto del folio. Devuelve si escribio.

        NO pisa lo que capturo una persona: si Reparaciones de Gastos tiene un
        importe que no puso este reporte, se queda como esta y la tabla de
        reportes avisa del descuadre (reparacion_descuadrada). Lo que SI pisa es
        su propio volcado anterior, para que corregir el costo en el reporte
        llegue a Gastos. La diferencia la guarda `reparacion_volcado`.
        """
        costo = self.reparacion_costo
        if costo is None:
            return False
        gasto = self.gasto_del_folio()
        if gasto is None:
            return False
        actual = gasto.reparaciones
        if actual == costo:
            # Nada que escribir, pero si que recordar: si alguien lo cuadro a
            # mano y no se anotara, este reporte ya no podria volver a volcar.
            self._recordar_reparacion(costo)
            return False
        if actual is not None and actual != self.reparacion_volcado:
            return False  # lo puso una persona: no se toca
        gasto.reparaciones = costo
        if usuario:
            gasto.updated_by = usuario
        # save() completo: gastos_totales se recalcula en Gasto.save().
        gasto.save()
        self._recordar_reparacion(costo)
        return True

    def refrescar_rendimiento(self):
        """Recalcula y guarda. Va DESPUÉS de escribir las cargas: en un alta las
        filas hijas todavía no existen cuando se guarda el reporte."""
        nuevo = self.calcular_rendimiento()
        if nuevo != self.rendimiento:
            self.rendimiento = nuevo
            self.save(update_fields=['rendimiento', 'actualizado_en'])


# Los renglones que caben en la plantilla del Excel: fila 12 = orden 1, y la 17
# ya es el aceite. NO es el máximo de cargas de un reporte — en pantalla se
# pueden añadir las que hagan falta y todas cuentan para el total del diésel y
# el rendimiento; simplemente, de la sexta en adelante no salen impresas.
CARGAS_EN_EL_PAPEL = 5


class CargaCombustible(models.Model):
    """Un renglón del bloque EN TRAYECTO: el diésel y la urea de una parada.

    Tabla hija y no 20 columnas `litros_diesel_1..5` dentro de ReporteViaje: son
    5 "de momento" (usuario, 2026-08-24), y operador_2 / remolque_3 / remolque_4
    ya enseñaron adónde lleva numerar columnas. Un sexto renglón aquí es una fila
    — y desde el 2026-08-25 se pueden añadir desde la pantalla, sin tope.

    `total_urea` se captura, no se calcula: el papel trae PRECIO X LITRO solo
    para el diésel, así que el total de la urea no es derivable de lo que hay.
    """
    reporte = models.ForeignKey(ReporteViaje, on_delete=models.CASCADE,
                                related_name='cargas')
    orden   = models.PositiveSmallIntegerField()

    # 10 decimales: "sin límite" en la práctica (usuario, 2026-10-02). Los totales
    # se siguen redondeando a centavos al calcularse, no al capturarse.
    litros_diesel = models.DecimalField(max_digits=20, decimal_places=10, null=True, blank=True)
    precio_litro  = models.DecimalField(max_digits=20, decimal_places=10, null=True, blank=True)
    litros_urea   = models.DecimalField(max_digits=20, decimal_places=10, null=True, blank=True)
    total_urea    = models.DecimalField(max_digits=20, decimal_places=10, null=True, blank=True)

    class Meta:
        managed  = True
        ordering = ['orden']
        constraints = [
            models.UniqueConstraint(fields=['reporte', 'orden'],
                                    name='uniq_carga_reporte_orden'),
            # Sin tope superior (decidido con el usuario el 2026-08-25): la
            # pantalla ya deja añadir renglones, así que un orden alto no puede
            # quedarse invisible. Se conserva el mínimo: un orden 0 o negativo
            # no es un renglón, y `ordering` lo colaría delante del primero.
            models.CheckConstraint(
                condition=models.Q(orden__gte=1),
                name='carga_orden_en_rango',
            ),
        ]

    def __str__(self):
        return f"{self.reporte.folio} · carga {self.orden}"



class Mantenimiento(models.Model):
    """Un mantenimiento hecho a una unidad propia O a un remolque (pagina
    Mantenimiento, usuario 2026-11-25).

    Unidad y remolque se guardan por PLACAS en texto, como Maniobra.unidad y
    Maniobra.remolque: `tractos` y `remolques` son managed=False y no existen en
    la base de test, asi que una FK romperia la creacion de esta tabla ahi. El
    serializer valida que las placas existan en el catalogo y que venga solo
    uno de los dos (el otro queda en '').
    """
    unidad            = models.CharField(max_length=100, blank=True, default='')
    remolque          = models.CharField(max_length=255, blank=True, default='')
    # Solo el preventivo reinicia la cuenta de kilometros; cambiar una pieza, no
    # (mantenimiento_preventivo.py). Lo registrado antes de la 0101 cuenta como
    # preventivo. db_default: el backend viejo inserta sin la columna.
    preventivo        = models.BooleanField(default=True, db_default=True)
    que_cambio        = models.TextField()
    fecha             = models.DateField()
    # Muchos decimales, mismo criterio que CargaCombustible (usuario, 2026-11-25).
    kilometraje       = models.DecimalField(max_digits=20, decimal_places=10,
                                            validators=[MinValueValidator(0)])
    descripcion_pieza = models.TextField()
    # Lo que se uso del inventario (usuario, 2026-12-23), como las compras:
    # [{"pieza": "Filtro", "cantidad": 2}, ...]. null en lo de antes de la 0103.
    piezas            = models.JSONField(null=True, blank=True)
    creado_en         = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed  = True
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f"{self.unidad or self.remolque} · {self.fecha}"


class GastoMantenimiento(models.Model):
    """Lo que costo un mantenimiento (Viajes > Gastos > Gastos mantenimiento,
    usuario 2026-11-25). Unidad O remolque, igual que Mantenimiento.

    Stock (usuario, 2026-12-18): piezas compradas para el inventario; sin
    unidad ni remolque y con `piezas` en vez de `descripcion`. Lo valida el
    serializer."""
    METODOS_PAGO = [('efectivo', 'Efectivo'), ('tdc', 'TDC'), ('tdd', 'TDD'),
                    ('transferencia', 'Transferencia')]
    TIPOS = [('reparacion', 'Reparación'), ('stock', 'Stock')]

    # db_default: el backend viejo inserta sin la columna mientras se despliega.
    tipo        = models.CharField(max_length=10, choices=TIPOS, default='reparacion',
                                   db_default='reparacion')
    unidad      = models.CharField(max_length=100, blank=True, default='')
    remolque    = models.CharField(max_length=255, blank=True, default='')
    descripcion = models.TextField(blank=True)
    # [{"pieza": "Filtro", "cantidad": 4}, ...]. null en lo de antes de la 0102.
    # ponytail: JSON; pasar a una tabla de piezas si hacen falta codigos o minimos.
    piezas      = models.JSONField(null=True, blank=True)
    # Texto libre y opcionales (usuario, 2026-11-25).
    proveedor   = models.CharField(max_length=255, blank=True, default='')
    no_factura  = models.CharField(max_length=100, blank=True, default='')
    monto       = models.DecimalField(max_digits=12, decimal_places=2,
                                      validators=[MinValueValidator(0)])
    metodo_pago = models.CharField(max_length=20, choices=METODOS_PAGO)
    fecha       = models.DateField()
    creado_en   = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed  = True
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f"{self.unidad or self.remolque or 'Stock'} · {self.monto}"


class AjusteInventario(models.Model):
    """Correccion a mano del inventario de piezas (usuario, 2026-12-23): la
    diferencia entre lo contado y lo que decia el sistema. Solo se anade: ni la
    API ni el rol estandar de la base editan o borran. Ver inventario.py."""
    pieza     = models.CharField(max_length=255)
    cantidad  = models.IntegerField()   # + entra, - sale
    motivo    = models.CharField(max_length=255)
    usuario   = models.CharField(max_length=150)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed  = True
        ordering = ['-id']

    def __str__(self):
        return f"{self.pieza} · {self.cantidad:+d}"


class CasetaTag(models.Model):
    """Una caseta pagada con TAG, tal cual viene en el CSV del proveedor
    (Viajes > Gastos > Gastos TAG, usuario 2026-11-26). La pagina es solo el
    registro: lo que cuesta cada viaje lo vuelca casetas_tag.ligar() en
    Gasto.gasto_tag de su maniobra.

    `unidad` son las PLACAS (el No. Economico del CSV), como Maniobra.unidad.
    `maniobra`/`folio`: el viaje al que se ligo la caseta, o vacios si no cae en
    ninguno; las sin ligar tambien cuentan en los dashboards.
    """
    tag        = models.CharField(max_length=40, blank=True, default='')
    unidad     = models.CharField(max_length=100, db_index=True)
    fecha_hora = models.DateTimeField(db_index=True)
    caseta     = models.CharField(max_length=100)
    carril     = models.CharField(max_length=100, blank=True, default='')
    # En positivo (el CSV lo trae como cargo: -$511.00).
    importe    = models.DecimalField(max_digits=10, decimal_places=2,
                                     validators=[MinValueValidator(0)])
    # Folio del proveedor. NO es unico: lo reusa entre unidades y casetas, y a
    # veces viene en '0'. El cobro lo identifica casetatag_cobro_unico.
    consecar   = models.CharField(max_length=30, blank=True, default='')
    # db_constraint=False: `maniobras` es managed=False y no existe en la base de
    # test (mismo caso que TorreFolio.tracto).
    maniobra   = models.ForeignKey(Maniobra, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name='casetas_tag', db_constraint=False)
    folio      = models.CharField(max_length=100, blank=True, default='')
    creado_en  = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed  = True
        ordering = ['-fecha_hora', '-id']
        constraints = [
            # El UNIQUE lo pone la base: dos cargas simultaneas no cuelan el mismo cobro.
            models.UniqueConstraint(fields=['tag', 'fecha_hora', 'caseta', 'importe', 'consecar'],
                                    name='casetatag_cobro_unico'),
        ]

    def __str__(self):
        return f"{self.unidad} · {self.caseta} · {self.fecha_hora}"


class Bitacora(models.Model):
    """La BITÁCORA (usuario, 2026-12-07): cada alta, cambio y baja de cualquier
    tabla. La escribe SOLO el trigger de PostgreSQL (ver api/bitacora.py); otro
    trigger impide editarla o borrarla. `antes`/`despues` son la fila entera,
    sin columnas secretas ni binarias."""
    fecha    = models.DateTimeField(db_index=True)
    usuario  = models.CharField(max_length=150)
    tabla    = models.CharField(max_length=63)
    accion   = models.CharField(max_length=6)  # INSERT, UPDATE o DELETE
    registro = models.CharField(max_length=64, blank=True, default='')
    antes    = models.JSONField(null=True, blank=True)
    despues  = models.JSONField(null=True, blank=True)

    class Meta:
        managed = True
        ordering = ['-id']
        indexes = [models.Index(fields=['tabla', 'registro'])]
