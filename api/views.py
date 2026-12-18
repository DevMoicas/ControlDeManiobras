import base64
import re
from decimal import Decimal
from zoneinfo import ZoneInfo
import django_filters
from rest_framework import viewsets, mixins
from .models import TorreFolio, Tracto, Remolque, Chofer, Maniobra, Gasto, Vacio, Empleado, Patio, Cliente, ClientePrincipal, Origen, Destino, FotoRegistro, MovimientoLocal, Transportista, Cargo, UnidadTercero, OperadorTercero, DispositivoConfianza, DIAS_CONFIANZA, Folio, CostoExtra, Pendiente, LETRAS_CICLO, BATCH_SIZE, FORMATO_CODIGO, START_NUMERO, TorreControl, ReporteViaje, CARGAS_EN_EL_PAPEL, NominaEmpleado, SueldoHistorial, VacacionDia, Factura, GastoMantenimiento, Mantenimiento
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.authentication import JWTAuthentication
from .Serializers import ReporteViajeSerializer, TorreFolioSerializer, TractoSerializer, RemolqueSerializer, ChoferSerializer, ManiobraSerializer, GastoSerializer, VacioSerializer, EmpleadoSerializer, PatioSerializer, ClienteSerializer, ClientePrincipalSerializer, OrigenSerializer, DestinoSerializer, MovimientoLocalSerializer, TransportistaSerializer, CargoSerializer, UnidadTerceroSerializer, OperadorTerceroSerializer, FolioSerializer, CostoExtraSerializer, PendienteSerializer, TorreControlSerializer, GastoMantenimientoSerializer, MantenimientoSerializer
from rest_framework.throttling import UserRateThrottle, AnonRateThrottle
from .throttling import SondeoThrottle
from rest_framework_simplejwt.views import TokenObtainPairView
from .Serializers import (CustomTokenObtainPairSerializer, DispositivoConfianzaSerializer,
                          NominaEmpleadoSerializer, VacacionDiaSerializer)
from . import confianza
from .db_context import get_db_alias
from .dashboards import choferes_fraba, clave_ruta
from .facturacion import (PaginaDeCien, admin_de_sistemas, cuentas_por_cobrar, puede_finanzas,
                          sincronizar_facturas, ve_rendimiento)
from rest_framework.filters import OrderingFilter, SearchFilter
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
import logging
import io
from datetime import date, datetime, timedelta, timezone as dt_timezone
from collections import defaultdict
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.db.models import Case, CharField, Count, F, IntegerField, Max, Q, Value, When
from django.db.models.functions import Concat, Greatest, Substr
from django.http import FileResponse, HttpResponse
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.page import PageMargins
from openpyxl.worksheet.properties import PageSetupProperties
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.drawing.image import Image as XLImage
from PIL import Image
from rest_framework.views import APIView

logger = logging.getLogger(__name__)


# ── Documentos de viaje ──────────────────────────────────────────────────────
_TEMPLATE_PATH = (
    settings.BASE_DIR / 'api' / 'documentos' / 'templates' / 'CTA_PTE_FORMATO.xlsx'
)
_TEMPLATE_PATH_TERCEROS = (
    settings.BASE_DIR / 'api' / 'documentos' / 'templates' / 'FORMATO_CTA_PTE_TERCEROS.xlsx'
)
# NOTA: el template ya trae su logo. openpyxl SOLO conserva las imágenes al guardar
# si Pillow está instalado — por eso Pillow es dependencia obligatoria aquí.

_MESES_ES = {
    1:  'ENERO',
    2:  'FEBRERO',
    3:  'MARZO',
    4:  'ABRIL',
    5:  'MAYO',
    6:  'JUNIO',
    7:  'JULIO',
    8:  'AGOSTO',
    9:  'SEPTIEMBRE',
    10: 'OCTUBRE',
    11: 'NOVIEMBRE',
    12: 'DICIEMBRE',
}

# ponytail: el binario varía por SO/PATH — se prueban en orden hasta encontrar uno.
# libreoffice/soffice cubren Linux y Windows-con-PATH; la ruta completa cubre la
# instalación estándar de Windows cuando no está en el PATH. Si en prod (Linux) el
# binario tiene otra ruta, agregarla aquí.
_LIBREOFFICE_BINS = [
    'libreoffice',
    'soffice',
    r'C:\Program Files\LibreOffice\program\soffice.exe',
]


def _mayus(valor):
    """Todo lo que se escribe al Excel va en MAYÚSCULAS. Números/None se dejan igual."""
    return valor.upper() if isinstance(valor, str) else valor


_CHARS_FORMULA = ('=', '+', '-', '@')


def _sin_formula(valor):
    """Anti-inyección de fórmulas en Excel (CWE-1236): si un texto empieza por
    = + - o @, Excel/LibreOffice lo interpretaría como fórmula. Se antepone una
    comilla (') para forzar que sea texto. Es no-op en números/None y en textos
    que no empiezan por esos caracteres, así que un documento con datos legítimos
    queda idéntico; solo cambia el input malicioso."""
    if isinstance(valor, str) and valor[:1] in _CHARS_FORMULA:
        return "'" + valor
    return valor


def _xlsx_a_pdf(xlsx_path: str, output_dir: str) -> str:
    """
    Convierte un archivo .xlsx a PDF usando LibreOffice headless.
    Devuelve la ruta al PDF generado.
    Lanza Exception si LibreOffice retorna error.
    """
    env = os.environ.copy()
    env['HOME'] = output_dir   # LibreOffice necesita HOME para su perfil temporal

    # Perfil de LibreOffice FIJO, uno por hilo: crearlo de cero era el 70 % de
    # cada PDF (medido 2026-11-03: 7.1 s con perfil nuevo, 2.0 s reutilizado).
    # Uno por pid+hilo y no uno global: dos soffice con el mismo perfil a la vez
    # chocan, y un hilo de gunicorn atiende una petición cada vez.
    perfil = Path(tempfile.gettempdir()) / f'lo-perfil-{os.getpid()}-{threading.get_ident()}'

    result = None
    for binario in _LIBREOFFICE_BINS:
        try:
            result = subprocess.run(
                [
                    binario,
                    f'-env:UserInstallation={perfil.as_uri()}',
                    '--headless',
                    '--norestore',
                    '--convert-to', 'pdf',
                    '--outdir', output_dir,
                    xlsx_path,
                ],
                capture_output=True,
                timeout=60,
                env=env,
            )
            break
        except FileNotFoundError:
            continue
        except subprocess.TimeoutExpired:
            # Un soffice cortado a medias puede dejar el perfil inservible y
            # tumbar todos los PDF siguientes de este hilo: se tira y se rehace.
            shutil.rmtree(perfil, ignore_errors=True)
            raise

    if result is None:
        raise Exception(
            "LibreOffice no está instalado en el servidor (se buscó: "
            f"{', '.join(_LIBREOFFICE_BINS)})."
        )

    if result.returncode != 0:
        shutil.rmtree(perfil, ignore_errors=True)  # mismo motivo que arriba
        raise Exception(
            f"LibreOffice falló (código {result.returncode}): "
            f"{result.stderr.decode('utf-8', errors='replace')}"
        )

    pdf_name = os.path.splitext(os.path.basename(xlsx_path))[0] + '.pdf'
    pdf_path = os.path.join(output_dir, pdf_name)

    if not os.path.exists(pdf_path):
        shutil.rmtree(perfil, ignore_errors=True)  # mismo motivo que arriba
        raise Exception("LibreOffice no generó el archivo PDF esperado.")

    return pdf_path


_XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _responder_documento(wb, tmp_dir: str, basename: str, formato: str):
    """
    Guarda el workbook y devuelve un HttpResponse.
    formato == 'excel' → devuelve el .xlsx directo (sin convertir).
    cualquier otro valor → convierte a PDF con LibreOffice y lo devuelve.
    """
    xlsx_tmp = os.path.join(tmp_dir, f'{basename}.xlsx')
    wb.save(xlsx_tmp)

    if formato == 'excel':
        with open(xlsx_tmp, 'rb') as f:
            data = f.read()
        resp = HttpResponse(data, content_type=_XLSX_MIME)
        resp['Content-Disposition'] = f'attachment; filename="{basename}.xlsx"'
        return resp

    pdf_path = _xlsx_a_pdf(xlsx_tmp, tmp_dir)
    with open(pdf_path, 'rb') as f:
        pdf_bytes = f.read()
    resp = HttpResponse(pdf_bytes, content_type='application/pdf')
    resp['Content-Disposition'] = f'attachment; filename="{basename}.pdf"'
    return resp


def _concat_placas_remolques(placas: str, remolque_1: str, remolque_2: str) -> str:
    """
    Construye la cadena concatenada de placas y remolques.
    Formato:
      - Sin remolques:    "ABC-123"
      - Un remolque:      "ABC-123 / DEF-456"
      - Dos remolques:    "ABC-123 / DEF-456, GHI-789"
    """
    remolques = [r.strip() for r in [remolque_1, remolque_2] if r and r.strip()]
    if remolques:
        return f"{placas.strip()} / {', '.join(remolques)}"
    return placas.strip()


def _dividir_por_guion(segmento: str) -> tuple[str, str]:
    """
    Divide un segmento de texto en (parte_1, parte_2) usando '-' como separador.
    Si no hay '-', parte_2 queda vacía.
    Ej: "40 - 20" -> ("40", "20")   |   "40" -> ("40", "")
    """
    if '-' in segmento:
        izquierda, derecha = segmento.split('-', 1)
        return izquierda.strip(), derecha.strip()
    return segmento.strip(), ''


def _parsear_tipo(tipo_raw: str) -> tuple[str, str, str, str]:
    """
    Parsea el campo 'tipo' de Maniobra. El frontend garantiza el formato
    'IZQUIERDA / DERECHA' para registros nuevos (la diagonal es obligatoria
    y no editable en ManiobrasPage). Cada lado puede además tener un '-'
    interno para representar dos valores (ej. viajes full con dos tipos
    de contenedor distintos, o carga suelta con dos tipos de bulto).

    Ejemplos:
      "40 / HC"                      -> ("40", "",   "HC", "")
      "40 - 20 / HC - DC"            -> ("40", "20", "HC", "DC")
      "7 / PALLETS"                  -> ("7",  "",   "PALLETS", "")
      "9 - 14 / PALLETS - CARTONES"  -> ("9",  "14", "PALLETS", "CARTONES")
      "" o cualquier texto sin '/'   -> ("", "", "", "")  (registro viejo sin
                                          migrar: se trata como vacío, no error)

    Devuelve (numero_1, numero_2, letra_1, letra_2).
    """
    if not tipo_raw or '/' not in tipo_raw:
        return '', '', '', ''
    parte_izquierda, parte_derecha = tipo_raw.split('/', 1)
    numero_1, numero_2 = _dividir_por_guion(parte_izquierda)
    letra_1, letra_2   = _dividir_por_guion(parte_derecha)
    return numero_1, numero_2, letra_1, letra_2


def _es_carga_suelta(contenedor: str) -> bool:
    """
    True si la columna Contenedor de la maniobra contiene la palabra
    'CARGA SUELTA' (comparación tipo 'contains', no exige coincidencia exacta).
    """
    return 'CARGA SUELTA' in (contenedor or '').upper()


def _sumar_peso(peso_raw):
    """
    El campo peso puede traer dos cantidades separadas por '-' o '/', con o sin
    espacios (ej. "23412 - 22000", "8376/12117", "8376 / 12117"; carga suelta o
    full con dos pesos). Devuelve la suma numérica de las partes. Un solo valor
    se devuelve como número; si nada es numérico devuelve '' (celda en blanco,
    sin error).

    Los separadores de millares que escribe el capturista —coma "1,332" y
    apóstrofo "1'332"— se quitan antes de convertir. Sin esto, float() fallaba y
    el documento salía con el peso EN BLANCO, en silencio y sin error.

    ponytail: la coma se trata siempre como millares, nunca como decimal. Es lo
    que usa el capturista en kilos ("1,332" son 1332 kg). Si algún día hiciera
    falta la coma decimal, el sitio es este.
    """
    partes = [p.strip() for p in re.split(r'[-/]', str(peso_raw)) if p.strip()]
    total = 0.0
    encontrado = False
    for p in partes:
        try:
            total += float(p.replace(',', '').replace("'", ''))
            encontrado = True
        except (ValueError, TypeError):
            continue
    return total if encontrado else ''


def _validar_operador_vigente(nombre_operador):
    """
    Verifica que el operador (por nombre) no tenga licencia vencida.
    Devuelve (es_valido: bool, mensaje_error: str | None).
    Si el nombre no coincide con ningún chofer registrado, se permite
    (solo se bloquea si SÍ se encuentra el chofer Y su licencia está vencida).
    """
    if not nombre_operador:
        return True, None

    chofer = Chofer.objects.filter(nombre=nombre_operador).first()
    if not chofer:
        return True, None

    if chofer.fecha_vencimiento_licencia and chofer.fecha_vencimiento_licencia < date.today():
        return False, (
            f"No se puede asignar a {nombre_operador}: "
            f"su licencia venció el {chofer.fecha_vencimiento_licencia.strftime('%d/%m/%Y')}."
        )

    return True, None


def _generar_pdf_cta_port(request_data, template_path, nombre_archivo_pdf: str, formato: str = 'pdf'):
    """
    Lógica compartida para generar el PDF de la hoja 'CTA PORT FRABA CONTAINER'.
    La usan tanto DocumentoCtaPortView (Fraba Container) como
    DocumentoCtaPortTercerosView (Terceros) — ambos templates comparten
    EXACTAMENTE el mismo mapeo de celdas para esta hoja, solo cambia el
    archivo de template de origen y el nombre del PDF de salida.

    Devuelve:
      - HttpResponse con el PDF en caso de éxito.
      - rest_framework Response con status de error en caso de fallo.
    """
    # ── Leer datos del body (en MAYÚSCULAS para el Excel) ──────────────────
    folio       = request_data.get('folio', '').strip().upper()
    ccp         = request_data.get('ccp', '').strip().upper()
    origen      = request_data.get('origen', '').strip().upper()
    destino     = request_data.get('destino', '').strip().upper()

    # Datos del cliente
    cliente_nombre    = request_data.get('cliente_nombre', '').strip().upper()
    cliente_domicilio = request_data.get('cliente_domicilio', '').strip().upper()
    cliente_colonia   = request_data.get('cliente_colonia', '').strip().upper()
    cliente_ciudad    = request_data.get('cliente_ciudad', '').strip().upper()

    # Datos de la carga (auto-llenados desde maniobra via folio)
    tipo       = request_data.get('tipo', '').strip().upper()
    peso_raw   = request_data.get('peso', '')
    contenedor = request_data.get('contenedor', '').strip().upper()
    pedimento  = request_data.get('pedimento', '').strip().upper()
    referencia = request_data.get('referencia', '').strip().upper()

    # Datos de texto libre
    descripcion = request_data.get('descripcion', '').strip().upper()
    clave_sat   = request_data.get('clave_sat', '').strip().upper()

    # Fecha de expedición (manual, solo FRABA container; dd/MM/yyyy)
    fecha_expedicion = request_data.get('fecha_expedicion', '').strip()

    # Conductor y placas
    operador   = request_data.get('operador', '').strip().upper()
    placas     = request_data.get('placas', '').strip().upper()
    remolque_1 = request_data.get('remolque_1', '').strip().upper()
    remolque_2 = request_data.get('remolque_2', '').strip().upper()

    # Anti-inyección de fórmulas (CWE-1236) en los textos que van a celdas.
    # Se excluyen tipo/peso/fecha_expedicion: se parsean como número o tokens.
    (folio, ccp, origen, destino, cliente_nombre, cliente_domicilio,
     cliente_colonia, cliente_ciudad, contenedor, pedimento, referencia,
     descripcion, clave_sat, operador, placas, remolque_1, remolque_2) = map(
        _sin_formula,
        (folio, ccp, origen, destino, cliente_nombre, cliente_domicilio,
         cliente_colonia, cliente_ciudad, contenedor, pedimento, referencia,
         descripcion, clave_sat, operador, placas, remolque_1, remolque_2))

    # ── Validación mínima ──────────────────────────────────────────────────
    if not folio:
        return Response({'detail': 'El campo folio (Remisión) es requerido.'}, status=400)

    # ── Cálculos derivados ─────────────────────────────────────────────────
    remision_valor = f"{folio} / {ccp}" if ccp else folio

    # El tipo de servicio lo dictamina el botón "Tipo de Servicio" de la maniobra.
    # Los registros anteriores a ese campo llegan sin él: ahí se conserva la
    # heurística vieja (>12 caracteres = full, texto "CARGA SUELTA") para que sus
    # documentos salgan exactamente igual que antes del cambio.
    tipo_servicio = (request_data.get('tipo_servicio') or '').strip().lower()
    if tipo_servicio:
        es_carga_suelta = tipo_servicio == 'carga_suelta'
        es_full         = tipo_servicio == 'full'
    else:
        es_carga_suelta = _es_carga_suelta(contenedor)
        es_full         = len(contenedor) > 12
    numero_1, numero_2, letra_1, letra_2 = _parsear_tipo(tipo)

    # El conteo mira lo que se va a IMPRIMIR, no la etiqueta del servicio: los
    # campos de la carga son editables en el modal y un Full puede salir con un
    # solo contenedor (el otro viaja con otro operador). Si el tipo llega con un
    # solo par, es 1 CONTENEDOR — nunca "1 CONTENEDORES".
    # Acotado a quien manda tipo_servicio explícito: los registros anteriores a
    # ese campo entran en es_full por la heurística del contenedor largo y su
    # `tipo` puede traer un solo par, así que se les conserva el 2 de siempre.
    lleva_dos = es_full and (not tipo_servicio or numero_2 or letra_2)
    cantidad_label  = 2 if lleva_dos else 1
    tipo_label      = 'CONTENEDORES' if cantidad_label > 1 else 'CONTENEDOR'

    clave_sat_celda = f"CLAVE SAT:{clave_sat}" if clave_sat else ''

    peso_valor = _sumar_peso(peso_raw)

    concat_placas = _concat_placas_remolques(placas, remolque_1, remolque_2)

    # ── Abrir template y trabajar en directorio temporal ──────────────────
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            wb = load_workbook(str(template_path))
            ws = wb['CTA PORT FRABA CONTAINER']

            # Remisión: J2 (celda superior del rango fusionado J2:J3)
            ws['J2'] = remision_valor

            # Fecha de expedición del documento: día numérico / mes en español / año
            _hoy = date.today()
            ws['H5'] = _hoy.day
            ws['I5'] = _MESES_ES[_hoy.month]
            ws['J5'] = _hoy.year

            # Origen y Destino
            ws['B6'] = origen
            ws['G6'] = destino

            # Datos del cliente
            ws['G7']  = cliente_nombre
            ws['G8']  = cliente_domicilio
            ws['G9']  = cliente_colonia
            ws['G10'] = cliente_ciudad

            # Tabla de bultos — full/sencillo vs. carga suelta
            if es_carga_suelta:
                # No se escribe cantidad (A17) ni "CONTENEDOR/CONTENEDORES" (B17):
                # esas celdas se reutilizan para la primera pareja número/letra.
                ws['A17'] = numero_1
                ws['B17'] = letra_1
                if numero_2:
                    ws['A18'] = numero_2
                if letra_2:
                    ws['B18'] = letra_2
            else:
                ws['A17'] = cantidad_label    # 1 (sencillo) o 2 (full)
                ws['B17'] = tipo_label        # 'CONTENEDOR' o 'CONTENEDORES'
                ws['A18'] = numero_1
                ws['B18'] = letra_1
                # Segundo par (full) solo si aporta información distinta a la del
                # primero: "20/DC" + "20/DC" es redundante → A19/B19 quedan vacías.
                if (numero_2 or letra_2) and (numero_2, letra_2) != (numero_1, letra_1):
                    ws['A19'] = numero_2
                    ws['B19'] = letra_2

            ws['C16'] = f'REFERENCIA: {referencia}' if referencia else ''   # Referencia
            ws['C17'] = contenedor        # No. de contenedor (o "CARGA SUELTA")
            ws['C18'] = f'PEDIMENTO: {pedimento}' if len(pedimento) >= 18 else pedimento  # 18+ chars: con etiqueta; incompleto: tal cual; vacío: vacío
            ws['F17'] = peso_valor        # Peso numérico
            if fecha_expedicion:
                # Solo el día en H5; el mes y el año ya van en otras celdas de la plantilla
                ws['H5'] = fecha_expedicion.split('/')[0].lstrip('0')   # día sin cero inicial

            # Descripción y Clave SAT
            ws['C20'] = descripcion
            ws['C21'] = clave_sat_celda

            # Conductor y Placas (valores directos para PDF autónomo)
            ws['C23'] = operador
            ws['F23'] = concat_placas

            # Eliminar las otras hojas para exportar solo CTA PORT
            for nombre_hoja in [n for n in wb.sheetnames if n != 'CTA PORT FRABA CONTAINER']:
                del wb[nombre_hoja]

            basename = os.path.splitext(nombre_archivo_pdf)[0]
            return _responder_documento(wb, tmp_dir, basename, formato)

    except FileNotFoundError:
        return Response(
            {'detail': 'No se encontró el template Excel. Contacte al administrador.'},
            status=500,
        )
    except subprocess.TimeoutExpired:
        return Response(
            {'detail': 'La conversión a PDF tardó demasiado. Intente de nuevo.'},
            status=500,
        )
    except Exception:
        logger.exception("Error inesperado al generar documento CTA PORT")
        return Response(
            {'detail': 'No se pudo generar el documento. Contacte al administrador.'},
            status=500,
        )


class AuditoriaMixin:
    """Rellena created_by/updated_by con el username autenticado en cada alta y
    edición. Los timestamps los pone Django (auto_now_add/auto_now). Los 4 campos
    son read_only en el serializer (editable=False), así que el cliente no puede
    falsearlos; aquí se setean vía serializer.save(), que sí los permite."""

    def perform_create(self, serializer):
        usuario = getattr(self.request.user, 'username', '') or ''
        serializer.save(created_by=usuario, updated_by=usuario)

    def perform_update(self, serializer):
        usuario = getattr(self.request.user, 'username', '') or ''
        serializer.save(updated_by=usuario)


# ── Refresco automatico: el reloj de una tabla ───────────────────────────────
# La mitad servidor de useAutoRefresco.js. El navegador pregunta cada 3 s "¿ha
# cambiado algo?" y solo pide datos cuando la respuesta cambia.
#
# Dos numeros y no uno: MAX(updated_at) detecta altas y ediciones, pero NO los
# borrados — la fila que se va no baja el maximo de las que quedan, asi que el
# reloj se quedaria clavado y la fila borrada seguiria en pantalla para siempre.
# El COUNT es lo que cierra ese hueco.
#
# Se eligio esto y no WebSockets porque la factura real de Azure es ~$16.55/mes
# y Redis costaria mas que el sistema entero; ver el analisis del 2026-08-26.
class CambiosMixin:
    """Anade `GET <recurso>/cambios/` y el filtro `?modificado_desde=`.

    El reloj se calcula sobre el queryset YA FILTRADO: quien mira Vacios
    pendientes solo se entera de lo que afecta a esa vista, y un vacio que pasa
    a entregado se nota como una baja en su count — que es justo lo que hay que
    repintar.
    """

    # ponytail: sin indice en updated_at, a proposito y medido (2026-08-26). El
    # COUNT obliga a recorrer la tabla entera, asi que Postgres IGNORA el indice
    # y hace Seq Scan igual: 0.147 ms con indice contra 0.189 ms sin el, ruido.
    # Con 414 maniobras creciendo a 87 al ano, 5.000 filas (0.7% de un core en
    # sondeo) quedan a decadas vista. El dia que duela, la salida NO es indexar:
    # es quitar el COUNT y detectar los borrados de otra forma.
    @action(detail=False, methods=['get'], url_path='cambios',
            throttle_classes=[SondeoThrottle])
    def cambios(self, request):
        reloj = self.filter_queryset(self.get_queryset()).aggregate(
            t=Max('updated_at'), n=Count('id'))
        return Response({
            # Cadena vacia y no null: el front compara con === y '' evita tener
            # que distinguir "sin fecha" de "primera vez".
            't': reloj['t'].isoformat() if reloj['t'] else '',
            'n': reloj['n'],
        })

    def get_queryset(self):
        """`?modificado_desde=<ISO>` acota a lo tocado despues de esa marca.

        Con esto el refresco pide UNA o dos filas en vez de sesenta, y la lista
        del navegador se actualiza por id sin perder el scroll ni las paginas ya
        cargadas.

        Las filas con updated_at NULL quedan fuera a proposito: son las
        anteriores a la auditoria (383 de 414 maniobras) y, por definicion, nadie
        las ha tocado desde entonces. En cuanto se editan, auto_now les pone
        fecha y entran solas.
        """
        qs = super().get_queryset()
        desde = self.request.query_params.get('modificado_desde')
        if not desde:
            return qs
        marca = parse_datetime(desde)
        if marca is None:
            # Sin esto, una marca ilegible devolveria la tabla entera como si
            # todo hubiera cambiado, y el refresco pasaria de 40 bytes a 60 filas
            # cada 3 segundos sin que nadie lo note.
            raise ValidationError({'modificado_desde': 'Marca de tiempo no valida.'})
        return qs.filter(updated_at__gt=marca)


# ── Gasto automatico al asignar el folio ─────────────────────────────────────
# Ver docs/planes/PLAN_GASTO_AUTOMATICO.md (rama main).
_TRANSPORTISTA_PROPIO = 'FRABA CONTAINER'


def _es_de_fraba(maniobra):
    """Si el viaje lo hace FRABA y no un tercero.

    Vacio cuenta como propio: es como lo interpreta ya todo el sistema (ver
    OperadorSelector en el frontend) y es lo que tienen 367 de las 409 maniobras.
    Se normalizan espacios y mayusculas porque `transportista` es texto escrito a
    mano; lo que no hace es adivinar variantes ("FRABA" a secas cuenta como
    tercero, y eso se arregla en el catalogo, no aqui).
    """
    return (maniobra.transportista or '').strip().upper() in ('', _TRANSPORTISTA_PROPIO)


def _marcar_asignacion_folios(maniobra, antes):
    """Apunta cuándo se asignó cada folio que llega nuevo (vacío → X o X → Y).

    Es lo que ordena el selector de folios (folios_recientes): el último
    asignado, arriba. Va con update() para no repetir el save() completo.
    """
    ahora = timezone.now()
    cambios = {
        f'{campo}_asignado_en': ahora
        for campo in ('folio', 'folio_2')
        if (getattr(maniobra, campo) or '').strip()
        not in ('', (antes.get(campo) or '').strip())
    }
    if cambios:
        Maniobra.objects.filter(pk=maniobra.pk).update(**cambios)
        for campo, valor in cambios.items():
            setattr(maniobra, campo, valor)


def _crear_gasto_del_folio(maniobra, usuario):
    """Crea el gasto del viaje al asignarle su folio. Devuelve si lo creo.

    Solo para maniobras de FRABA, y solo si no hay gasto todavia: get_or_create
    se apoya en el UNIQUE de gastos.maniobra_id, que es lo que impide que dos
    peticiones simultaneas cuelen dos.

    Nace en ceros; los importes se capturan despues, como siempre. El folio, el
    operador y el destino NO se copian: GastoSerializer los lee de la maniobra
    enlazada, asi que se mantienen al dia solos.
    """
    if not _es_de_fraba(maniobra):
        return False
    _, creado = Gasto.objects.get_or_create(
        maniobra=maniobra,
        defaults={
            # str() y no .isoformat(): el modelo dice DateField pero la columna
            # real es TEXT (mismo caso documentado en folios_recientes). Sobre un
            # str, isoformat() revienta.
            'fecha_entrega_mercancia': str(maniobra.fecha_entrega_mercancia or ''),
            'created_by': usuario,
            'updated_by': usuario,
        },
    )
    return creado


def _sincronizar_fecha_entrega(maniobra, usuario):
    """Copia al gasto la FECHA DE ENTREGA de su maniobra.

    El gasto nace con la fecha que la maniobra tuviera en ese momento
    (_crear_gasto_del_folio) y hasta ahora se quedaba con ella para siempre. El
    caso normal es justo el malo: el folio se asigna ANTES de saber la fecha, asi
    que el gasto nacia vacio y habia que teclearla otra vez en Gastos. La
    maniobra es la unica que la sabe, asi que es la que manda.

    Se llama solo cuando la fecha CAMBIA, asi que editar cualquier otra cosa de
    la maniobra no pisa el gasto. Si la fecha se borra en la maniobra, tambien se
    borra aqui: son el mismo dato y dos valores distintos serian una mentira.

    str() y no .isoformat(): sobre un str, isoformat() revienta — mismo cuidado
    que en _crear_gasto_del_folio.
    """
    gasto = Gasto.objects.filter(maniobra=maniobra).first()
    if gasto is None:
        return False
    nueva = str(maniobra.fecha_entrega_mercancia or '')
    if (gasto.fecha_entrega_mercancia or '') == nueva:
        return False
    gasto.fecha_entrega_mercancia = nueva
    gasto.updated_by = usuario
    gasto.save()
    return True


def _gasto_con_importes(maniobra):
    """El gasto de la maniobra si ya tiene dinero capturado, o None.

    Es lo que impide quitar el folio (usuario, 2026-11-13): borrar ese gasto
    perderia importes. `entregado` va aparte porque no entra en gastos_totales.
    """
    gasto = Gasto.objects.filter(maniobra=maniobra).first()
    if gasto and (gasto.gastos_totales or gasto.entregado):
        return gasto
    return None


# ── Vacios automaticos al asignar el folio ───────────────────────────────────
# Mismo disparo que el gasto: el contenedor que trae el viaje hay que devolverlo,
# asi que nace en Vacios en cuanto la maniobra tiene folio. Carga suelta no lleva
# contenedor y no da de alta nada. A diferencia del gasto, esto NO se limita a
# FRABA: el contenedor se devuelve lo mueva quien lo mueva (usuario, 2026-08-26).
_SEPARADOR_CARGA = re.compile(r'\s*[-/]\s*')


def _mitades(valor, valor2):
    """Las dos mitades de una carga, venga en el formato que venga.

    Desde la 0035 cada mitad tiene su columna; los registros anteriores guardan
    las dos dentro de la primera ("A - B", "A/B") y no hubo backfill. Es el
    leerPar() de utils/dobleValor.mjs recortado a lo que hace falta aqui: no
    devuelve el separador original porque en Vacios se escribe uno nuevo.
    """
    segundo = (valor2 or '').strip()
    if segundo:
        return (valor or '').strip(), segundo
    partes = _SEPARADOR_CARGA.split((valor or '').strip(), 1)
    return partes[0].strip(), (partes[1].strip() if len(partes) > 1 else '')


def _numeros_del_tipo(maniobra):
    """Solo los numeros del TIPO DE CARGA: "20 - 40 / DC - HC" -> ("20", "40").

    En Vacios el tipo se anota por el tamano ("40", "20 - 40"), sin las letras
    (usuario, 2026-08-26). El segundo sale de tipo_2 en los registros nuevos y
    del propio `tipo` en los viejos, igual que el contenedor.
    """
    numero_1, numero_2, _, _ = _parsear_tipo(maniobra.tipo or '')
    return numero_1, numero_2 or _parsear_tipo(maniobra.tipo_2 or '')[0]


def _unir(*partes):
    return ' - '.join(p for p in partes if p)


def _filas_de_vacios(maniobra):
    """(contenedor, tipo, operador) de cada vacio que deja esta maniobra.

    Un Full con un solo operador va en UNA fila con los dos contenedores; en
    cuanto se reparte entre dos, una fila por operador con lo suyo. El tipo no
    repite el numero: un Full de dos 40HC es "40", uno mixto "20 - 40".
    """
    if (maniobra.tipo_servicio or '').strip().lower() == 'carga_suelta':
        return []
    # Registros anteriores a tipo_servicio: la carga suelta se reconocia por el
    # texto del contenedor, y "CARGA SUELTA" no es un contenedor que devolver.
    if _es_carga_suelta(maniobra.contenedor):
        return []
    contenedor_1, contenedor_2 = _mitades(maniobra.contenedor, maniobra.contenedor_2)
    if not contenedor_1:
        return []
    numero_1, numero_2 = _numeros_del_tipo(maniobra)
    operador_1 = (maniobra.asignacion_operador_status or '').strip()
    operador_2 = (maniobra.operador_2 or '').strip()
    if contenedor_2 and operador_2:
        return [(contenedor_1, numero_1, operador_1),
                (contenedor_2, numero_2 or numero_1, operador_2)]
    tipo = numero_1 if numero_2 == numero_1 else _unir(numero_1, numero_2)
    return [(_unir(contenedor_1, contenedor_2), tipo, operador_1)]


def _vacio_pendiente(contenedor):
    """El vacio que ya esta esperando por ese contenedor, si lo hay.

    icontains y no exacto para reconocer tambien la fila combinada de un Full
    ("CONT1 - CONT2"). Solo entre los pendientes: el mismo contenedor vuelve a
    pasar meses despues y ese viaje si necesita su fila nueva. Es lo unico que
    impide duplicar, porque `vacios` no tiene columna que apunte a la maniobra.
    """
    return Vacio.objects.filter(status='pendiente', contenedor__icontains=contenedor).first()


def _sincronizar_operador_vacios(maniobra, filas_antes, usuario):
    """OP DEL VIAJE sigue a la maniobra, como el reporte (usuario, 2026-11-20).

    Por contenedor, entre los vacios enlazados a esta maniobra. Solo si el
    vacio esta vacio o aun dice el operador de antes: si en Vacios lo cambiaron
    a mano, manda lo suyo. Devuelve cuantos toco.
    """
    antes = {c: op for c, _, op in filas_antes}
    cambios = {c: op for c, _, op in _filas_de_vacios(maniobra)
               if c in antes and op != antes[c]}
    if not cambios:
        return 0
    tocados = 0
    for vacio in Vacio.objects.filter(maniobra=maniobra, contenedor__in=list(cambios)):
        actual = (vacio.operador or '').strip()
        if actual and actual != antes[vacio.contenedor]:
            continue
        vacio.operador   = cambios[vacio.contenedor]
        vacio.updated_by = usuario
        vacio.save()
        tocados += 1
    return tocados


def _separar_full_repartido(filas, usuario):
    """El Full dado de alta con un solo operador ocupa UNA fila con los dos
    contenedores. Cuando aparece el segundo operador, esa fila pasa a ser la del
    primero y la del segundo se crea despues.

    Solo toca la fila si de verdad lleva los dos contenedores dentro: una que
    alguien ya haya separado o editado a mano se queda como esta.
    """
    (contenedor_1, tipo_1, operador_1), (contenedor_2, _, _) = filas
    fila = _vacio_pendiente(contenedor_1)
    if fila is None or contenedor_2 not in (fila.contenedor or ''):
        return
    fila.contenedor      = contenedor_1
    fila.tipo_contenedor = tipo_1
    fila.operador        = operador_1
    fila.updated_by      = usuario
    fila.save()


def _crear_vacios_del_folio(maniobra, usuario):
    """Da de alta en Vacios los contenedores del viaje. Devuelve cuantos creo.

    Nacen en 'pendiente' —lo que hay que hacer con ellos esta por hacer—, con
    el STATUS EIR tambien en 'pendiente', con el operador del viaje ya puesto
    en OP DEL VIAJE y el coordinador de su unidad (usuario, 2026-12-03). Lo
    demas (patio, fechas) se captura en Vacios como hasta ahora.
    """
    filas = _filas_de_vacios(maniobra)
    if len(filas) == 2:
        _separar_full_repartido(filas, usuario)
    creados = 0
    # Fila 1 = unidad del primer operador; la 2 (Full repartido) = la del segundo.
    unidades = (maniobra.unidad, maniobra.unidad_2)
    for k, (contenedor, tipo, operador) in enumerate(filas):
        if _vacio_pendiente(contenedor):
            continue
        Vacio.objects.create(
            # De aqui sale el enlace con la maniobra (migracion 0061): este es el
            # unico momento en que se sabe de que viaje es el vacio sin adivinarlo
            # por el contenedor. Es lo que luego permite a la tabla de Maniobras
            # leer del vacio sus fechas y su patio.
            maniobra=maniobra,
            contenedor=contenedor,
            tipo_contenedor=tipo,
            operador=operador,
            coordinador=_coordinador_de_la_unidad(unidades[k]) or None,
            status='pendiente',
            # El EIR tambien empieza por hacer: naciendo en blanco, alguien
            # tenia que marcar 'Pendiente' a mano en cada vacio.
            status_eir='pendiente',
            created_by=usuario,
            updated_by=usuario,
        )
        creados += 1
    return creados


# ── Reporte de viaje automatico al asignar el folio ──────────────────────────
# Mismo disparo que el gasto y los vacios: el papel del coordinador existe desde
# que el viaje tiene folio, asi que el reporte nace ahi en vez de abrirse a mano.
#
# Lo que precarga es lo mismo que precargaba el modal al elegir el folio
# (desdeFolio en src/utils/reporteViaje.mjs del frontend, que sigue en pie para
# los folios viejos): las dos listas son espejo, como CARGAS_EN_EL_PAPEL.
_HORA_CITA = re.compile(r'^(\d{1,2}):(\d{2})')


def _es_viaje_propio(maniobra):
    """Si el viaje es de FRABA Y ademas no esta marcado como TERCERO.

    Los DOS criterios juntos y a proposito (usuario, 2026-09-03): la marca
    TERCERO se le puede pasar al capturista, y un viaje con transportista BSH es
    de un tercero aunque nadie la haya marcado. Con uno solo se colaria la mitad
    de los casos.

    El transportista vacio cuenta como propio, que es como lo lee ya todo el
    sistema (ver _es_de_fraba) y lo que tiene la mayoria de las maniobras.
    """
    return _es_de_fraba(maniobra) and not (maniobra.tercero or '').strip()


def _recoleccion_del_puerto(maniobra, propias=None):
    """RECOLECCION EN PUERTO del reporte: 'propio', 'tercero' o '' si no se sabe.

    Lo dicta `placas_pis` —la unidad que recoge en el puerto— y NO la marca
    TERCERO de la maniobra, que habla del viaje entero (usuario, 2026-09-03). El
    catalogo `tractos` son las unidades propias y el selector de placas_pis
    ofrece esas y las de terceros, asi que "no esta en tractos" es exactamente
    "es de un tercero".

    Vacio devuelve '' y no 'tercero': el folio se asigna casi siempre antes de
    capturar las placas, y ahi 'tercero' seria afirmar lo que nadie sabe todavia.
    Lo remata _completar_reportes_del_folio cuando aparecen.

    `propias` son las placas del catalogo cuando quien llama ya las tiene
    resueltas para toda una pagina (folios_recientes). Sin ese hueco, precargar
    50 folios seria una consulta por folio; con una sola maniobra delante se deja
    en None y se pregunta a la base.
    """
    placas = (maniobra.placas_pis or '').strip()
    if not placas:
        return ''
    es_propia = (placas in propias if propias is not None
                 else Tracto.objects.filter(placas=placas).exists())
    return 'propio' if es_propia else 'tercero'


def _coordinador_de_la_unidad(placas):
    """El coordinador de la unidad (tracto) del viaje, o ''.

    Por PLACAS, que es lo que guarda la maniobra en `unidad`/`unidad_2` (las
    mismas que resuelven el tracto en folios_recientes). Una unidad que no este
    en el catalogo —de un tercero— o sin coordinador deja el campo vacio y se
    elige a mano.
    """
    placas = (placas or '').strip()
    if not placas:
        return ''
    return Tracto.objects.filter(placas=placas).values_list('coordinador', flat=True).first() or ''


def _cita_del_folio(maniobra):
    """FECHA Y HORA DE LA CITA = fecha_pis (el dia) + horario (la hora).

    Espejo de citaDesdeManiobra() en src/utils/reporteViaje.mjs, que es quien la
    arma cuando el reporte se abre a mano. Alli el navegador ya esta en la hora
    de operacion; aqui hay que decirla, y de ahi _ZONA_OPERACION: sin zona, el
    reporte que crea el servidor saldria corrido respecto del que crea la
    pantalla, para el mismo viaje.

    Hacen falta LOS DOS. Con solo el dia habria que inventar una hora, y un
    '00:00' en el papel se lee como una cita a medianoche, no como un hueco.

    str() sobre fecha_pis: el modelo dice DateField pero la columna real es TEXT
    (`maniobras` es managed=False — mismo caso que fecha_entrega_mercancia).
    str() da 'YYYY-MM-DD' con un date y deja la cadena igual si es texto.
    """
    dia  = re.match(r'^(\d{4})-(\d{2})-(\d{2})', str(maniobra.fecha_pis or '').strip())
    hora = _HORA_CITA.match((maniobra.horario or '').strip())
    if not dia or not hora:
        return None
    if int(hora.group(1)) > 23 or int(hora.group(2)) > 59:
        return None
    return datetime(int(dia.group(1)), int(dia.group(2)), int(dia.group(3)),
                    int(hora.group(1)), int(hora.group(2)), tzinfo=_ZONA_OPERACION)


def _fecha_de_ruta_inicio(maniobra):
    """El DIA de RUTA INICIO, en la hora de operacion. None si no hay.

    Dos cuidados, los dos aprendidos contra la base de verdad y no contra el
    modelo, que aqui vuelve a mentir:

    · `maniobras.ruta_inicio` es `timestamp WITHOUT time zone` (la tabla es
      managed=False y la creo pgAdmin), asi que Django devuelve un datetime NAIVE
      y localtime() revienta con uno. Lo guardado ES UTC —settings.TIME_ZONE es
      'UTC', y por eso la API lo devuelve con la Z y el navegador lo lee bien—,
      asi que se marca como tal antes de convertir.
    · Y se convierte a la hora de operacion en vez de recortar el dia en UTC: una
      salida de las 18:00 de aqui ya es del dia siguiente alla, asi que TODA
      salida de tarde saldria con el dia equivocado.
    """
    instante = maniobra.ruta_inicio
    if not instante:
        return None
    if timezone.is_naive(instante):
        instante = instante.replace(tzinfo=dt_timezone.utc)
    return timezone.localtime(instante, _ZONA_OPERACION).date()


def _reportes_del_viaje(maniobra):
    """(folio, datos precargados) de cada reporte que le toca a este viaje.

    Un Full repartido gasta un folio por operador y abre DOS reportes, cada uno
    con SU operador, SU tracto y SUS remolques: el mismo reparto que hace
    folios_recientes al ofrecer los folios, y el que ya hacen los vacios.
    """
    comun = {
        'servicio':    maniobra.tipo_servicio or '',
        # El nombre del catalogo cuando hay FK; `cliente` es el respaldo de los
        # registros anteriores a cliente_id (igual que _resolver_cliente).
        'cliente':     (maniobra.cliente_fk.nombre_cliente
                        if maniobra.cliente_fk_id else maniobra.cliente) or '',
        'origen':      maniobra.origen or '',
        'destino':     maniobra.destino or '',
        'recoleccion': _recoleccion_del_puerto(maniobra),
        'cita':        _cita_del_folio(maniobra),
        # La FECHA del reporte es el dia en que arranco la ruta. Solo el dia: la
        # hora de `ruta_inicio` nace en 00:00 y la escribe despues el coordinador
        # desde su reporte (ver volcar_ruta_a_la_maniobra).
        'fecha':       _fecha_de_ruta_inicio(maniobra),
    }
    partes = (
        (maniobra.folio,   maniobra.asignacion_operador_status, maniobra.unidad,
         maniobra.remolque,   maniobra.remolque_2),
        (maniobra.folio_2, maniobra.operador_2, maniobra.unidad_2,
         maniobra.remolque_3, maniobra.remolque_4),
    )
    salida = []
    for folio, operador, unidad, remolque_1, remolque_2 in partes:
        folio = (folio or '').strip()
        if not folio:
            continue
        salida.append((folio, {
            **comun,
            'operador':    operador or '',
            'coordinador': _coordinador_de_la_unidad(unidad),
            'unidad':      unidad or '',
            'remolque_1':  remolque_1 or '',
            'remolque_2':  remolque_2 or '',
        }))
    return salida


def _crear_reportes_del_folio(maniobra):
    """Abre el reporte de viaje de cada folio del viaje. Devuelve cuantos creo.

    get_or_create sobre `folio`, que es UNIQUE en la base: es lo que impide que
    dos peticiones simultaneas cuelen dos reportes del mismo folio, igual que el
    UNIQUE de gastos.maniobra_id en _crear_gasto_del_folio. Un folio que ya tenga
    reporte —abierto a mano, por ejemplo— no se toca.
    """
    if not _es_viaje_propio(maniobra):
        return 0
    creados = 0
    for folio, datos in _reportes_del_viaje(maniobra):
        reporte, creado = ReporteViaje.objects.get_or_create(folio=folio, defaults=datos)
        creados += bool(creado)
        # El reporte ya existia (abierto a mano, o el folio llega despues): sus
        # salida y llegada no se habian podido copiar porque la maniobra aun no
        # tenia el folio. Una de las causas de maniobras sin RUTA INICIO.
        if not creado:
            reporte.volcar_ruta_a_la_maniobra()
    return creados


def _soltar_reportes_del_folio(maniobra, antes):
    """Borra el reporte del folio que esta maniobra acaba de soltar. Devuelve cuantos.

    Quitar o cambiar un folio es corregir un error (usuario, 2026-11-12): el
    reporte nacio con los datos de un viaje que no era el suyo, y como el folio
    es UNIQUE, al asignarlo despues al viaje correcto get_or_create encontraria
    ese reporte viejo y no lo rehace. Se borra siempre, aunque ya tenga captura
    (decision del usuario); sus cargas caen con el CASCADE.

    No se borra si el folio sigue en uso: en la propia maniobra (un Full que pasa
    el folio de una columna a la otra) o en otra maniobra que ya lo tenga.
    """
    actuales = {(maniobra.folio or '').strip(), (maniobra.folio_2 or '').strip()}
    soltados = {(antes.get(c) or '').strip() for c in ('folio', 'folio_2')} - actuales - {''}
    borrados = 0
    for folio in soltados:
        if Maniobra.objects.filter(Q(folio=folio) | Q(folio_2=folio)).exists():
            continue
        borrados += ReporteViaje.objects.filter(folio=folio).delete()[1].get(
            ReporteViaje._meta.label, 0)
    return borrados


def _completar_reportes_del_folio(maniobra, previos):
    """El reporte sigue a la maniobra en todo lo precargado. Devuelve cuantos toco.

    `previos` es {folio: datos} de _reportes_del_viaje ANTES de la edicion. Un
    campo del reporte se actualiza si esta vacio o si todavia dice lo que decia
    la maniobra: entonces nadie lo cambio a mano y debe seguirla (usuario,
    2026-11-20 — operador, unidad, remolques… se quedaban viejos). Si el
    coordinador escribio otra cosa, manda lo suyo: el reporte se FIRMA
    (usuario, 2026-09-03).
    """
    tocados = 0
    for folio, datos in _reportes_del_viaje(maniobra):
        antes = previos.get(folio, {})
        if datos == antes:
            continue
        reporte = ReporteViaje.objects.filter(folio=folio).first()
        if reporte is None:
            continue
        cambiados = []
        for campo, nuevo in datos.items():
            actual = getattr(reporte, campo)
            if nuevo == actual:
                continue
            if (not actual and nuevo) or (campo in antes and actual == antes[campo]):
                setattr(reporte, campo, nuevo)
                cambiados.append(campo)
        if cambiados:
            reporte.save(update_fields=cambiados + ['actualizado_en'])
            tocados += 1
    return tocados


# ── Asignacion automatica del folio ──────────────────────────────────────────
# La columna ASIGNACION de la pagina de Folios dice quien lleva ese folio. Se
# escribia a mano; ahora la deriva la maniobra que lo tiene puesto.
#
#   FRABA (o sin transportista) -> las dos primeras palabras del operador.
#   Tercero                     -> "TERCERO <transportista>".
#
# Mismo criterio de "de quien es el viaje" que el gasto automatico (_es_de_fraba)
# para no tener dos definiciones de tercero que puedan discrepar.

# Un apellido compuesto no cabe en dos palabras: "ROBERTO DE LOERA PACHECO" se
# quedaba en "ROBERTO DE", que no dice quien es (usuario, 2026-08-28). Si la
# palabra del corte es una de estas, se estira una mas, y otra si la siguiente
# tambien lo es ("MARIA DE LA LUZ").
_PARTICULAS = {'DE', 'DEL', 'LA', 'LAS', 'LOS', 'Y'}


def _asignacion_del_folio(maniobra, operador):
    """Lo que va escrito en el folio que lleva `operador`. "" si aun no se sabe.

    Recortado a 40, que es lo que admite Folio.asignacion: un nombre largo se
    corta en vez de reventar el guardado de la maniobra.
    """
    if not _es_de_fraba(maniobra):
        return ('TERCERO ' + (maniobra.transportista or '').strip())[:40]
    partes = (operador or '').split()
    corte = 2
    while corte < len(partes) and partes[corte - 1].upper() in _PARTICULAS:
        corte += 1
    return ' '.join(partes[:corte])[:40]


def _sincronizar_asignacion_folios(maniobra, antes):
    """Escribe en cada folio quien lo lleva y limpia el que se acaba de soltar.

    `antes` trae folio/folio_2 como estaban en la base. Limpiar el anterior no
    es cosmetico: disponibles() da por ocupado todo folio con algo escrito en
    ASIGNACION, asi que un nombre olvidado lo retiraria del talonario para
    siempre aunque nadie lo estuviera usando.

    Corre en CADA guardado, no solo cuando el folio pasa de vacio a lleno: el
    caso normal es asignar el folio antes de saber quien lo llevara, y al
    capturar el operador o el transportista despues tiene que rellenarse solo.
    Con la maniobra sin folio no hace ni una consulta.

    El vinculo es el CODIGO y no una FK (maniobras es managed=False): un folio
    de texto libre que no este en el catalogo no casa con ninguna fila y el
    update no toca nada.
    """
    for campo, operador in (('folio',   maniobra.asignacion_operador_status),
                            ('folio_2', maniobra.operador_2)):
        actual = (getattr(maniobra, campo) or '').strip()
        previo = (antes.get(campo) or '').strip()
        if previo and previo != actual:
            Folio.objects.filter(codigo=previo).update(asignacion='')
        if actual:
            Folio.objects.filter(codigo=actual).update(
                asignacion=_asignacion_del_folio(maniobra, operador))


class TractoViewSet(viewsets.ModelViewSet):
    queryset = Tracto.objects.all().order_by('id')
    serializer_class = TractoSerializer
    throttle_classes = [UserRateThrottle, AnonRateThrottle]

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)

class RemolqueViewSet(viewsets.ModelViewSet):
    queryset = Remolque.objects.all().order_by('id')
    serializer_class = RemolqueSerializer
    throttle_classes = [UserRateThrottle, AnonRateThrottle]

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)


class _UnidadORemolqueViewSet(viewsets.ModelViewSet):
    """Mantenimiento y Gastos mantenimiento: todos registran y editan; borrar,
    solo admin (usuario, 2026-11-25). El rol estandar de la BD tampoco tiene
    DELETE sobre estas tablas (0090)."""
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]
    # Filtro por unidad o remolque en las dos paginas (usuario, 2026-11-26):
    # ?unidad=PLACAS / ?remolque=PLACAS. En el servidor y no en el navegador,
    # que solo recibe la primera pagina (60).
    filterset_fields       = ['unidad', 'remolque']

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)


class MantenimientoViewSet(_UnidadORemolqueViewSet):
    queryset         = Mantenimiento.objects.all()
    serializer_class = MantenimientoSerializer


class GastoMantenimientoViewSet(_UnidadORemolqueViewSet):
    queryset         = GastoMantenimiento.objects.all()
    serializer_class = GastoMantenimientoSerializer
    # Vistas Reparaciones / Stock de la pagina (usuario, 2026-12-18): ?tipo=.
    filterset_fields = [*_UnidadORemolqueViewSet.filterset_fields, 'tipo']

    @action(detail=False, methods=['get'])
    def inventario(self, request):
        """Pestana Inventario (usuario, 2026-12-18): cada pieza con lo comprado
        en todos los gastos de stock. Mismo nombre sin importar mayusculas ni
        espacios; se ensena como se escribio la primera vez. Aun no hay salidas
        de piezas: lo disponible es lo comprado.
        ponytail: suma en Python sobre todos los gastos de stock; pasar a SQL
        (jsonb_array_elements) o a una tabla de inventario si crecen a miles."""
        piezas = {}
        for lista in GastoMantenimiento.objects.filter(tipo='stock').order_by('id') \
                .values_list('piezas', flat=True):
            for p in lista or []:
                clave = ' '.join(p['pieza'].split()).casefold()
                fila = piezas.setdefault(clave, {'pieza': p['pieza'].strip(), 'cantidad': 0})
                fila['cantidad'] += p['cantidad']
        return Response([piezas[k] for k in sorted(piezas)])

class ChoferViewSet(viewsets.ModelViewSet):
    queryset = Chofer.objects.all().order_by('id')
    serializer_class = ChoferSerializer
    throttle_classes = [UserRateThrottle, AnonRateThrottle]

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)

def filtro_status(valor):
    """Maniobras que tienen `valor` entre sus status.

    El campo guarda hasta 2 status separados por coma ("activo,quemada"), así que
    un filtro exacto dejaría fuera a esa maniobra. Se busca el valor como SEGMENTO
    completo del combo: las anclas (^|,) y (,|$) cubren de una sola vez los tres
    casos (va solo, va primero, va segundo) y evitan falsos positivos por
    coincidencia parcial si algún día un id fuera substring de otro.

    Vive suelto porque lo usan el filtro de la lista y el conteo de
    `resumen_status`: con una copia en cada sitio, un cambio en la regla se
    aplicaría solo a la mitad y la tabla y el panel dirían cosas distintas.
    """
    return Q(status__regex=rf"(^|,){re.escape(valor)}(,|$)")


def _mes(valor):
    """'AAAA-MM' → (primer día, primer día del mes siguiente). 400 si no lo es."""
    try:
        anio, mes = (int(x) for x in valor.split('-'))
        inicio = date(anio, mes, 1)
    except ValueError:
        raise ValidationError({'detail': 'El mes va como AAAA-MM.'})
    return inicio, (inicio + timedelta(days=32)).replace(day=1)


def _ruta_texto(origen, destino):
    """'ORIGEN → DESTINO', como lo arma dashboards.ruta_de."""
    return ' → '.join(p for p in ((origen or '').strip(), (destino or '').strip()) if p)


def _por_ruta(queryset, valor):
    """Las filas de la ruta elegida en TODAS sus formas de escribirla
    (dashboards.clave_ruta): se buscan los pares origen/destino que caen en
    esa clave y se filtra por ellos tal cual están guardados."""
    # ponytail: recorre los pares distintos (decenas); con miles, guardar la clave en columna.
    clave = clave_ruta(valor)
    q = Q(pk__in=[])
    for o, d in queryset.values_list('origen', 'destino').distinct():
        if clave_ruta(_ruta_texto(o, d)) == clave:
            q |= Q(origen=o, destino=d)
    return queryset.filter(q)


class ManiobraFilter(django_filters.FilterSet):
    """Filtros de la lista de maniobras. La regla del status vive en
    `filtro_status` porque el panel de seguimientos cuenta con la misma.

    Fecha, rango y mes van sobre FECHA PIS; operador y ruta, como en los
    dashboards (usuario, 2026-10-12)."""
    fecha = django_filters.DateFilter(field_name='fecha_pis')
    desde = django_filters.DateFilter(field_name='fecha_pis', lookup_expr='gte')
    hasta = django_filters.DateFilter(field_name='fecha_pis', lookup_expr='lte')
    mes = django_filters.CharFilter(method='filter_mes')
    anio = django_filters.NumberFilter(field_name='fecha_pis', lookup_expr='year')
    operador = django_filters.CharFilter(method='filter_operador')
    ruta = django_filters.CharFilter(method='filter_ruta')

    def filter_mes(self, queryset, name, value):
        inicio, fin = _mes(value)
        return queryset.filter(fecha_pis__gte=inicio, fecha_pis__lt=fin)

    def filter_operador(self, queryset, name, value):
        return queryset.filter(Q(asignacion_operador_status__iexact=value.strip())
                               | Q(operador_2__iexact=value.strip()))

    def filter_ruta(self, queryset, name, value):
        return _por_ruta(queryset, value)

    status =django_filters.CharFilter(method="filter_status")
    # Bandera TERCERO (columna `tercero`): el front solo manda ?tercero=1 cuando
    # quiere ver únicamente los registros marcados, así que la presencia del
    # parámetro basta — devolvemos los que tienen la marca puesta (no NULL / no "").
    tercero = django_filters.CharFilter(method="filter_tercero")
    # "Sigue en piso": ni transportista ni operador. Basta con tener CUALQUIERA
    # de los dos para que ya haya quien la mueva y deje de estar esperando en el
    # puerto (decidido con el usuario, 2026-08-25). Alimenta el desglose de
    # PENDIENTES del panel de seguimientos.
    sin_asignar = django_filters.CharFilter(method="filter_sin_asignar")

    class Meta:
        model = Maniobra
        fields = ["status", "tercero", "sin_asignar"]

    def filter_status(self, queryset, name, value):
        return queryset.filter(filtro_status(value))

    def filter_tercero(self, queryset, name, value):
        return queryset.exclude(tercero__isnull=True).exclude(tercero="")

    def filter_sin_asignar(self, queryset, name, value):
        # Sin Trim: los dos campos salen de un desplegable (TransportistaSelector
        # y OperadorSelector guardan el nombre del catalogo), no de texto libre,
        # y hoy no hay ni una fila con solo espacios.
        return queryset.filter(
            (Q(transportista__isnull=True) | Q(transportista=""))
            & (Q(asignacion_operador_status__isnull=True)
               | Q(asignacion_operador_status=""))
        )


def _opciones_filtro(queryset, campos_operador):
    """Operadores y rutas para los desplegables de filtro: todo lo que hay, no
    solo la página cargada. La ruta se agrupa con dashboards.clave_ruta."""
    def unicos(valores):
        return sorted({(v or '').strip() for v in valores} - {''})
    return {
        'operadores': unicos(v for c in campos_operador
                             for v in queryset.values_list(c, flat=True).distinct()),
        'rutas': unicos(clave_ruta(_ruta_texto(o, d))
                        for o, d in queryset.values_list('origen', 'destino').distinct()),
    }


def _resolver_cliente(maniobra, clientes_por_nombre):
    """Cliente del catálogo al que apunta una maniobra.

    El FK manda: es lo único que distingue dos clientes homónimos (dos "YAZAKI"
    con distinta dirección). El mapa por nombre es el fallback para los folios
    creados antes del FK, que solo guardaron el texto — ahí la ambigüedad sigue
    (devuelve siempre el mismo) y se corrige al reeditar la maniobra.

    Vive fuera del ViewSet para poder probarlo sin BD: `maniobras` es
    managed=False, así que el runner de tests no crea esa tabla.
    """
    if maniobra.cliente_fk_id:
        return maniobra.cliente_fk
    return clientes_por_nombre.get(maniobra.cliente)


# --- NUEVA VISTA ---
class OrdenNullsLast(OrderingFilter):
    """OrderingFilter con las filas sin dato al final, ordene como ordene.

    Postgres pone los NULL PRIMERO en DESC, asi que ordenar por FECHA PIS
    descendente encabezaria la tabla con las maniobras a las que todavia no se
    les ha puesto (18 de 412 hoy): justo las que menos se estan mirando.
    """
    def filter_queryset(self, request, queryset, view):
        orden = self.get_ordering(request, queryset, view)
        if not orden:
            return queryset
        return queryset.order_by(*[
            F(campo[1:]).desc(nulls_last=True) if campo.startswith('-')
            else F(campo).asc(nulls_last=True)
            for campo in orden
        ])


class ManiobraViewSet(CambiosMixin, AuditoriaMixin, viewsets.ModelViewSet):
    # prefetch_related: la columna Costos Extra necesita los enlaces de cada
    # fila, y las tres celdas que se leen de Vacios (fecha de maniobra, fecha de
    # entrega y patio) necesitan sus vacios. Sin esto, una pagina de 60 maniobras
    # hace 60 consultas extra por cada una de las dos cosas; con esto, una.
    queryset = Maniobra.objects.all().prefetch_related(
        'costos_extra_links', 'vacios',
    ).order_by("-id")
    serializer_class = ManiobraSerializer
    throttle_classes = [UserRateThrottle, AnonRateThrottle]
    filter_backends = [DjangoFilterBackend, OrdenNullsLast]
    filterset_class = ManiobraFilter
    ordering_fields = ["id", "fecha_pis", "fecha_entrega_mercancia", "sin_pis"]
    # La UNICA fecha que ordena esta tabla es FECHA PIS (decidido con el usuario
    # el 2026-08-25, tras probar a agrupar tambien por fecha de entrega: movia
    # servicios de sitio sin que se viera por que). Arriba las que no la tienen
    # —estan pendientes de que se la pongan— y debajo de la mas proxima hacia
    # atras. El id desempata: sin el, dos maniobras del mismo dia salen en orden
    # arbitrario y la paginacion de 60 en 60 puede repetir o saltarse filas.
    ordering = ["sin_pis", "-fecha_pis", "-id"]

    def get_queryset(self):
        """Anade `sin_pis`, un campo de orden virtual: 0 sin FECHA PIS, 1 con
        ella. Existe para poder pedirlo desde ?ordering= como un campo mas, en
        vez de imponer el criterio a todas las consultas de maniobras — el
        desglose de PENDIENTES pega al mismo endpoint y NO lo quiere.

        Va como campo agrupador y no apoyandose en nulls_first porque
        OrdenNullsLast manda los NULL al final: sin esto, una maniobra sin FECHA
        PIS cae al fondo de SU grupo y aparece a media tabla.

        Solo __isnull: la columna es DATE de verdad en Postgres (no TEXT como
        otras fechas de esta tabla), asi que "" no es un valor posible y
        compararlo reventaria la consulta.
        """
        return super().get_queryset().annotate(
            sin_pis=Case(
                When(fecha_pis__isnull=True, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            ),
        )

    def create(self, request, *args, **kwargs):
        es_valido, mensaje = _validar_operador_vigente(request.data.get('asignacion_operador_status', ''))
        if not es_valido:
            return Response({'detail': mensaje}, status=400)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        operador = request.data.get('asignacion_operador_status', None)
        if operador is not None:
            es_valido, mensaje = _validar_operador_vigente(operador)
            if not es_valido:
                return Response({'detail': mensaje}, status=400)
        return super().update(request, *args, **kwargs)

    @action(detail=False, methods=['get'])
    def opciones(self, request):
        """GET /api/maniobras/opciones/ — los desplegables de filtro."""
        opciones = _opciones_filtro(Maniobra.objects.all(), ['asignacion_operador_status', 'operador_2'])
        anios = [d.year for d in Maniobra.objects.dates('fecha_pis', 'year', order='DESC')]
        return Response({**opciones, 'operadores': choferes_fraba(opciones['operadores']),
                         'anios': anios})

    # ── Gasto automatico ────────────────────────────────────────────────
    # Va aqui y no en el frontend aunque el folio se elija alli: se asigna desde
    # cuatro sitios de la pantalla de Maniobras (fila nueva, modal, celda de la
    # tabla y el vaciado al cambiar de plaza) y cada uno tendria que acordarse.
    # Aqui es un punto solo, y cubre cualquier via futura.
    #
    # atomic con las dos escrituras juntas: si la del gasto fallara, el folio
    # tampoco se asigna. Asi reintentar vuelve a disparar la regla — si la
    # maniobra quedara guardada, el folio ya no pasaria "de vacio a lleno" y el
    # gasto no se crearia nunca.

    def perform_create(self, serializer):
        with transaction.atomic(using=get_db_alias()):
            super().perform_create(serializer)
            maniobra = serializer.instance
            _marcar_asignacion_folios(maniobra, {})
            if (maniobra.folio or '').strip():
                _crear_gasto_del_folio(maniobra, self._usuario())
                _crear_vacios_del_folio(maniobra, self._usuario())
            # El reporte de viaje mira los DOS folios: la fila nueva puede traer
            # ya el del segundo operador, y cada folio abre el suyo.
            if (maniobra.folio or '').strip() or (maniobra.folio_2 or '').strip():
                _crear_reportes_del_folio(maniobra)
            _sincronizar_asignacion_folios(maniobra, {})
            # La fila de Facturación nace con el folio, como el reporte; la
            # función decide sola si toca (sin folio no hay nada que facturar).
            sincronizar_facturas(maniobra, self._usuario())

    def perform_update(self, serializer):
        # Los folios de ANTES: hasta el save(), serializer.instance trae la fila
        # como esta en la base.
        antes = {'folio':   serializer.instance.folio,
                 'folio_2': serializer.instance.folio_2}
        folio_antes   = (antes['folio']   or '').strip()
        folio_2_antes = (antes['folio_2'] or '').strip()
        # Lo que el reporte precargaria ANTES de esta edicion: el reporte sigue a
        # la maniobra solo donde aun dice eso (ver _completar_reportes_del_folio).
        # ponytail: 2-4 consultas por edicion con folio; mapa en bloque si pesa.
        reportes_antes = dict(_reportes_del_viaje(serializer.instance))
        # Lo mismo para OP DEL VIAJE de los vacios (sin consultas: es en memoria).
        vacios_antes = _filas_de_vacios(serializer.instance)
        # Si el viaje ya tenia segundo operador antes de esta edicion: es lo que
        # distingue "se acaba de repartir el Full" de "ya venia repartido".
        operador_2_antes = (serializer.instance.operador_2 or '').strip()
        # La fecha de entrega de ANTES, por el mismo motivo: solo se propaga al
        # gasto cuando cambia de verdad.
        fecha_entrega_antes = serializer.instance.fecha_entrega_mercancia
        no_factura_antes = serializer.instance.no_factura
        fecha_pis_antes = serializer.instance.fecha_pis
        # Quitar el folio borra su gasto: no hay gasto sin folio (usuario,
        # 2026-11-13). Si ya tiene importes, no se deja quitar el folio. Cambiarlo
        # por otro (A -> B) no cuenta como quitarlo: el gasto sigue a la maniobra.
        quita_folio = bool(folio_antes) and not (
            serializer.validated_data.get('folio', serializer.instance.folio) or '').strip()
        if quita_folio and _gasto_con_importes(serializer.instance):
            raise ValidationError({'detail': (
                'No se puede quitar el folio: su gasto ya tiene importes '
                'capturados. Bórralos en Gastos primero.')})
        with transaction.atomic(using=get_db_alias()):
            super().perform_update(serializer)
            maniobra = serializer.instance
            _marcar_asignacion_folios(maniobra, antes)
            if quita_folio:
                Gasto.objects.filter(maniobra=maniobra).delete()
            # Solo al pasar de vacio a lleno. Cambiar un folio por otro no crea
            # nada: el gasto sigue enlazado a la maniobra y lee el folio de ella.
            if not folio_antes and (maniobra.folio or '').strip():
                _crear_gasto_del_folio(maniobra, self._usuario())
            # Los vacios se dan de alta al asignar el folio y, ademas, el dia que
            # aparece el segundo operador: hasta entonces el Full vive en una
            # sola fila y ahi hay que partirla en dos. Acotado a esas dos
            # transiciones para que editar cualquier otra cosa de una maniobra
            # vieja no resucite vacios ya entregados.
            if (maniobra.folio or '').strip() and (
                    not folio_antes
                    or (not operador_2_antes and (maniobra.operador_2 or '').strip())):
                _crear_vacios_del_folio(maniobra, self._usuario())
            _sincronizar_operador_vacios(maniobra, vacios_antes, self._usuario())
            # La fecha de entrega baja al gasto cada vez que cambia en la
            # maniobra: se pone casi siempre DESPUES de asignar el folio, asi que
            # copiarla solo al crear el gasto lo dejaba vacio para siempre.
            if maniobra.fecha_entrega_mercancia != fecha_entrega_antes:
                _sincronizar_fecha_entrega(maniobra, self._usuario())
            # El reporte de viaje: el del folio que se suelta (quitado o cambiado
            # por otro) se borra, y el del folio que llega nace. Un Full
            # repartido abre el del segundo operador cuando aparece su folio, no
            # antes. Si no cambio ningun folio, el reporte que ya existe sigue a
            # la maniobra en lo precargado (operador, unidad, remolques…).
            _soltar_reportes_del_folio(maniobra, antes)
            if (((maniobra.folio or '').strip() not in ('', folio_antes))
                    or ((maniobra.folio_2 or '').strip() not in ('', folio_2_antes))):
                _crear_reportes_del_folio(maniobra)
            _completar_reportes_del_folio(maniobra, reportes_antes)
            # La asignacion, en cambio, se recalcula siempre: el folio suele
            # ponerse antes de saber quien lo llevara.
            _sincronizar_asignacion_folios(maniobra, antes)
            # Facturación: al poner el folio (nace la fila) o al cambiar el No.
            # Factura (serie y folio de cada fila), o al cambiar la fecha PIS, que
            # decide si entra (INICIO_FACTURACION). No en cada edición de otra
            # celda, para no tocar facturas ni Gastos de más.
            if (maniobra.no_factura != no_factura_antes
                    or maniobra.fecha_pis != fecha_pis_antes  # puede entrar en Facturación
                    or (not folio_antes and (maniobra.folio or '').strip())
                    or (not folio_2_antes and (maniobra.folio_2 or '').strip())):
                sincronizar_facturas(maniobra, self._usuario())

    def _usuario(self):
        return getattr(self.request.user, 'username', '') or ''

    @action(detail=False, methods=['get'], url_path='resumen-status')
    def resumen_status(self, request):
        """Cuántas maniobras hay en cada status. Alimenta el panel SEGUIMIENTOS
        de la pantalla de inicio.

        Existe en vez de contarlo desde el cliente porque la lista va paginada de
        60 en 60 y `page_size` no es configurable: leer el `count` desde el front
        obligaría a traerse 60 registros completos por cada status para mostrar
        dos números. Aquí son dos COUNT(*) y dos enteros.

        Cuenta por segmento (ver filtro_status): una maniobra "por_salir,activo"
        cuenta como activa, igual que en el filtro de la tabla.
        """
        return Response({
            estado: Maniobra.objects.filter(filtro_status(estado)).count()
            for estado in ('activo', 'pendiente')
        })

    @action(detail=False, methods=['get'], url_path='folios-recientes')
    def folios_recientes(self, request):
        """Devuelve UNA FILA POR FOLIO de las últimas 50 maniobras, incluyendo
        unidad (placas/tipo/modelo del tracto) y remolques para autollenar los
        documentos a partir del folio elegido.

        Un Full repartido entre dos operadores gasta un folio por operador y
        produce DOS filas: cada una con el operador, el tracto, los remolques y
        el contenedor que le tocan. Así elegir el folio en el modal ya elige de
        quién es el documento — no hace falta un selector de operador aparte.

        `?buscar=` busca en TODO el historial, no solo en las 50 últimas: filtra
        antes del corte y devuelve las 50 coincidencias más recientes. Es lo que
        permite llegar a un folio viejo sin subir el límite para todos, que es lo
        que haría lenta la apertura normal del selector."""
        con_folio   = Q(folio__isnull=False)   & ~Q(folio='')
        con_folio_2 = Q(folio_2__isnull=False) & ~Q(folio_2='')
        consulta = Maniobra.objects.filter(con_folio | con_folio_2)

        # `?placas=` acota a los folios de UNA unidad. Lo usa la torre de control:
        # en la fila del NO. 01 solo tienen sentido los folios que hizo el NO. 01.
        #
        # El filtro va aquí y no en el navegador a propósito: el corte de 30 es lo
        # último que se aplica, así que filtrando después, una unidad que llevara
        # días sin salir se quedaría sin ningún folio que ofrecer. Filtrando antes,
        # cada unidad tiene sus 30.
        #
        # Sin el parámetro, el endpoint se comporta igual que siempre: es lo que
        # siguen usando los documentos.
        placas = (request.query_params.get('placas') or '').strip()
        if placas:
            consulta = consulta.filter(Q(unidad=placas) | Q(unidad_2=placas))

        # `?buscar=` para llegar a un folio que ya no está entre los últimos 50.
        # Igual que `placas`, filtra ANTES del corte: buscando después, un folio
        # de hace un año no aparecería nunca por muy exacto que fuera el término.
        buscar = (request.query_params.get('buscar') or '').strip()
        if buscar:
            consulta = consulta.filter(
                Q(folio__icontains=buscar) | Q(folio_2__icontains=buscar))

        # El último folio ASIGNADO, arriba (no la última maniobra creada: una
        # creada hace días que hoy recibe su folio tiene que salir primero).
        # GREATEST de Postgres ignora los NULL; sin fecha (folios previos a la
        # 0093 sin gasto ni reporte) van al final, por id como antes.
        maniobras = consulta.select_related('cliente_fk').annotate(
            asignado=Greatest('folio_asignado_en', 'folio_2_asignado_en'),
        ).order_by(F('asignado').desc(nulls_last=True), '-id')[:50]
        # Mapa placas → tracto: resuelve Tipo de Unidad y Modelo sin N consultas.
        # Incluye los dos tractos —la Bitácora de Sueño del operador 2 necesita el
        # suyo igual que la del 1— y ADEMÁS `placas_pis`, que no es la unidad del
        # viaje sino la que recoge en el puerto: estar o no estar en este catálogo
        # es exactamente lo que decide la RECOLECCIÓN del reporte de viaje.
        placas_unidad = {
            placas.strip()
            for m in maniobras
            for placas in (m.unidad, m.unidad_2, m.placas_pis)
            if placas
        }
        tractos = {
            t.placas: t
            for t in Tracto.objects.filter(placas__in=placas_unidad)
        } if placas_unidad else {}
        placas_propias = set(tractos)
        # Mapa nombre → cliente, mismo patrón que tractos: SOLO para los folios
        # previos al FK cliente_id, que únicamente guardaron el nombre (ver
        # _resolver_cliente). Un nombre que ya no exista en el catálogo devuelve la
        # ficha vacía y el usuario la completa con el ClienteSelector.
        nombres_cliente = {
            m.cliente for m in maniobras if m.cliente and not m.cliente_fk_id
        }
        clientes = {
            c.nombre_cliente: c
            for c in Cliente.objects.filter(nombre_cliente__in=nombres_cliente)
        } if nombres_cliente else {}

        # Un Full trae DOS folios y la maniobra entra en la consulta si cualquiera
        # de los dos casa. Sin volver a mirar folio a folio, buscar "894"
        # devolvería también el 895 de su compañero, y acotar por placas
        # ofrecería el folio del otro operador.
        def ofrecer(folio, unidad):
            if not folio:
                return False
            if placas and (unidad or '').strip() != placas:
                return False
            return not buscar or buscar.lower() in folio.lower()

        data = []
        for m in maniobras:
            cliente = _resolver_cliente(m, clientes)
            # Dos operadores = el reparto ya está decidido en la maniobra, y cada
            # folio lleva lo suyo. El front usa esto para NO ofrecer el
            # desplegable 1/2/Los dos: el documento no debe poder contradecir lo
            # guardado.
            dos_operadores = bool(m.operador_2 or m.folio_2)

            comun = {
                'id':          m.id,
                'origen':      m.origen or '',
                'destino':     m.destino or '',
                'pedimento':   m.pedimento or '',
                # La CITA del reporte de viaje sale de estos dos juntos: el dia
                # de fecha_pis y la hora de horario. Se mandan por separado y los
                # une el frontend (citaDesdeManiobra en utils/reporteViaje.mjs),
                # porque juntarlos aqui exigiria decidir la zona horaria en el
                # servidor y el horario es la hora LOCAL a la que se capturo.
                #
                # str() y no .isoformat(): `maniobras` es managed=False y ya hubo
                # una columna que el modelo declaraba DateField siendo TEXT en la
                # base (ver fecha_entrega_mercancia, mas abajo). str() da
                # 'YYYY-MM-DD' con un date y deja la cadena igual si algun dia
                # resulta ser texto; isoformat() reventaria sobre un str y se
                # llevaria por delante todo el endpoint.
                'fecha_pis':   str(m.fecha_pis or ''),
                # Texto libre: en la base hay '14:00' y tambien '9:00'.
                'horario':     m.horario or '',
                'referencia':  m.referencia or '',
                'tipo_servicio': m.tipo_servicio or '',
                # RECOLECCIÓN EN PUERTO del reporte de viaje. Va aquí y no en el
                # navegador para que la regla viva en UN sitio: es la misma que
                # aplica _crear_reportes_del_folio al abrirlo solo. Es de la
                # maniobra y no del folio — `placas_pis` no se reparte.
                'recoleccion': _recoleccion_del_puerto(m, propias=placas_propias),
                'dos_operadores': dos_operadores,
                # La carga viaja EN CRUDO, las dos columnas tal cual, y el reparto
                # lo hace cargaDeParte() en el front con `parte`. Es a propósito:
                # los registros anteriores a la 0035 guardan los dos contenedores
                # dentro de la primera columna ("20 - 40 / DC - HC") y partirlos
                # aquí exigiría duplicar en Python el partidor que ya vive —y ya
                # está probado— en utils/dobleValor.mjs. Dos copias de esa regla
                # es justo como se separan con el tiempo.
                'tipo':        m.tipo or '',
                'peso':        str(m.peso) if m.peso is not None else '',
                'contenedor':  m.contenedor or '',
                'tipo_2':       m.tipo_2 or '',
                'peso_2':       str(m.peso_2) if m.peso_2 is not None else '',
                'contenedor_2': m.contenedor_2 or '',
                # Fecha de entrega de la maniobra. OJO: el modelo dice DateField
                # pero la columna REAL es TEXT (la tabla es managed=False, así que
                # cambiar el modelo nunca alteró el esquema — ver schema.sql y la
                # 0001). Llega ya como 'YYYY-MM-DD', que es justo lo que espera el
                # front; str() la deja igual y seguiría valiendo si algún día la
                # columna pasara a ser date de verdad. Nada de .isoformat(): sobre
                # un str revienta y se lleva por delante todo el endpoint.
                # Vacía si la maniobra aún no la tiene: entonces el gasto la deja
                # en blanco y se elige a mano.
                'fecha_entrega_mercancia': str(m.fecha_entrega_mercancia or ''),
                # Cliente del registro (autollenado de la Carta Porte). El nombre
                # sale del catálogo cuando hay FK, así que un cliente renombrado
                # allí se refleja aquí; `m.cliente` es el respaldo de los viejos.
                # cliente_id viaja para que el ClienteSelector del modal sepa CUÁL
                # homónimo está puesto (si no, elegir el otro parece "el mismo").
                'cliente_id':        m.cliente_fk_id,
                'cliente_nombre':    (cliente.nombre_cliente if cliente else m.cliente) or '',
                'cliente_domicilio': (cliente.domicilio if cliente else '') or '',
                'cliente_colonia':   (cliente.colonia   if cliente else '') or '',
                'cliente_ciudad':    (cliente.ciudad    if cliente else '') or '',
                # Fechas del viaje. Van aquí para que la torre de control pueda
                # acomodar sus bolitas al elegir el folio, sin una segunda
                # petición. Vacías si la maniobra aún no las tiene — entonces la
                # torre no acomoda nada y las bolitas se colocan a mano.
                'ruta_inicio': m.ruta_inicio.isoformat() if m.ruta_inicio else '',
                # El DIA de ruta_inicio, ya resuelto en la hora de operacion: es
                # la FECHA con la que nace el reporte. Se manda calculado para
                # que el que se abre a mano precargue lo MISMO que el que abre
                # solo el folio, sin repetir la regla en el navegador.
                'fecha_ruta_inicio': (_fecha_de_ruta_inicio(m).isoformat()
                                      if m.ruta_inicio else ''),
                'ruta_fin':    m.ruta_fin.isoformat() if m.ruta_fin else '',
            }

            if ofrecer(m.folio, m.unidad):
                tracto = tractos.get(m.unidad)
                data.append({
                    **comun,
                    'folio':       m.folio,
                    # El CCP es de cada operador: la remisión del documento se
                    # compone como "folio / ccp", así que va emparejado al folio.
                    'ccp':         m.ccp or '',
                    # Operador, unidad y remolques del registro (autollenado de documentos)
                    'operador':    m.asignacion_operador_status or '',      # nombre del operador asignado
                    # El coordinador SÍ es de cada folio: va con su unidad.
                    'coordinador': (tracto.coordinador if tracto else '') or '',
                    'placas':      m.unidad or '',                          # placas del tracto asignado
                    'tipo_unidad': (tracto.unidad if tracto else '') or '', # Tipo de Unidad
                    'anio':        str(tracto.anio) if tracto and tracto.anio is not None else '',  # Modelo
                    'remolque_1':  m.remolque or '',
                    'remolque_2':  m.remolque_2 or '',
                    # Con dos operadores este folio se queda SOLO con el primer
                    # contenedor; con uno solo se lleva los dos y el desplegable
                    # 1/2/Los dos decide (por defecto, los dos).
                    'parte': '1' if dos_operadores else 'ambos',
                })

            if ofrecer(m.folio_2, m.unidad_2):
                tracto_2 = tractos.get(m.unidad_2)
                data.append({
                    **comun,
                    'folio':       m.folio_2,
                    'ccp':         m.ccp_2 or '',
                    'operador':    m.operador_2 or '',
                    'coordinador': (tracto_2.coordinador if tracto_2 else '') or '',
                    'placas':      m.unidad_2 or '',
                    'tipo_unidad': (tracto_2.unidad if tracto_2 else '') or '',
                    'anio':        str(tracto_2.anio) if tracto_2 and tracto_2.anio is not None else '',
                    'remolque_1':  m.remolque_3 or '',
                    'remolque_2':  m.remolque_4 or '',
                    # El folio del segundo operador se lleva el segundo contenedor,
                    # esté guardado en su columna o todavía dentro de la primera.
                    'parte': '2',
                })
        # Un Full da dos filas y cada folio se asignó cuando fuera: cada fila va
        # por la fecha de SU folio. sort es estable: sin fecha, el orden de arriba.
        fechas = {(m.id, m.folio): m.folio_asignado_en for m in maniobras}
        fechas.update({(m.id, m.folio_2): m.folio_2_asignado_en for m in maniobras})
        nunca = datetime.min.replace(tzinfo=dt_timezone.utc)
        data.sort(key=lambda f: fechas.get((f['id'], f['folio'])) or nunca, reverse=True)
        return Response(data)

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)


class CustomTokenObtainPairView(TokenObtainPairView):

    # Devuelve access + refresh con 'role' y 'username' en el payload.
    serializer_class = CustomTokenObtainPairSerializer

    def post(self, request, *args, **kwargs):
        # El serializer valida credenciales + MFA + equipo de confianza, y deja
        # dicho en sus atributos qué hacer con la cookie. Aquí, que es donde se
        # puede tocar la respuesta HTTP, se emite o se borra.
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)   # 401 si fallan credenciales/MFA
        respuesta = Response(serializer.validated_data, status=status.HTTP_200_OK)

        token = getattr(serializer, 'cookie_confianza_a_emitir', None)
        if token:
            respuesta.set_cookie(
                confianza.COOKIE_CONFIANZA, token,
                max_age=DIAS_CONFIANZA * 24 * 60 * 60,   # ventana absoluta, = a la de BD
                httponly=True,
                secure=not settings.DEBUG,               # en dev sobre http se puede probar
                samesite='Strict',                       # mismo origen (SWA + backend enlazado)
                path='/api/login/',                      # solo viaja al login (decisión 15)
            )

        return respuesta


def _cerrar_todas_las_sesiones(user):
    """Mete en la blacklist todos los refresh vigentes del usuario. No se puede
    apuntar solo a la sesión del equipo perdido —los refresh no están ligados al
    dispositivo— así que se cierran todas (decisión 13). Corre bajo el rol
    estándar: la 0018 le dio SELECT en outstanding + INSERT en blacklisted."""
    from django.utils import timezone
    from rest_framework_simplejwt.token_blacklist.models import (
        OutstandingToken, BlacklistedToken,
    )
    for ot in OutstandingToken.objects.filter(user=user, expires_at__gt=timezone.now()):
        BlacklistedToken.objects.get_or_create(token=ot)


class DispositivoConfianzaViewSet(viewsets.ViewSet):
    """Equipos de confianza del propio usuario: listar y revocar.

    El queryset se ata a request.user, así que nadie ve ni revoca los de otro
    (la restricción es aquí, no en RLS, igual que en toda la app — decisión A1).
    El alta NO está aquí: un equipo se marca de confianza al iniciar sesión con
    la casilla, nunca por este endpoint.
    """
    permission_classes = [IsAuthenticated]

    def _propios_vigentes(self, request):
        from django.utils import timezone
        return DispositivoConfianza.objects.filter(
            usuario=request.user,
            revocado_en__isnull=True,
            expira_en__gt=timezone.now(),
        )

    def list(self, request):
        datos = DispositivoConfianzaSerializer(
            self._propios_vigentes(request), many=True
        ).data
        return Response(datos)

    @action(detail=True, methods=['post'])
    def revocar(self, request, pk=None):
        from django.utils import timezone
        disp = self._propios_vigentes(request).filter(pk=pk).first()
        if disp is None:
            return Response({'detail': 'No encontrado.'},
                            status=status.HTTP_404_NOT_FOUND)
        disp.revocado_en = timezone.now()
        disp.save(update_fields=['revocado_en'])
        _cerrar_todas_las_sesiones(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
class GastoViewSet(CambiosMixin, viewsets.ModelViewSet):
    # select_related evita el N+1 que dispara GastoSerializer.folio
    # (source='maniobra.folio') al serializar cada fila. El orden real lo pone
    # get_queryset(); este order_by es solo la red de seguridad de DRF.
    queryset = Gasto.objects.select_related('maniobra').all().order_by('-id')
    serializer_class = GastoSerializer

    def get_queryset(self):
        """Los gastos, de la fecha de entrega mas nueva a la mas vieja.

        `gastos.fecha_entrega_mercancia` NO es una fecha en la base: es varchar
        y hoy convive en DOS formatos, el ISO que escribe el DatePicker
        ('2026-08-29') y el 'DD/MM/YYYY' que quedo de cuando se tecleaba a mano.
        Ordenar la columna tal cual seria ordenar texto: '21/06/2026' saldria
        despues de '20/10/2026' —manda el dia— y los dos formatos se
        intercalarian entre si. Por eso se ordena por una clave normalizada a
        ISO, que en texto ya ordena como fecha.

        Lo que no case con ninguno de los dos formatos ('' , '200', textos
        sueltos) vale NULL y sale ARRIBA con nulls_first (usuario, 2026-11-13):
        casi siempre es el gasto recien nacido al asignar el folio, que aun no
        tiene fecha de entrega y es justo el que hay que capturar.

        Se normaliza al LEER y no se toca el dato guardado: reescribir la columna
        cambiaria lo que ve el usuario en filas que nadie pidio tocar. El id
        desempata para que la paginacion de 60 en 60 no repita ni se salte filas.

        ponytail: la clave se calcula al vuelo en cada consulta, sin indice.
        Son cientos de filas; si algun dia son cientos de miles, el camino es
        normalizar la columna a DATE de una vez.
        """
        clave_fecha = Case(
            When(fecha_entrega_mercancia__regex=r'^\d{4}-\d{2}-\d{2}$',
                 then=F('fecha_entrega_mercancia')),
            When(fecha_entrega_mercancia__regex=r'^\d{2}/\d{2}/\d{4}$',
                 then=Concat(Substr('fecha_entrega_mercancia', 7, 4), Value('-'),
                             Substr('fecha_entrega_mercancia', 4, 2), Value('-'),
                             Substr('fecha_entrega_mercancia', 1, 2))),
            default=None,
            output_field=CharField(),
        )
        return (super().get_queryset()
                .annotate(fecha_orden=clave_fecha)
                .order_by(F('fecha_orden').desc(nulls_first=True), '-id'))

    def create(self, request, *args, **kwargs):
        # El UNIQUE de maniobra_id ya lo rechaza, pero como {"maniobra": [...]} en
        # ingles, y el front solo enseña `detail`. Casi siempre es el gasto que
        # nacio solo al asignar el folio y esta arriba de la lista, sin fecha.
        maniobra_id = str(request.data.get('maniobra') or '')
        if maniobra_id.isdigit() and Gasto.objects.filter(maniobra_id=maniobra_id).exists():
            return Response({'detail': (
                'Ese folio ya tiene su gasto. Búscalo en la lista: si no tiene '
                'fecha de entrega, aparece arriba.')}, status=400)
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        maniobra_id = self.request.data.get('maniobra')
        if not maniobra_id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'maniobra': 'Este campo es requerido.'})
        try:
            maniobra = Maniobra.objects.get(id=maniobra_id)
        except Maniobra.DoesNotExist:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'maniobra': f'No existe una maniobra con id {maniobra_id}.'})
        usuario = getattr(self.request.user, 'username', '') or ''
        serializer.save(maniobra=maniobra, created_by=usuario, updated_by=usuario)

    def perform_update(self, serializer):
        # En update no tocamos la maniobra, solo los campos del gasto
        usuario = getattr(self.request.user, 'username', '') or ''
        serializer.save(updated_by=usuario)

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)

class VacioViewSet(CambiosMixin, AuditoriaMixin, viewsets.ModelViewSet):
    queryset = Vacio.objects.all().order_by("-id")
    serializer_class = VacioSerializer
    throttle_classes = [UserRateThrottle, AnonRateThrottle]
    # ?status=pendiente|entregado filtra en el backend (la página de Vacíos tiene
    # scroll infinito paginado: filtrar en cliente solo cubriría lo ya cargado).
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    # `reprogramado` alimenta la vista REPROGRAMADOS (?reprogramado=true). Va como
    # filtro propio y no como un valor de ?status porque es un estado paralelo:
    # un vacío entregado puede estar reprogramado.
    filterset_fields = ["status", "reprogramado"]
    ordering_fields = ["id"]
    ordering = ["-id"]

    def create(self, request, *args, **kwargs):
        es_valido, mensaje = _validar_operador_vigente(request.data.get('operador', ''))
        if not es_valido:
            return Response({'detail': mensaje}, status=400)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        operador = request.data.get('operador', None)
        if operador is not None:
            es_valido, mensaje = _validar_operador_vigente(operador)
            if not es_valido:
                return Response({'detail': mensaje}, status=400)
        return super().update(request, *args, **kwargs)

    # El Regreso del reporte de viaje (¿maniobra de vacío?, patio, cita) sale
    # de aquí: al tocar el vacío se vuelve a guardar el reporte de su viaje, y
    # ReporteViaje.save() lo recalcula.
    def perform_create(self, serializer):
        super().perform_create(serializer)
        _refrescar_regreso(serializer.instance.maniobra)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        _refrescar_regreso(serializer.instance.maniobra)

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)


def _refrescar_regreso(maniobra):
    if maniobra is None:
        return
    for reporte in ReporteViaje.objects.filter(
            folio__in=[f.strip() for f in (maniobra.folio, maniobra.folio_2) if (f or '').strip()]):
        reporte.save()

class EmpleadoViewSet(viewsets.ModelViewSet):
    queryset = Empleado.objects.all().order_by("-id")
    serializer_class = EmpleadoSerializer
    throttle_classes = [UserRateThrottle, AnonRateThrottle]
    filter_backends = [OrderingFilter]
    ordering_fields = ["id"]
    ordering = ["id"]

    def get_queryset(self):
        """?cargo= filtra por cargo (lo usa el selector de Coordinador en Vacíos).

        Mismo patrón que UnidadTerceroViewSet con ?transportista. En el servidor y
        no en el cliente porque la lista va paginada: filtrando en el navegador
        solo se mirarían los 60 primeros empleados.

        iexact y no exact: el cargo se guarda como texto en `empleados` (tabla
        managed=False) y una mayúscula de más escrita a mano dejaría al empleado
        fuera del desplegable sin que nadie entienda por qué.
        """
        cargo = self.request.query_params.get('cargo')
        qs = super().get_queryset()
        return qs.filter(cargo__iexact=cargo) if cargo else qs

    def perform_update(self, serializer):
        # El trigger del historial puede quitar la salida (reingreso): se relee
        # para no contestar con la que mando el formulario.
        serializer.save().refresh_from_db(fields=['fecha_salida'])

    def perform_create(self, serializer):
        serializer.save().refresh_from_db(fields=['fecha_salida'])

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)

class PatioViewSet(viewsets.ModelViewSet):
    queryset = Patio.objects.all()
    serializer_class = PatioSerializer
    throttle_classes = [UserRateThrottle, AnonRateThrottle]
    filter_backends = [OrderingFilter]
    ordering = ["nombre"]

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)


class ClienteViewSet(viewsets.ModelViewSet):
    queryset = Cliente.objects.all()
    serializer_class = ClienteSerializer
    throttle_classes = [UserRateThrottle, AnonRateThrottle]
    filter_backends = [OrderingFilter]
    ordering = ['nombre_cliente']

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)


class ClientePrincipalViewSet(viewsets.ModelViewSet):
    # Sin paginar: son los clientes de la empresa, decenas, y el desplegable de
    # Direcciones los necesita todos.
    queryset               = ClientePrincipal.objects.all()
    serializer_class       = ClientePrincipalSerializer
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]
    pagination_class       = None

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response({'detail': 'No tienes permisos para eliminar registros.'}, status=403)
        return super().destroy(request, *args, **kwargs)


class OrigenViewSet(viewsets.ModelViewSet):
    queryset = Origen.objects.all()
    serializer_class = OrigenSerializer
    throttle_classes = [UserRateThrottle, AnonRateThrottle]
    filter_backends = [OrderingFilter]
    ordering = ['ciudad']

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)


class DestinoViewSet(viewsets.ModelViewSet):
    queryset = Destino.objects.all()
    serializer_class = DestinoSerializer
    throttle_classes = [UserRateThrottle, AnonRateThrottle]
    filter_backends = [OrderingFilter]
    ordering = ['ciudad']

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)


class MovimientoLocalViewSet(AuditoriaMixin, viewsets.ModelViewSet):
    queryset               = MovimientoLocal.objects.all()
    serializer_class       = MovimientoLocalSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]
    filter_backends        = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields       = ['status']
    search_fields          = ['operador', 'movimiento', 'unidad', 'contenedor']
    ordering_fields        = ['fecha', 'id']
    ordering               = ['-id']

    def create(self, request, *args, **kwargs):
        es_valido, mensaje = _validar_operador_vigente(request.data.get('operador', ''))
        if not es_valido:
            return Response({'detail': mensaje}, status=400)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        operador = request.data.get('operador', None)
        if operador is not None:
            es_valido, mensaje = _validar_operador_vigente(operador)
            if not es_valido:
                return Response({'detail': mensaje}, status=400)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar registros.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)


class TransportistaViewSet(viewsets.ModelViewSet):
    queryset               = Transportista.objects.all()
    serializer_class       = TransportistaSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response({'detail': 'No tienes permisos para eliminar registros.'}, status=403)
        return super().destroy(request, *args, **kwargs)


class CargoViewSet(viewsets.ModelViewSet):
    queryset               = Cargo.objects.all()
    serializer_class       = CargoSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response({'detail': 'No tienes permisos para eliminar registros.'}, status=403)
        return super().destroy(request, *args, **kwargs)


class UnidadTerceroViewSet(viewsets.ModelViewSet):
    queryset               = UnidadTercero.objects.all()
    serializer_class       = UnidadTerceroSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def get_queryset(self):
        t = self.request.query_params.get('transportista')
        return super().get_queryset().filter(transportista=t) if t else super().get_queryset()

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response({'detail': 'No tienes permisos para eliminar registros.'}, status=403)
        return super().destroy(request, *args, **kwargs)


class OperadorTerceroViewSet(viewsets.ModelViewSet):
    queryset               = OperadorTercero.objects.all()
    serializer_class       = OperadorTerceroSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def get_queryset(self):
        t = self.request.query_params.get('transportista')
        return super().get_queryset().filter(transportista=t) if t else super().get_queryset()

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response({'detail': 'No tienes permisos para eliminar registros.'}, status=403)
        return super().destroy(request, *args, **kwargs)


class PendienteViewSet(mixins.ListModelMixin,
                        mixins.CreateModelMixin,
                        mixins.UpdateModelMixin,
                        mixins.DestroyModelMixin,
                        viewsets.GenericViewSet):
    """Listas de pendientes de los cinco tableros.

    Se borran a mano y NO caducan solos (decidido con el usuario el 2026-08-25;
    antes se iban a las 28 horas y el borrado no existía para nadie). El DELETE
    lo puede usar cualquier usuario autenticado, sin candado de admin: un
    pendiente es una nota de una lista compartida, no un registro de negocio con
    historia que perder, igual que soltar una unidad en la torre de control.

    Sin `retrieve`: nadie pide un pendiente suelto, la página los trae todos.

    ponytail: el borrado es definitivo y esta tabla no lleva auditoría, así que
    no queda rastro de quién borró qué. Si algún día importa, es el mismo bloque
    de created_by/updated_by que ya llevan Maniobra, Gasto y Vacio.
    """
    queryset               = Pendiente.objects.all()
    serializer_class       = PendienteSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]
    # Sin paginar: son cinco tableros y el front los necesita TODOS de una vez
    # para repartirlos. Con el PAGE_SIZE=60 global, los tableros de abajo se
    # quedarían a medias sin avisar.
    pagination_class       = None


class TorreControlViewSet(viewsets.ModelViewSet):
    """Las bolitas ocupadas del tablero de la torre de control.

    Una fila es una unidad ocupada; la ausencia de fila es la unidad libre. Por
    eso las cuatro operaciones son de uso normal y ninguna está reservada:
    colocar es POST, mover es PATCH de `fecha` y soltar en UNIDADES LIBRES es
    DELETE. Aquí borrar no es destruir un registro de negocio —no hay historia
    que perder— sino devolver una unidad a disponible, así que no lleva el
    candado de admin de los catálogos: el tablero lo maneja quien opera.
    """
    queryset               = TorreControl.objects.select_related('tracto')
    serializer_class       = TorreControlSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]
    # Sin paginar: el tablero deduce las unidades libres restando las ocupadas,
    # así que una lista a medias inventaría unidades libres que no lo están. Con
    # el tope de la tabla (nº de tractos × 2) nunca se acerca al PAGE_SIZE=60.
    pagination_class       = None


class TorreFolioViewSet(mixins.ListModelMixin,
                        mixins.DestroyModelMixin,
                        viewsets.GenericViewSet):
    """Qué folio lleva cada unidad en la torre de control.

    Sin `update`: reasignar es un POST que sustituye. Y sin `retrieve`: la torre
    siempre las quiere todas de una vez para pintar su tabla.
    """
    queryset               = TorreFolio.objects.select_related('tracto')
    serializer_class       = TorreFolioSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]
    # Sin paginar: son como mucho tantas filas como tractos.
    pagination_class       = None

    def create(self, request, *args, **kwargs):
        """Asigna un folio a una unidad, sustituyendo el que tuviera.

        Es un upsert y no un "borra y crea" desde el frontend a propósito: dos
        peticiones dejarían una ventana en la que la unidad no tiene folio y
        otro usuario podría llevarse el suyo.
        """
        tracto_id = request.data.get('tracto')
        folio     = (request.data.get('folio') or '').strip()
        if not tracto_id or not folio:
            return Response({'detail': 'Faltan la unidad o el folio.'}, status=400)

        tracto = Tracto.objects.filter(id=tracto_id).first()
        if tracto is None:
            return Response({'detail': 'Unidad desconocida.'}, status=400)

        # Un folio asignado queda bloqueado para las demás unidades. El error
        # dice CUÁL lo tiene: "ya está asignado" a secas obliga a ir a buscarlo.
        ocupado = TorreFolio.objects.filter(folio=folio).exclude(tracto=tracto).first()
        if ocupado is not None:
            return Response(
                {'detail': f'El folio {folio} ya está asignado a {ocupado.tracto.no_eco}.'},
                status=400,
            )

        with transaction.atomic():
            TorreFolio.objects.filter(tracto=tracto).delete()
            asignacion = TorreFolio.objects.create(tracto=tracto, folio=folio)

        return Response(TorreFolioSerializer(asignacion).data, status=201)


class CostoExtraViewSet(viewsets.ModelViewSet):
    """Catálogo de costos extra (Finanzas → Costos extra).

    Borrado solo para admin, igual que el resto de catálogos. Doble candado: el
    403 de aquí y, por debajo, el rol de Postgres — los no-admin corren con el
    alias `standard`, que no tiene DELETE sobre esta tabla (migración 0038).
    """
    queryset               = CostoExtra.objects.all()
    serializer_class       = CostoExtraSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # Dar de alta o editar es de Finanzas (admin y CARGOS_FINANZAS, usuario
        # 2026-10-14). Leer sigue abierto: el selector de Maniobras lo usa.
        if self.action in ('create', 'update', 'partial_update') and not puede_finanzas(request.user):
            raise PermissionDenied('Costos extra es solo para Finanzas.')

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response({'detail': 'No tienes permisos para eliminar registros.'}, status=403)
        return super().destroy(request, *args, **kwargs)


class FolioViewSet(viewsets.ModelViewSet):
    queryset               = Folio.objects.all()
    serializer_class       = FolioSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]
    filter_backends        = [DjangoFilterBackend]
    # 'codigo' lo usa Maniobras para localizar el id del folio que va a renombrar
    # al marcar/desmarcar un Full: sin él habria que descargarse la tabla entera
    # (sin paginar, crece 14 filas por lote) para sacar un id.
    filterset_fields       = ['tabla', 'codigo']
    # Sin paginar a propósito: Folio crece sin límite (14 filas por lote, para
    # siempre) y el frontend necesita SIEMPRE la lista completa de una tabla
    # para reconstruir los lotes en columnas. Con PAGE_SIZE=60 global, el
    # quinto lote (70 filas) perdería las últimas 10 en silencio.
    pagination_class       = None

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response({'detail': 'No tienes permisos para eliminar registros.'},
                            status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    # La pantalla de Folios es solo de admin_de_sistemas (usuario, 2026-10-14):
    # la tabla entera, los lotes a mano y la ASIGNACIÓN escrita a mano. Lo demás
    # sigue abierto porque lo usa Maniobras: `?codigo=` y el renombrado del
    # código al marcar un Full, y `disponibles`.
    def _solo_sistemas(self, request):
        if not admin_de_sistemas(request.user):
            raise PermissionDenied('Folios es solo para administradores de Sistemas.')

    def list(self, request, *args, **kwargs):
        if not request.query_params.get('codigo'):
            self._solo_sistemas(request)
        return super().list(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        # partial_update pasa por aquí también.
        if 'asignacion' in request.data:
            self._solo_sistemas(request)
        return super().update(request, *args, **kwargs)

    @action(detail=False, methods=['get'])
    def acceso(self, request):
        return Response({'ver': admin_de_sistemas(request.user)})

    def perform_update(self, serializer):
        """Renombrar un folio arrastra a la maniobra que lo tenía asignado.

        No hay FK entre Maniobra y Folio (la tabla `maniobras` es managed=False):
        el vínculo es el propio `codigo`, que es unique. Por eso al cambiarlo hay
        que reescribirlo también donde se usó, o la maniobra quedaría apuntando a
        un código que ya no existe. atomic() porque las dos escrituras son una
        sola operación; el alias sale del router (ver generar(), más abajo).
        """
        anterior = serializer.instance.codigo
        with transaction.atomic(using=get_db_alias()):
            folio = serializer.save()
            if folio.codigo != anterior:
                # La torre bloquea su folio con un `unique`, asi que hay que
                # mirar ANTES de escribir: si el codigo nuevo ya se lo tiene
                # asignado otra unidad, el UPDATE de abajo reventaria con un
                # IntegrityError que el usuario ve como un 500 sin motivo. El
                # atomic() deshace el save() de arriba, asi que el folio se queda
                # como estaba. Mismo mensaje que TorreFolioViewSet.create: dice
                # CUAL unidad lo tiene, o hay que ir a buscarla a mano.
                ocupado = TorreFolio.objects.filter(folio=folio.codigo).first()
                if ocupado is not None:
                    # values_list con JOIN se comeria una fila huerfana (la FK va
                    # con db_constraint=False), y entonces la colision pasaria
                    # desapercibida. Se resuelve el No. Eco aparte.
                    eco = (Tracto.objects.filter(pk=ocupado.tracto_id)
                           .values_list('no_eco', flat=True).first())
                    raise ValidationError({
                        'detail': f'No se puede renombrar a "{folio.codigo}": la torre '
                                  f'ya se lo tiene asignado a {eco or "otra unidad"}. '
                                  f'Quitaselo en la torre y repite.'
                    })

                # Las DOS columnas: un Full repartido gasta un folio por operador
                # y el renombrado puede caer en cualquiera de ellas. Dejar fuera
                # folio_2 deja esa maniobra apuntando a un codigo que ya no
                # existe, y disponibles() vuelve a ofrecer el numero como libre.
                # updated_at a mano: auto_now solo corre en save(), no en un
                # update() masivo. Sin esto el renombrado seria invisible para el
                # refresco automatico (CambiosMixin lee ese reloj) y las demas
                # pantallas seguirian mostrando el codigo viejo hasta un F5.
                ahora = timezone.now()
                Maniobra.objects.filter(folio=anterior).update(
                    folio=folio.codigo, updated_at=ahora)
                Maniobra.objects.filter(folio_2=anterior).update(
                    folio_2=folio.codigo, updated_at=ahora)
                # Y la torre. Es el UNICO vinculo entre el tablero y Maniobras:
                # sin esto, la fila se queda con el codigo viejo, get_servicio()
                # no encuentra la maniobra y la unidad aparece con su folio y sin
                # viaje. Antes era raro —renombrar era manual—, pero con el "-2"
                # automatico de los Full pasa en cada maniobra que se marca.
                TorreFolio.objects.filter(folio=anterior).update(folio=folio.codigo)

    @action(detail=False, methods=['get'], url_path='disponibles')
    def disponibles(self, request):
        """El siguiente folio de `tabla` que ninguna maniobra está usando.

        Alimenta el "Asignar folio" de la columna FOLIO en Maniobras: solo se
        ofrece el siguiente (usuario, 2026-10-14). Si ya no queda ninguno libre
        se genera aquí mismo el lote siguiente, así que hacia adelante los
        folios ya no se añaden a mano.
        """
        tabla = request.query_params.get('tabla')
        if tabla not in dict(Folio.TABLA_CHOICES):
            return Response({'detail': 'tabla inválida.'}, status=status.HTTP_400_BAD_REQUEST)
        # ?todos=1: TODOS los libres, para ponerle un folio viejo a una maniobra
        # que se captura tarde (usuario, 2026-10-28). Solo Sistemas; no genera
        # lote: el siguiente sale arriba con "Asignar folio".
        if request.query_params.get('todos'):
            self._solo_sistemas(request)
            return Response(FolioSerializer(self._libres(tabla), many=True).data)
        libre = self._libres(tabla).first()
        if libre is None:
            # using=get_db_alias(): ver generar(). El lock sobre la última fila
            # serializa dos aperturas a la vez; la segunda vuelve a mirar y ya
            # encuentra el lote que creó la primera.
            with transaction.atomic(using=get_db_alias()):
                ultimo = (Folio.objects.select_for_update()
                          .filter(tabla=tabla).order_by('-numero').first())
                libre = self._libres(tabla).first()
                if libre is None:
                    self._lote(tabla, ultimo.numero + 1 if ultimo else START_NUMERO[tabla])
                    libre = self._libres(tabla).first()
        return Response(FolioSerializer([libre] if libre else [], many=True).data)

    @staticmethod
    def _libres(tabla):

        # ponytail: "usado" se deriva de maniobras.folio/folio_2, sin columna de
        # estado — así vaciar o borrar una maniobra libera sus folios sola. Sin
        # índice en ninguna de las dos: es un scan por apertura del desplegable;
        # añadirlo si pesa.
        # Las DOS columnas cuentan: un Full repartido entre dos operadores gasta
        # un folio por operador, y omitir folio_2 aquí volvería a ofrecer como
        # libre uno ya asignado (mismo motivo que la validación del serializer).
        usados = [
            codigo
            for fila in Maniobra.objects.values_list('folio', 'folio_2')
            for codigo in fila
            if codigo
        ]
        # asignacion='' — un folio con algo escrito a mano en ASIGNACIÓN cuenta
        # como ocupado. Es la vía para cargar talonarios viejos (lotes anteriores)
        # y marcar los que ya se usaron fuera del sistema, sin columna de estado.
        # `asignacion` es blank/default='' y validate_asignacion normaliza null a
        # '', así que "vacío" siempre es '' y no hace falta mirar NULL.
        return (Folio.objects.filter(tabla=tabla, asignacion='')
                .exclude(codigo__in=usados)
                .order_by('numero'))

    @staticmethod
    def _lote(tabla, desde):
        """Los 14 folios desde `desde`. Las letras salen de LETRAS_CICLO por
        índice DENTRO del lote, así que todo lote empieza en F."""
        formato = FORMATO_CODIGO[tabla]
        return Folio.objects.bulk_create([
            Folio(tabla=tabla, numero=desde + i, letra=letra,
                  codigo=formato.format(letra=letra, numero=desde + i))
            for i, letra in enumerate(LETRAS_CICLO)
        ])

    @action(detail=False, methods=['post'], url_path='generar')
    def generar(self, request):
        """Genera un lote de 14 folios para `tabla`
        (body: {"tabla": "manzanillo"|"lazaro", "direccion": "anterior"?}).

        Sin `direccion` avanza: los 14 siguientes al número más alto. Con
        "anterior" retrocede: los 14 que preceden al más bajo, para cargar los
        talonarios que ya existían antes de que arrancara el sistema (Manzanillo
        empieza en 2279 y Lázaro en 323, sembrados por la migración 0031, así que
        sin esto todo lo anterior es inalcanzable).

        Las letras salen de LETRAS_CICLO por índice DENTRO del lote, así que un
        lote hacia atrás también empieza en F.

        Solo admin_de_sistemas desde el 2026-10-14: hacia adelante ya se
        generan solos (ver disponibles), así que a mano queda cargar talonarios
        viejos.
        """
        self._solo_sistemas(request)
        tabla = request.data.get('tabla')
        if tabla not in dict(Folio.TABLA_CHOICES):
            return Response({'detail': 'tabla inválida.'}, status=status.HTTP_400_BAD_REQUEST)
        hacia_atras = request.data.get('direccion') == 'anterior'

        # using=get_db_alias() NO es opcional: el router manda el ORM al alias
        # del hilo ('standard' en una petición normal), así que un atomic sobre
        # 'default' abriría la transacción en OTRA conexión y el
        # select_for_update de abajo correría en autocommit → 500. Es la misma
        # regresión que tumbó /api/login/ el 2026-07-23 (ver Serializers.py).
        with transaction.atomic(using=get_db_alias()):
            if hacia_atras:
                # Bloquea la fila MÁS BAJA, la que define dónde empieza el hueco
                # anterior — igual que la otra rama bloquea la más alta. Dos clics
                # simultáneos se serializan.
                primero = (Folio.objects.select_for_update()
                           .filter(tabla=tabla).order_by('numero').first())
                if primero is None:
                    return Response(
                        {'detail': 'No hay folios en esta tabla todavía: genera el primer lote antes de retroceder.'},
                        status=status.HTTP_400_BAD_REQUEST)
                siguiente = primero.numero - BATCH_SIZE
                if siguiente < 1:
                    return Response(
                        {'detail': 'No se puede retroceder más: el lote anterior caería por debajo de 1.'},
                        status=status.HTTP_400_BAD_REQUEST)
            else:
                # select_for_update sobre la última fila de esta tabla serializa
                # clics concurrentes de AÑADIR FOLIOS.
                ultimo = (Folio.objects.select_for_update()
                          .filter(tabla=tabla).order_by('-numero').first())
                # En producción la migración 0031 siembra el primer lote, así que
                # `ultimo` nunca es None; el fallback evita el 500 si alguien vacía
                # la tabla desde el admin (y es lo que hace arrancable el test, que
                # corre con las migraciones de `api` saltadas).
                siguiente = ultimo.numero + 1 if ultimo else START_NUMERO[tabla]
            creados = self._lote(tabla, siguiente)

        return Response(FolioSerializer(creados, many=True).data,
                        status=status.HTTP_201_CREATED)


class FotoRegistroViewSet(viewsets.ViewSet):
    """
    ViewSet para subir, ver y eliminar fotos de maniobras y vacíos.
    Las fotos se almacenan como bytes en PostgreSQL (BinaryField).
    Responde con base64 data URIs para que el frontend las renderice directamente.

    Endpoints:
      GET  /api/fotos/?tipo=maniobra&registro_id=123    → foto_1 y foto_2 en base64
      POST /api/fotos/subir/   multipart                → sube foto al slot 1 o 2
      DELETE /api/fotos/eliminar/?tipo=...&registro_id=...&slot=1  → elimina foto
    """

    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    ALLOWED_MIMES = {'image/jpeg', 'image/png', 'image/webp'}
    MAX_SIZE      = 2 * 1024 * 1024  # 2 MB

    # Documentos de los catalogos: {tipo: (modelo del registro, huecos que usa)}.
    # Son otra cosa que las fotos de trabajo: entran TAL CUAL —el navegador no los
    # recomprime— y admiten PDF, porque una tarjeta de circulacion recomprimida a
    # JPEG deja de servir de comprobante. Por eso su tope es otro: 10 MB, que es
    # lo que ocupa un escaneo de hoja completa a color.
    #
    # 'Permisos Full' usa los dos huecos —el permiso suele venir en dos hojas—;
    # el resto solo el primero, y pedir el 2 en esos es un 400.
    TIPOS_CATALOGO = {
        'tracto_tarjeta':  ('Tracto',   1),
        'tracto_full':     ('Tracto',   2),
        'tracto_fisico':   ('Tracto',   1),
        'tracto_humo':     ('Tracto',   1),
        'remolque_full':   ('Remolque', 2),
        'remolque_fisico': ('Remolque', 1),
    }
    MAX_SIZE_DOCUMENTO = 10 * 1024 * 1024  # 10 MB

    def _modelo_de(self, tipo):
        """El modelo al que cuelga cada tipo, para no dejar archivos huerfanos."""
        if tipo == 'maniobra':
            return Maniobra
        if tipo == 'vacio':
            return Vacio
        return {'Tracto': Tracto, 'Remolque': Remolque}[self.TIPOS_CATALOGO[tipo][0]]

    # ── Validadores de parámetros comunes ────────────────────────────────────

    def _validar_params(self, tipo, registro_id_raw, slot_raw=None):
        """
        Valida y convierte los parámetros comunes.
        Retorna (registro_id, slot, error_response) donde error_response es None si OK.
        """
        if tipo not in ('maniobra', 'vacio') and tipo not in self.TIPOS_CATALOGO:
            return None, None, Response(
                {'detail': 'tipo inválido.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            registro_id = int(registro_id_raw)
        except (TypeError, ValueError):
            return None, None, Response(
                {'detail': 'registro_id debe ser un número entero.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        slot = None
        if slot_raw is not None:
            # Los documentos de un solo hueco rechazan el 2: aceptarlo guardaria
            # el archivo donde la pantalla no lo ensena nunca.
            huecos = self.TIPOS_CATALOGO.get(tipo, (None, 2))[1]
            permitidos = (1, 2)[:huecos]
            try:
                slot = int(slot_raw)
                if slot not in permitidos:
                    raise ValueError
            except (TypeError, ValueError):
                return None, None, Response(
                    {'detail': 'slot debe ser %s.' % ' o '.join(str(n) for n in permitidos)},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        return registro_id, slot, None

    # ── GET /api/fotos/?tipo=maniobra&registro_id=123 ────────────────────────

    def list(self, request):
        tipo            = request.query_params.get('tipo', '')
        registro_id_raw = request.query_params.get('registro_id', '')

        registro_id, _, err = self._validar_params(tipo, registro_id_raw)
        if err:
            return err

        try:
            foto = FotoRegistro.objects.get(tipo=tipo, registro_id=registro_id)
        except FotoRegistro.DoesNotExist:
            return Response({'foto_1': None, 'foto_2': None})

        def a_base64(data, mime):
            if not data:
                return None
            b64 = base64.b64encode(bytes(data)).decode('utf-8')
            return f'data:{mime};base64,{b64}'

        return Response({
            'foto_1': a_base64(foto.foto_1, foto.foto_1_mime),
            'foto_2': a_base64(foto.foto_2, foto.foto_2_mime),
        })

    # ── POST /api/fotos/subir/ ───────────────────────────────────────────────

    @action(
        detail=False,
        methods=['post'],
        url_path='subir',
        parser_classes=[MultiPartParser, FormParser],
    )
    def subir(self, request):
        tipo            = request.data.get('tipo', '')
        registro_id_raw = request.data.get('registro_id', '')
        slot_raw        = request.data.get('slot', '')
        foto_file       = request.FILES.get('foto')

        registro_id, slot, err = self._validar_params(tipo, registro_id_raw, slot_raw)
        if err:
            return err

        # Evita archivos huérfanos: el registro al que cuelga debe existir.
        modelo = self._modelo_de(tipo)
        if not modelo.objects.filter(pk=registro_id).exists():
            return Response(
                {'detail': 'El registro indicado no existe.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not foto_file:
            return Response(
                {'detail': 'No se envió ningún archivo. Campo requerido: foto.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        es_documento = tipo in self.TIPOS_CATALOGO
        tope = self.MAX_SIZE_DOCUMENTO if es_documento else self.MAX_SIZE
        if foto_file.size > tope:
            return Response(
                {'detail': 'El archivo no puede superar %d MB.' % (tope // (1024 * 1024))},
                status=status.HTTP_400_BAD_REQUEST,
            )

        foto_bytes = foto_file.read()

        # Un PDF no pasa por Pillow, asi que se reconoce por su firma —igual que
        # las imagenes, por los BYTES y no por el content_type que fija el
        # cliente—. Solo en documentos: en una foto de maniobra no pinta nada.
        if es_documento and foto_bytes[:5] == b'%PDF-':
            return self._guardar(tipo, registro_id, slot, foto_bytes, 'application/pdf')

        # No confiar en content_type (lo fija el cliente): validar los bytes reales.
        try:
            imagen = Image.open(io.BytesIO(foto_bytes))
            formato_real = (imagen.format or '').upper()
            imagen.verify()
        except Exception:
            return Response(
                {'detail': 'El archivo no es una imagen válida.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        _FORMATO_A_MIME = {'JPEG': 'image/jpeg', 'PNG': 'image/png', 'WEBP': 'image/webp'}
        if formato_real not in _FORMATO_A_MIME:
            return Response(
                {'detail': 'Formato no permitido. Use %s.'
                           % ('PDF, JPG, PNG o WEBP' if es_documento else 'JPG, PNG o WEBP')},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return self._guardar(tipo, registro_id, slot, foto_bytes,
                             _FORMATO_A_MIME[formato_real])

    def _guardar(self, tipo, registro_id, slot, contenido, mime):
        registro, _ = FotoRegistro.objects.get_or_create(
            tipo=tipo,
            registro_id=registro_id,
        )

        if slot == 1:
            registro.foto_1      = contenido
            registro.foto_1_mime = mime
        else:
            registro.foto_2      = contenido
            registro.foto_2_mime = mime

        registro.save()

        return Response(
            {'detail': f'Archivo {slot} guardado correctamente.'},
            status=status.HTTP_200_OK,
        )

    # ── GET /api/fotos/catalogos/ ────────────────────────────────────────────

    @action(detail=False, methods=['get'], url_path='catalogos')
    def catalogos(self, request):
        """Que tractos y remolques YA tienen cada documento.

        Una sola consulta para toda la pantalla de Catalogos: preguntarlo fila a
        fila serian cuatro peticiones por tracto. Devuelve solo ids —los bytes se
        piden al abrir el documento—, asi que la respuesta sigue siendo corta
        aunque los archivos pesen 10 MB.
        """
        resultado = {tipo: [] for tipo in self.TIPOS_CATALOGO}
        filas = (FotoRegistro.objects
                 .filter(tipo__in=self.TIPOS_CATALOGO)
                 .values_list('tipo', 'registro_id'))
        for tipo, registro_id in filas:
            resultado[tipo].append(registro_id)
        return Response(resultado)

    # ── DELETE /api/fotos/eliminar/?tipo=...&registro_id=...&slot=1 ──────────

    @action(
        detail=False,
        methods=['delete'],
        url_path='eliminar',
    )
    def eliminar(self, request):
        if not request.user.is_staff:
            return Response(
                {'detail': 'No tienes permisos para eliminar fotos.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        tipo            = request.query_params.get('tipo', '')
        registro_id_raw = request.query_params.get('registro_id', '')
        slot_raw        = request.query_params.get('slot', '')

        registro_id, slot, err = self._validar_params(tipo, registro_id_raw, slot_raw)
        if err:
            return err

        try:
            registro = FotoRegistro.objects.get(tipo=tipo, registro_id=registro_id)
        except FotoRegistro.DoesNotExist:
            return Response(
                {'detail': 'No hay fotos para este registro.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if slot == 1:
            registro.foto_1      = None
            registro.foto_1_mime = None
        else:
            registro.foto_2      = None
            registro.foto_2_mime = None

        # Si ambas fotos quedaron vacías, eliminar la fila completa
        if not registro.foto_1 and not registro.foto_2:
            registro.delete()
        else:
            registro.save()

        return Response({'detail': f'Foto {slot} eliminada correctamente.'})


class DocumentoBitacoraSuenoView(APIView):
    """
    POST /api/documentos/bitacora-sueno/
    Recibe datos del formulario, llena la hoja 'BITACORA DE SUEÑO'
    del template Excel y devuelve el PDF generado.
    Requiere autenticación JWT.
    Todos los valores de texto se escriben en MAYÚSCULAS.
    """
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def post(self, request):
        # ── Leer datos del body (en MAYÚSCULAS para el Excel) ──────────────────
        operador    = request.data.get('operador', '').strip().upper()
        placas      = request.data.get('placas', '').strip().upper()
        remolque_1  = request.data.get('remolque_1', '').strip().upper()
        remolque_2  = request.data.get('remolque_2', '').strip().upper()
        folio       = request.data.get('folio', '').strip().upper()
        unidad      = request.data.get('unidad', '').strip().upper()    # tracto.unidad (Tipo de Unidad)
        anio        = request.data.get('anio', '').strip().upper()      # tracto.anio   (Modelo)
        origen      = request.data.get('origen', '').strip().upper()
        destino     = request.data.get('destino', '').strip().upper()
        fecha_salida  = request.data.get('fecha_salida', '').strip().upper()   # DD/MM/YYYY
        fecha_llegada = request.data.get('fecha_llegada', '').strip().upper()  # DD/MM/YYYY
        formato       = request.data.get('formato', 'pdf')

        # Anti-inyección de fórmulas (CWE-1236) en los textos que van a celdas.
        (operador, placas, remolque_1, remolque_2, folio, unidad, anio,
         origen, destino, fecha_salida, fecha_llegada) = map(_sin_formula, (
            operador, placas, remolque_1, remolque_2, folio, unidad, anio,
            origen, destino, fecha_salida, fecha_llegada))

        # ── Validación mínima ──────────────────────────────────────────────────
        if not placas:
            return Response({'detail': 'El campo placas es requerido.'}, status=400)

        # ── Construir valor concatenado (D9 y B11) ────────────────────────────
        concat_valor = _concat_placas_remolques(placas, remolque_1, remolque_2)

        # ── Abrir template y trabajar en directorio temporal ──────────────────
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                wb = load_workbook(str(_TEMPLATE_PATH))  # data_only=False → preserva fórmulas
                ws = wb['BITACORA DE SUEÑO']

                # Escribir valores en las celdas objetivo
                ws['L7']  = operador       # Nombre del operador
                ws['D9']  = concat_valor   # Vehículo / remolques (concatenado)
                ws['U9']  = folio          # CTA Porte (folio)
                ws['B11'] = concat_valor   # Placas (mismo concatenado — vinculado a CTA PORT via fórmula existente)
                ws['O11'] = unidad         # Tipo de Unidad
                ws['X11'] = anio           # Modelo (año)
                ws['E13'] = origen         # Origen del viaje
                ws['P13'] = destino        # Destino del viaje
                ws['E15'] = fecha_salida   # Fecha de salida (DD/MM/YYYY)
                ws['O15'] = fecha_llegada  # Fecha de llegada (DD/MM/YYYY)
                # NOTA: D33 tiene la fórmula '=L7' — se deja intacta.

                # Eliminar las otras hojas para exportar solo BITÁCORA DE SUEÑO
                for nombre_hoja in [n for n in wb.sheetnames if n != 'BITACORA DE SUEÑO']:
                    del wb[nombre_hoja]

                return _responder_documento(wb, tmp_dir, 'bitacora_sueno', formato)

        except FileNotFoundError:
            return Response(
                {'detail': 'No se encontró el template Excel. Contacte al administrador.'},
                status=500,
            )
        except subprocess.TimeoutExpired:
            return Response(
                {'detail': 'La conversión a PDF tardó demasiado. Intente de nuevo.'},
                status=500,
            )
        except Exception:
            logger.exception("Error inesperado al generar Bitácora de Sueño")
            return Response(
                {'detail': 'No se pudo generar el documento. Contacte al administrador.'},
                status=500,
            )


class DocumentoCtaPortView(APIView):
    """
    POST /api/documentos/cta-port/
    Recibe datos del formulario, llena la hoja 'CTA PORT FRABA CONTAINER'
    del template Excel y devuelve el PDF generado.
    Requiere autenticación JWT.
    Todos los valores de texto se escriben en MAYÚSCULAS.
    """
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def post(self, request):
        return _generar_pdf_cta_port(
            request.data, _TEMPLATE_PATH, 'cta_port.pdf',
            request.data.get('formato', 'pdf'),
        )


class DocumentoCtaPortTercerosView(APIView):
    """
    POST /api/documentos/cta-port-terceros/
    Genera el PDF de Carta Porte para transportistas Terceros, usando el
    template CTA_PTE_TERCEROS_FORMATO.xlsx. Comparte exactamente el mismo
    mapeo de celdas y la misma lógica de negocio que DocumentoCtaPortView
    (ver _generar_pdf_cta_port). No genera Bitácora de Gastos.
    Requiere autenticación JWT.
    Todos los valores de texto se escriben en MAYÚSCULAS.
    """
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def post(self, request):
        return _generar_pdf_cta_port(
            request.data, _TEMPLATE_PATH_TERCEROS, 'cta_port_terceros.pdf',
            request.data.get('formato', 'pdf'),
        )


class DocumentoBitacoraGastosView(APIView):
    """
    POST /api/documentos/bitacora-gastos/
    Recibe los mismos datos que DocumentoCtaPortView más `total_gastos`.
    Llena la hoja 'BITACORA GASTOS' del template con valores directos
    (anulando las fórmulas cruzadas que apuntan a CTA PORT FRABA CONTAINER).
    Devuelve el PDF de BITACORA GASTOS.
    Requiere autenticación JWT.
    """
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def post(self, request):
        # ── Leer datos del body ────────────────────────────────────────────────
        # Datos compartidos con CTA PORT (vienen del mismo formulario)
        operador   = request.data.get('operador',   '').strip()
        placas     = request.data.get('placas',     '').strip()
        remolque_1 = request.data.get('remolque_1', '').strip()
        remolque_2 = request.data.get('remolque_2', '').strip()
        peso_raw   = request.data.get('peso',       '')
        destino    = request.data.get('destino',    '').strip()

        # Campo exclusivo de BITACORA GASTOS
        total_gastos_raw = request.data.get('total_gastos', '')
        formato          = request.data.get('formato', 'pdf')

        # Anti-inyección de fórmulas (CWE-1236). peso/total_gastos se parsean como número.
        operador, placas, remolque_1, remolque_2, destino = map(
            _sin_formula, (operador, placas, remolque_1, remolque_2, destino))

        # ── Validación ────────────────────────────────────────────────────────
        if not total_gastos_raw and total_gastos_raw != 0:
            return Response(
                {'detail': 'El campo Total de Gastos es requerido.'},
                status=400,
            )

        try:
            total_gastos = float(str(total_gastos_raw).replace(',', ''))
        except (ValueError, TypeError):
            return Response(
                {'detail': 'Total de Gastos debe ser un número válido.'},
                status=400,
            )

        # ── Valores derivados ──────────────────────────────────────────────────
        # I2: mismo concatenado de placas/remolques que va en F23 de CTA PORT
        concat_placas = _concat_placas_remolques(placas, remolque_1, remolque_2)

        # I3: peso numérico (suma las cantidades separadas por '-', igual que
        # la celda F17 de CTA PORT). '' cuando no hay valor numérico → se
        # normaliza a 0.0 para la lógica de escritura de abajo.
        peso_valor = _sumar_peso(peso_raw) or 0.0

        # ── Abrir template y trabajar en directorio temporal ──────────────────
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                wb = load_workbook(str(_TEMPLATE_PATH))  # preserva fórmulas y formatos
                ws = wb['BITACORA GASTOS']

                # B2 (=TODAY()) — NO SE TOCA. LibreOffice resuelve la fórmula.

                # I2 (merged I2:L2): Unidad / Placas
                # Anula la fórmula ='CTA PORT FRABA CONTAINER'!F23
                ws['I2'] = concat_placas

                # B3 (merged B3:G3): Nombre del conductor
                # Anula la fórmula ='CTA PORT FRABA CONTAINER'!C23
                ws['B3'] = operador

                # I3 (merged I3:L3): Peso
                # Anula la fórmula =SUM('CTA PORT FRABA CONTAINER'!F17:F19)
                ws['I3'] = peso_valor if peso_valor != 0.0 else ''

                # B4 (merged B4:G4): Destino
                # Anula la fórmula ='CTA PORT FRABA CONTAINER'!G6
                ws['B4'] = destino

                # I4 (merged I4:L4): Total de Gastos
                # La celda ya tiene formato de dinero "$"#,##0 en el template.
                # openpyxl preserva el formato al cargar; solo se escribe el número.
                ws['I4'] = total_gastos

                # Eliminar las otras hojas para exportar solo BITACORA GASTOS
                for nombre_hoja in [n for n in wb.sheetnames if n != 'BITACORA GASTOS']:
                    del wb[nombre_hoja]

                return _responder_documento(wb, tmp_dir, 'bitacora_gastos', formato)

        except FileNotFoundError:
            return Response(
                {'detail': 'No se encontró el template Excel. Contacte al administrador.'},
                status=500,
            )
        except subprocess.TimeoutExpired:
            return Response(
                {'detail': 'La conversión a PDF tardó demasiado. Intente de nuevo.'},
                status=500,
            )
        except Exception:
            logger.exception("Error inesperado al generar Bitácora de Gastos")
            return Response(
                {'detail': 'No se pudo generar el documento. Contacte al administrador.'},
                status=500,
            )


# ── Reporte de vacios pendientes por coordinador ─────────────────────────────
# Nueve columnas, en el mismo orden y con las mismas etiquetas que la tabla de
# Vacios (COLUMNAS en src/pages/VaciosPage.jsx): el reporte es la lista que ya se
# ve en pantalla, para llevarsela impresa. De la tabla se quedan fuera Entrego,
# Cita, CD, y ademas Reprogramado, Fecha Reprogramacion y Status EIR, que el
# usuario quito para que lo que si sale quepa mas grande.
#
# El tercer valor es el ancho de la columna. Suman a proposito casi el ancho
# util del folio apaisado: la hoja se escala para caber en UNA pagina (nunca se
# agranda), asi que unas columnas estrechas dejarian la tabla en una esquina con
# la letra diminuta. Anchas, el escalado sale cerca del 100% y se lee.
_COLUMNAS_REPORTE_VACIOS = (
    # Contenedor y las dos fechas van holgadas a proposito: son valores que NO
    # pueden partirse en dos lineas ('TCNU731524' / '0' no es un contenedor, y
    # '28/08/202' / '6' no es una fecha). El resto son varias palabras y parten
    # bien, asi que se les da lo justo: cada unidad de ancho que se ahorra es
    # menos encogido de la hoja, y por tanto letra mas grande en TODA la tabla.
    ('contenedor',                 'Contenedor',           18),
    ('tipo_contenedor',            'Tipo',                  8),
    ('patio',                      'Patio',                20),
    ('fecha_maniobra',             'Fecha Maniobra',       16),
    # Va entre las dos fechas, igual que en la tabla. Mas ancha que ellas
    # porque lleva la hora detras.
    ('cita',                       'Cita',                 20),
    ('fecha_entrega',              'Fecha Entrega',        16),
    ('fecha_notificacion_cliente', 'Comentarios',          24),
    ('status',                     'Status',               12),
    ('coordinador',                'Coordinador',          24),
    ('operador',                   'OP del Viaje',         24),
)

# Las MISMAS etiquetas que pinta el selector del frontend (VACIO_STATUSES en
# VacioStatusSelector.jsx). El papel tiene que decir lo mismo que la pantalla:
# en la base viven en minusculas.
_ETIQUETAS_STATUS_VACIO = {'pendiente': 'Pendiente', 'entregado': 'Entregado'}


def _mapa_de_patios():
    """El catalogo de patios como {NOMBRE NORMALIZADO: con_cita}.

    En MAYUSCULAS y sin espacios de sobra porque `vacios.patio` guarda el
    NOMBRE del patio y no un enlace al catalogo: es el unico cruce que hay, y
    una diferencia de mayusculas diria "cita abierta" en un patio que si la
    exige. Mismo mapa que arma la pantalla (utils/citaAbierta.mjs).
    """
    return {(nombre or '').strip().upper(): con_cita
            for nombre, con_cita in Patio.objects.values_list('nombre', 'con_cita')}


def _celda_reporte_vacios(vacio, campo, patios=None):
    """El valor de una columna, tal y como se lee en la tabla de Vacios."""
    valor = getattr(vacio, campo)
    if campo == 'status':
        return _ETIQUETAS_STATUS_VACIO.get(valor, valor or '')
    # CITA ABIERTA: el patio que no exige hora recibe cuando se llegue. Es un
    # dato derivado del catalogo —no se guarda en el vacio—, el mismo que pinta
    # la pantalla (utils/citaAbierta.mjs), y solo rellena el hueco: una hora
    # escrita a mano gana.
    #
    # Solo se afirma de los patios que ESTAN en el catalogo. `vacios.patio`
    # arrastra nombres sueltos del historico ('CIMA', 'CIMA ASIPONA', 'SSA 9 PM
    # 25 NOV'): de esos no se sabe si piden hora, y marcarlos en Catalogos no
    # los alcanzaria nunca porque el cruce es por nombre exacto.
    if campo == 'cita' and valor is None:
        patio = (patios or {}).get((vacio.patio or '').strip().upper())
        return 'CITA ABIERTA' if patio is False else ''
    # datetime ANTES que date, que es su clase padre: la cita lleva hora y se
    # imprime en la hora de operacion, no en el UTC en que se guarda.
    if isinstance(valor, datetime):
        return _fecha_hora_doc(valor)
    if isinstance(valor, date):
        return valor.strftime('%d/%m/%Y')
    return _sin_formula(valor or '')


def _nombre_ascii(texto: str) -> str:
    """Sin acentos y sin ñ, para el nombre del fichero.

    La cabecera Content-Disposition se codifica en latin-1: un nombre con un
    caracter fuera de esa tabla tumbaria la respuesta ENTERA con un
    UnicodeEncodeError, y seria por el nombre del archivo, no por el reporte.
    """
    import unicodedata
    limpio = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode()
    return re.sub(r'[^A-Za-z0-9 _-]', '', limpio).strip() or 'COORDINADOR'


# Azul de la marca (--primary-blue del frontend) para la fila de titulos, y el
# gris de las filas alternas, que es lo que hace legible en papel una tabla de
# 12 columnas.
_AZUL_REPORTE = '1D4ED8'
_GRIS_REPORTE = 'F4F7FB'
_LINEA_REPORTE = 'D0D7E2'

# Fila donde van los titulos de las columnas. Encima quedan el titulo, el
# coordinador, la fecha y una en blanco.
_FILA_TITULOS_REPORTE = 5


def _workbook_reporte_vacios(vacios, coordinador):
    """La hoja del reporte, ya montada. Aparte de la vista para poder generar un
    PDF de muestra sin base de datos (ver smoke_pdf.py)."""
    borde = Side(style='thin', color=_LINEA_REPORTE)
    recuadro = Border(left=borde, right=borde, top=borde, bottom=borde)

    wb = Workbook()
    ws = wb.active
    ws.title = 'VACIOS PENDIENTES'

    # Apaisado y encogido a UN folio de ancho: 12 columnas no caben de otra
    # forma, y partirlas entre dos hojas rompe la lectura de la fila. A lo alto
    # se parte en las hojas que hagan falta.
    ws.page_setup.orientation = 'landscape'
    # UNA sola pagina, a lo ancho y a lo alto (decision del usuario). El escalado
    # de Excel/LibreOffice solo ENCOGE, nunca agranda, asi que "lo mas grande
    # posible" no lo da este ajuste: lo dan las columnas anchas y la letra
    # grande de abajo, que llenan el folio para que el encogido salga minimo.
    #
    # Ojo al limite, MEDIDO: con 15 vacios la tabla sale a tamaño completo; con
    # 45 sigue cabiendo en la hoja pero encogida a menos de la mitad, y como el
    # escalado es uniforme tambien se estrecha y deja media hoja en blanco. Si
    # algun coordinador llega a acumular tantos pendientes, fitToHeight = 0
    # devuelve la lista a varias hojas con la letra intacta.
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    # Margenes al minimo: cada decima de pulgada que se quita es ancho que gana
    # la tabla, y con el encogido eso es letra mas grande.
    ws.page_margins = PageMargins(left=0.2, right=0.2, top=0.25, bottom=0.25)
    # Por si algun dia vuelve a haber mas de una hoja (ver fitToHeight): la
    # cabecera se repite, que sin titulos la segunda no se sabe leer.
    ws.print_title_rows = f'1:{_FILA_TITULOS_REPORTE}'

    ws['A1'] = 'REPORTE DE VACÍOS PENDIENTES'
    ws['A1'].font = Font(size=20, bold=True, color='1F2937')
    ws['A2'] = f'Coordinador: {_sin_formula(coordinador)}'
    ws['A2'].font = Font(size=15, bold=True, color=_AZUL_REPORTE)
    ws['A3'] = (f'Generado: {date.today().strftime("%d/%m/%Y")}'
                f'   ·   {len(vacios)} vacío(s) pendiente(s)')
    ws['A3'].font = Font(size=11, color='6B7280')

    for columna, (_campo, etiqueta, ancho) in enumerate(
            _COLUMNAS_REPORTE_VACIOS, start=1):
        celda = ws.cell(row=_FILA_TITULOS_REPORTE, column=columna, value=etiqueta)
        celda.font = Font(bold=True, color='FFFFFF', size=14)
        celda.fill = PatternFill('solid', fgColor=_AZUL_REPORTE)
        celda.alignment = Alignment(horizontal='center', vertical='center',
                                    wrap_text=True)
        celda.border = recuadro
        ws.column_dimensions[celda.column_letter].width = ancho
    ws.row_dimensions[_FILA_TITULOS_REPORTE].height = 32

    # Una sola consulta para toda la hoja: el catalogo de patios es corto y no
    # cambia mientras se genera el reporte.
    patios = _mapa_de_patios()

    for i, vacio in enumerate(vacios):
        fila = _FILA_TITULOS_REPORTE + 1 + i
        for columna, (campo, _etiqueta, _ancho) in enumerate(
                _COLUMNAS_REPORTE_VACIOS, start=1):
            celda = ws.cell(row=fila, column=columna,
                            value=_celda_reporte_vacios(vacio, campo, patios))
            celda.font = Font(size=13)
            celda.alignment = Alignment(vertical='center', wrap_text=True)
            celda.border = recuadro
            if i % 2:
                celda.fill = PatternFill('solid', fgColor=_GRIS_REPORTE)

    # Solo se nota al abrir el .xlsx; en el PDF manda print_title_rows.
    ws.freeze_panes = ws.cell(row=_FILA_TITULOS_REPORTE + 1, column=1)
    return wb


class DocumentoReporteVaciosView(APIView):
    """
    POST /api/documentos/reporte-vacios/
    Body: {"coordinador": "<nombre>", "formato": "pdf"|"excel"}

    Los vacios PENDIENTES de ese coordinador, en una lista con el mismo aspecto
    que la tabla de Vacios. Devuelve el PDF (o el .xlsx si se pide 'excel',
    igual que el resto de documentos).

    SIN template, al reves que los otros cuatro documentos: aqui el numero de
    filas es el que sea, y un formato con celdas fijas no vale para una lista.
    Requiere autenticacion JWT.
    """
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def post(self, request):
        coordinador = str(request.data.get('coordinador') or '').strip()
        formato = request.data.get('formato', 'pdf')

        if not coordinador:
            return Response({'detail': 'Elige un coordinador.'}, status=400)

        # iexact: `empleados` y `vacios` son managed=False y el coordinador se
        # guarda como texto, no como FK. Una mayuscula de mas devolveria un
        # reporte vacio sin que se entienda por que.
        vacios = list(
            Vacio.objects.filter(status='pendiente', coordinador__iexact=coordinador)
            .order_by('-id')                      # el mismo orden que la tabla
        )
        if not vacios:
            return Response(
                {'detail': f'{coordinador} no tiene vacíos pendientes.'}, status=400,
            )

        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                return _responder_documento(
                    _workbook_reporte_vacios(vacios, coordinador), tmp_dir,
                    f'REPORTE VACIOS {_nombre_ascii(coordinador)}', formato,
                )

        except subprocess.TimeoutExpired:
            return Response(
                {'detail': 'La conversión a PDF tardó demasiado. Intente de nuevo.'},
                status=500,
            )
        except Exception:
            logger.exception("Error inesperado al generar el Reporte de Vacíos")
            return Response(
                {'detail': 'No se pudo generar el documento. Contacte al administrador.'},
                status=500,
            )


# ── Estado de cuenta (usuario, 2026-10-21) ──────────────────────────────────
# El formato es el de docs/planes/codigo_estados_de_cuenta.html (rama main):
# cabecera, cliente, resumen, tabla de facturas y totales. Colores de ese diseño.
_VERDE_EDC, _TINTA_EDC, _GRIS_EDC = '12685B', '17332F', '526A60'
_FONDO_EDC, _LINEA_EDC = 'EDF2ED', 'DCE4DC'
_ESTATUS_EDC = {  # etiqueta, fondo, letra (los "badge" del diseño)
    'vencida':    ('Vencida', 'FAE7E1', '8A2C18'),
    'por_vencer': ('Por vencer', 'FFF0CA', '765008'),
    'en_tiempo':  ('En tiempo', 'E1F2EB', '146049'),
}
_COLUMNAS_EDC = [('Número de factura', 13), ('Concepto', 16), ('Descripción', 44),
                 ('Saldo', 15), ('Fecha de emisión', 12), ('Fecha de vencimiento', 12),
                 ('Estatus de la factura', 13)]
_DINERO_EDC = '"$"#,##0.00'
_LOGO_EDC = settings.BASE_DIR / 'api' / 'documentos' / 'logo_fraba.png'


def _fecha_larga(d):
    return f'{d.day} de {_MESES_ES[d.month].lower()} de {d.year}'


def _workbook_estado_cuenta(cliente, empresa, filas, corte):
    """El estado de cuenta, ya montado. `filas` son las de cuentas_por_cobrar()
    de ese cliente y esa empresa: solo facturas activas SIN fecha de cobro."""
    linea = Side(style='thin', color=_LINEA_EDC)
    recuadro = Border(left=linea, right=linea, top=linea, bottom=linea)
    raya = Side(style='medium', color=_VERDE_EDC)
    ultima = len(_COLUMNAS_EDC)

    wb = Workbook()
    ws = wb.active
    ws.title = 'ESTADO DE CUENTA'
    # Vertical, a un folio de ancho; a lo alto, las hojas que hagan falta.
    ws.page_setup.orientation = 'portrait'
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_margins = PageMargins(left=0.4, right=0.4, top=0.5, bottom=0.5)
    ws.sheet_view.showGridLines = False
    for i, (_, ancho) in enumerate(_COLUMNAS_EDC, start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = ancho

    def poner(fila, col, valor, hasta=None, **estilo):
        if hasta:
            ws.merge_cells(start_row=fila, start_column=col, end_row=fila, end_column=hasta)
        celda = ws.cell(row=fila, column=col, value=valor)
        for clave, v in estilo.items():
            setattr(celda, clave, v)
        return celda

    # Cabecera: logo y, debajo, la empresa que factura a la izquierda; título y
    # fecha de corte a la derecha. El logo de Fraba, solo en los de Fraba
    # (usuario, 2026-10-21).
    derecha = Alignment(horizontal='right', vertical='center')
    if empresa == 'fraba':
        logo = XLImage(_LOGO_EDC)
        logo.width, logo.height = 103, 60   # 226x132 a escala
        ws.add_image(logo, 'A1')
        ws.row_dimensions[1].height = 48    # puntos: los 60 px del logo y un margen
    poner(1, 5, 'Estado de cuenta', hasta=ultima, alignment=Alignment(horizontal='right', vertical='bottom'),
          font=Font(size=20, bold=True, color=_TINTA_EDC))
    poner(2, 1, dict(Factura.EMPRESAS)[empresa].upper(), hasta=3,
          font=Font(size=13, bold=True, color=_VERDE_EDC))
    poner(2, 5, f'Fecha de corte: {_fecha_larga(corte)}', hasta=ultima, alignment=derecha,
          font=Font(size=10, color=_GRIS_EDC))
    for col in range(1, ultima + 1):
        ws.cell(row=2, column=col).border = Border(bottom=raya)

    poner(4, 1, 'CLIENTE', font=Font(size=9, bold=True, color=_VERDE_EDC))
    poner(5, 1, _sin_formula(cliente.nombre), hasta=ultima,
          font=Font(size=15, bold=True, color=_TINTA_EDC))
    poner(6, 1, dict(Factura.EMPRESAS)[empresa], font=Font(size=10, color=_GRIS_EDC))

    # Resumen. Sin "Saldo anterior" ni "Pagos o abonos" del diseño: aquí solo
    # entran facturas sin cobrar, así que los dos serían siempre $0.
    total = sum(Decimal(f['saldo']) for f in filas)
    vencido = sum(Decimal(f['saldo']) for f in filas if f['estatus'] == 'vencida')
    for (col, hasta), (rotulo, valor, formato) in zip(
            ((1, 2), (3, 3), (4, ultima)),
            (('Facturas pendientes', len(filas), '0'),
             ('Saldo vencido', vencido, _DINERO_EDC),
             ('Saldo total', total, _DINERO_EDC))):
        caja = PatternFill('solid', fgColor=_FONDO_EDC)
        poner(8, col, rotulo, hasta=hasta if hasta > col else None, fill=caja,
              font=Font(size=9, color=_GRIS_EDC))
        poner(9, col, valor, hasta=hasta if hasta > col else None, fill=caja,
              number_format=formato, alignment=Alignment(horizontal='left'),
              font=Font(size=13, bold=True, color=_TINTA_EDC))

    # Tabla de facturas.
    titulos = 11
    for col, (rotulo, _) in enumerate(_COLUMNAS_EDC, start=1):
        poner(titulos, col, rotulo.upper(), border=recuadro,
              fill=PatternFill('solid', fgColor=_FONDO_EDC),
              font=Font(size=8, bold=True, color=_GRIS_EDC),
              alignment=Alignment(vertical='center', wrap_text=True))
    ws.row_dimensions[titulos].height = 28
    ws.print_title_rows = f'{titulos}:{titulos}'  # se repite en cada hoja

    texto = Alignment(vertical='top', wrap_text=True)
    for i, f in enumerate(filas, start=titulos + 1):
        etiqueta, fondo, letra = _ESTATUS_EDC[f['estatus']]
        valores = (f"{f['serie']} {f['folio']}", _sin_formula(f['no_identificacion']),
                   _sin_formula(f['descripcion']), Decimal(f['saldo']),
                   f['fecha_emision'], f['vencimiento'], etiqueta)
        for col, valor in enumerate(valores, start=1):
            celda = poner(i, col, valor, border=recuadro, alignment=texto,
                          font=Font(size=9, color=_TINTA_EDC))
            if col == 4:
                celda.number_format = _DINERO_EDC
            elif col in (5, 6):
                celda.number_format = 'dd/mm/yyyy'
            elif col == 7:
                celda.fill = PatternFill('solid', fgColor=fondo)
                celda.font = Font(size=9, bold=True, color=letra)

    # Totales, abajo a la derecha.
    fila = titulos + len(filas) + 2
    for rotulo, valor, negrita in (('Total vencido', vencido, False),
                                   ('Saldo total pendiente', total, True)):
        poner(fila, 5, rotulo, hasta=6, font=Font(size=10, bold=negrita, color=_TINTA_EDC))
        poner(fila, ultima, valor, number_format=_DINERO_EDC, alignment=derecha,
              font=Font(size=10, bold=True, color=_TINTA_EDC))
        fila += 1
    for col in range(5, ultima + 1):
        ws.cell(row=fila - 2, column=col).border = Border(top=raya)

    poner(fila + 2, 1, f'Documento generado con fecha de corte {_fecha_larga(corte)}.',
          hasta=ultima, font=Font(size=8, color=_GRIS_EDC))
    return wb


class DocumentoEstadoCuentaView(APIView):
    """
    POST /api/documentos/estado-cuenta/
    Body: {"cliente": <id de ClientePrincipal>, "empresa": "fraba"|"soluciones",
           "formato": "pdf"|"excel"}

    Las facturas SIN COBRAR (activa y sin fecha de cobro) de ese cliente y esa
    empresa, vencidas o no. Pagada = con fecha de cobro en Facturación (usuario,
    2026-10-21; puede cambiar). Solo Finanzas.
    """
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def post(self, request):
        if not puede_finanzas(request.user):
            raise PermissionDenied('Finanzas es solo para dirección, comercial y administradores.')
        empresa = request.data.get('empresa')
        if empresa not in dict(Factura.EMPRESAS):
            return Response({'detail': 'Empresa no válida.'}, status=400)
        try:
            cliente = ClientePrincipal.objects.get(pk=int(request.data.get('cliente')))
        except (TypeError, ValueError, ClientePrincipal.DoesNotExist):
            return Response({'detail': 'Cliente no válido.'}, status=400)

        corte = datetime.now(_ZONA_OPERACION).date()
        filas = [f for f in cuentas_por_cobrar(corte)['facturas']
                 if f['cliente_principal_id'] == cliente.id and f['empresa'] == empresa]
        if not filas:
            return Response({'detail': f'{cliente.nombre} no tiene facturas pendientes '
                                       f'de {dict(Factura.EMPRESAS)[empresa]}.'}, status=400)
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                return _responder_documento(
                    _workbook_estado_cuenta(cliente, empresa, filas, corte), tmp_dir,
                    f'ESTADO DE CUENTA {_nombre_ascii(cliente.nombre)} '
                    f'{empresa.upper()} {corte:%d-%m-%Y}',
                    request.data.get('formato', 'pdf'),
                )
        except subprocess.TimeoutExpired:
            return Response(
                {'detail': 'La conversión a PDF tardó demasiado. Intente de nuevo.'},
                status=500,
            )
        except Exception:
            logger.exception("Error inesperado al generar el Estado de cuenta")
            return Response(
                {'detail': 'No se pudo generar el documento. Contacte al administrador.'},
                status=500,
            )


class AlertasVencimientoView(APIView):
    """
    GET /api/alertas-vencimiento/
    Devuelve lo que está por vencer, ordenado por fecha ascendente. Visible para
    todos los usuarios autenticados sin distinción de rol.

    Cada vencimiento avisa con la antelación que le sirve a quien lo renueva, y
    por eso no hay un plazo único: la licencia y los Permisos Full con un mes, la
    póliza con dos semanas, y la Físico Mecánica y el Humo SIN antelación —esos
    aparecen el día que vencen y se quedan hasta que se renueve la fecha—.
    """
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    # (campo del modelo, tipo de alerta, días de antelación) de los vencimientos
    # de tracto y remolque. La etiqueta que se lee la pone el frontend
    # (AlertaVencimiento.jsx): aquí solo viaja el tipo.
    #
    # `None` es "sin antelación": no avisa antes de tiempo, aparece el día del
    # vencimiento y se queda mientras la fecha siga pasada. Es lo que pidió el
    # usuario para la Físico Mecánica y el Humo, y por eso esas dos son las
    # únicas alertas del sistema que hablan de algo YA vencido.
    TRAMITES_TRACTO = [
        ('fecha_vencimiento_permisos_full',   'permisos_full_tracto',   30),
        ('fecha_vencimiento_fisico_mecanica', 'fisico_mecanica_tracto', None),
        ('fecha_vencimiento_humo',            'humo',                   None),
    ]
    TRAMITES_REMOLQUE = [
        ('fecha_vencimiento_permisos_full',   'permisos_full_remolque',   30),
        ('fecha_vencimiento_fisico_mecanica', 'fisico_mecanica_remolque', None),
    ]

    def get(self, request):
        from datetime import timedelta
        hoy = date.today()
        limite_licencia = hoy + timedelta(days=30)   # licencias: 1 mes
        limite_poliza   = hoy + timedelta(days=14)   # pólizas: 2 semanas

        choferes_por_vencer = Chofer.objects.filter(
            fecha_vencimiento_licencia__isnull=False,
            fecha_vencimiento_licencia__gte=hoy,
            fecha_vencimiento_licencia__lte=limite_licencia,
        ).values('nombre', 'fecha_vencimiento_licencia')

        tractos_por_vencer = Tracto.objects.filter(
            fecha_vencimiento_poliza__isnull=False,
            fecha_vencimiento_poliza__gte=hoy,
            fecha_vencimiento_poliza__lte=limite_poliza,
        ).values('unidad', 'anio', 'placas', 'fecha_vencimiento_poliza')

        alertas = []

        for c in choferes_por_vencer:
            alertas.append({
                'tipo':      'licencia',
                'nombre':    c['nombre'] or '(sin nombre)',
                'fecha':     c['fecha_vencimiento_licencia'].strftime('%d/%m/%Y'),
                'fecha_raw': c['fecha_vencimiento_licencia'].isoformat(),
            })

        for t in tractos_por_vencer:
            nombre_tracto = ' '.join(
                str(v) for v in (t['unidad'], t['anio'], t['placas']) if v
            ).strip()
            alertas.append({
                'tipo':      'poliza',
                'nombre':    nombre_tracto or '(sin datos)',
                'fecha':     t['fecha_vencimiento_poliza'].strftime('%d/%m/%Y'),
                'fecha_raw': t['fecha_vencimiento_poliza'].isoformat(),
            })

        # Permisos Full, Físico Mecánica y Humo, de tractos y de remolques. Un
        # bucle y no diez consultas escritas a mano: son el mismo aviso con otra
        # etiqueta, y así añadir uno nuevo es una línea en las listas de arriba.
        for modelo, tramites, campos_nombre in (
                (Tracto,   self.TRAMITES_TRACTO,   ('unidad', 'anio', 'placas')),
                (Remolque, self.TRAMITES_REMOLQUE, ('tipo', 'color', 'placas')),
        ):
            for campo, tipo, dias in tramites:
                filtro = {campo + '__isnull': False}
                if dias is None:
                    # Ya vencido, o vence hoy. Sin tope por abajo a propósito:
                    # una verificación caducada hace meses sigue siendo un camión
                    # que no debería estar circulando.
                    filtro[campo + '__lte'] = hoy
                else:
                    filtro[campo + '__gte'] = hoy
                    filtro[campo + '__lte'] = hoy + timedelta(days=dias)
                for fila in modelo.objects.filter(**filtro).values(campo, *campos_nombre):
                    nombre = ' '.join(
                        str(fila[c]) for c in campos_nombre if fila[c]
                    ).strip()
                    alertas.append({
                        'tipo':      tipo,
                        'nombre':    nombre or '(sin datos)',
                        'fecha':     fila[campo].strftime('%d/%m/%Y'),
                        'fecha_raw': fila[campo].isoformat(),
                    })

        # TAG ANAM: se captura la expedición y vence al año (usuario, 2026-10-30).
        # Avisa con el mes de la licencia. Se calcula aquí y no en el filtro: el
        # 29 de febrero no tiene "mismo día" al año siguiente.
        for t in Tracto.objects.filter(fecha_tag_anam__isnull=False).values(
                'fecha_tag_anam', 'unidad', 'anio', 'placas'):
            vence = _un_anio_despues(t['fecha_tag_anam'])
            if hoy <= vence <= limite_licencia:
                nombre = ' '.join(str(t[c]) for c in ('unidad', 'anio', 'placas') if t[c]).strip()
                alertas.append({
                    'tipo':      'tag_anam',
                    'nombre':    nombre or '(sin datos)',
                    'fecha':     vence.strftime('%d/%m/%Y'),
                    'fecha_raw': vence.isoformat(),
                })

        alertas.sort(key=lambda a: a['fecha_raw'])

        return Response(alertas)


def _un_anio_despues(dia):
    """El mismo día del año siguiente; el 29 de febrero pasa al 28."""
    try:
        return dia.replace(year=dia.year + 1)
    except ValueError:
        return dia.replace(year=dia.year + 1, day=28)



# ── Reporte de viaje: el documento ───────────────────────────────────────────
_TEMPLATE_REPORTE = (
    settings.BASE_DIR / 'api' / 'documentos' / 'templates' / 'REPORTE COORDINADORES.xlsx'
)

# Las horas se guardan en UTC (USE_TZ=True, TIME_ZONE='UTC') y el navegador las
# pinta en la del usuario. Este documento lo arma el SERVIDOR, así que hay que
# convertir aquí o el papel saldría seis horas corrido. tzdata está en
# requirements, así que ZoneInfo también funciona en Windows.
_ZONA_OPERACION = ZoneInfo('America/Mexico_City')


def _fecha_doc(valor):
    """Fecha suelta → DD/MM/YYYY. Cadena vacía si no hay."""
    return valor.strftime('%d/%m/%Y') if valor else ''


def _fecha_hora_doc(valor):
    """Instante → DD/MM/YYYY HH:MM en la hora de operación."""
    if not valor:
        return ''
    return timezone.localtime(valor, _ZONA_OPERACION).strftime('%d/%m/%Y %H:%M')


def _numero_doc(valor):
    """Los calculados llegan del serializer como cadena (ver get_total). En la
    hoja tienen que ser NÚMEROS o Excel no los suma."""
    return Decimal(valor) if valor not in (None, '') else ''


def _marcar_si_no(ws, celda, valor):
    """Escribe SI o NO encima de la etiqueta "SI / NO" que trae el papel.

    Sin contestar (None) la etiqueta se queda intacta, para rodearla a mano: es
    justo lo que distingue "no" de "todavía no se sabe" en un formato que se
    llena a lo largo de varios días.
    """
    if valor is not None:
        ws[celda] = 'SI' if valor else 'NO'


def _dejar_solo_la_elegida(ws, celda_si, celda_no, elegida_si):
    """Dos palabras impresas en celdas distintas (el SI/NO de estadías): se borra
    la que no aplica. Si no hay respuesta se dejan las dos, por el mismo motivo
    que en _marcar_si_no."""
    if elegida_si is not None:
        ws[celda_no if elegida_si else celda_si] = ''


def _marcar_casilla(ws, celda):
    """Una X en la casilla que sigue a la palabra impresa.

    RECOLECCIÓN EN PUERTO trae las dos opciones escritas (I3 PROPIO, K3 TERCERO)
    y una casilla detrás de cada una (J3, L3). Se marca la que toca y las dos
    palabras se quedan, que es como se llena el papel.
    """
    ws[celda] = 'X'


# La casilla de OPERADOR O TERCERO (I4:J4) mide unos 26.5 caracteres de ancho, y
# la plantilla le dio alto para DOS líneas (la fila 4 está a 30.75, el doble que
# las demás). Con el wrap_text que ya trae, un nombre normal cabe a tamaño
# completo repartido en dos renglones, que es como se lee mejor en el papel.
#
# ponytail: umbral fijo, medido sobre la plantilla — 2 líneas × ~26.5. Si alguien
# cambia el ancho de I/J o el alto de la fila 4, este número hay que rehacerlo.
_MAX_OPERADOR_EN_DOS_LINEAS = 53

# El doble del alto normal de la plantilla (16.5), o sea dos renglones.
_ALTO_FILA_OPERADOR = 33.0

# "¿CON CUÁNTO DIÉSEL LLEGÓ?" (D17:L17, ~140 caracteres de ancho, una línea).
_MAX_DIESEL_LLEGADA_EN_UNA_LINEA = 140


def _encoger_para_caber(ws, celda):
    """Último recurso: encoge la letra hasta que el texto quepa.

    Solo para lo que ni siquiera entra en las dos líneas que tiene la casilla.
    Hace falta porque una celda COMBINADA no autoajusta su alto —ni en Excel ni
    en LibreOffice—, así que un texto más largo de la cuenta se corta en silencio
    en vez de empujar la fila.

    shrinkToFit es incompatible con wrap_text, así que hay que apagarlo: por eso
    no se aplica siempre, o los nombres normales saldrían en una sola línea
    diminuta pudiendo salir en dos a tamaño completo.
    """
    actual = ws[celda].alignment
    ws[celda].alignment = Alignment(
        horizontal=actual.horizontal, vertical=actual.vertical,
        wrap_text=False, shrink_to_fit=True,
    )


def _ajustar_a_una_hoja(ws):
    """Una sola hoja, horizontal.

    El formato son 12 columnas anchas: en vertical no cabe a lo ancho, así que
    LibreOffice lo parte y saca una segunda página con el pico derecho, ilegible
    y sin encabezados.
    """
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.paperSize = ws.PAPERSIZE_LETTER
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    # fitToWidth/fitToHeight no hacen NADA sin este interruptor: el escalado a
    # página vive en <sheetPr><pageSetUpPr fitToPage="1"/>, no en <pageSetup>.
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    # Sin área de impresión, cualquier celda con formato fuera del formato
    # arrastraría una página en blanco detrás.
    ws.print_area = 'A1:L26'
    ws.page_margins = PageMargins(left=0.25, right=0.25, top=0.25, bottom=0.25,
                                  header=0, footer=0)
    # Doble alto en la fila de OPERADOR O TERCERO: la casilla I4:J4 mide unos
    # 26.5 caracteres y los nombres completos no caben en una línea. Con el
    # wrap_text que trae la plantilla, dos líneas los meten a tamaño completo.
    #
    # Va aquí y no en el .xlsx a propósito: es un requisito del documento, y en
    # el archivo se pierde en cuanto alguien lo reedita o lo reemplaza. Aquí lo
    # sujeta una prueba.
    ws.row_dimensions[4].height = _ALTO_FILA_OPERADOR


def _llenar_reporte_viaje(ws, reporte, datos):
    """Vuelca un ReporteViaje sobre la plantilla del papel.

    El mapa de celdas está en docs/planes/PLAN_REPORTE_COORDINADORES.md. Las
    etiquetas viven en una celda y el valor en la siguiente; donde hay celdas
    combinadas se escribe SIEMPRE en la esquina superior izquierda, que es la
    única que openpyxl deja tocar.

    `datos` es el serializer ya resuelto: de ahí salen KM TOTALES, RENDIMIENTO y
    el TOTAL de cada carga. La plantilla no trae fórmulas y el serializer es el
    único dueño de esos cálculos — recalcularlos aquí sería una segunda copia.
    """
    def escribir(celda, valor):
        # MAYÚSCULAS y anti-inyección de fórmulas, igual que en las cartas porte.
        ws[celda] = _sin_formula(_mayus(valor))

    # ── Identificación ──
    escribir('C2', _fecha_doc(reporte.fecha))
    escribir('G2', reporte.coordinador)
    escribir('J2', reporte.folio)
    # 'carga_suelta' → "CARGA SUELTA": el guion bajo es del modelo, no del papel.
    escribir('B3', (reporte.servicio or '').replace('_', ' '))
    escribir('E3', reporte.cliente)
    if reporte.recoleccion:
        _marcar_casilla(ws, 'J3' if reporte.recoleccion == 'propio' else 'L3')
    escribir('B4', reporte.origen)
    escribir('E4', reporte.destino)
    escribir('I4', reporte.operador)
    # El wrap_text de la plantilla reparte el nombre en las dos líneas de la
    # casilla. Solo lo que no cabe ni así se encoge.
    if len(reporte.operador or '') > _MAX_OPERADOR_EN_DOS_LINEAS:
        _encoger_para_caber(ws, 'I4')
    escribir('D5', _fecha_hora_doc(reporte.cita))
    escribir('I5', _fecha_hora_doc(reporte.salida_puerto))
    escribir('D6', _fecha_hora_doc(reporte.inicio_pactado))
    escribir('I6', _fecha_hora_doc(reporte.salida_real))

    # ── Información del viaje ──
    # "UNIDAD Y PORTAS" es una sola celda para tracto y remolques: se concatena
    # con el mismo helper que las cartas porte, para que el papel se lea igual.
    escribir('D8', _concat_placas_remolques(
        reporte.unidad or '', reporte.remolque_1 or '', reporte.remolque_2 or ''))
    escribir('H8', reporte.km_inicial if reporte.km_inicial is not None else '')
    escribir('K8', datos.get('km_totales') if datos.get('km_totales') is not None else '')
    escribir('D9', reporte.operador)
    escribir('H9', reporte.km_final if reporte.km_final is not None else '')
    escribir('K9', _numero_doc(datos.get('rendimiento')))
    escribir('D10', _fecha_hora_doc(reporte.llegada_cliente))
    escribir('I10', _fecha_hora_doc(reporte.descarga))

    # ── En trayecto: los cinco renglones del papel, fila 12 = orden 1 ──
    # De la sexta carga en adelante NO se imprime: la fila 17 ya es el diésel de llegada y
    # escribir ahí lo pisaria. Se capturan y cuentan para el total del diesel y
    # el rendimiento, que es para lo que se pidieron (usuario, 2026-08-25).
    por_orden = {c['orden']: c for c in datos.get('cargas', [])}
    for orden in range(1, CARGAS_EN_EL_PAPEL + 1):
        fila = 11 + orden
        carga = por_orden.get(orden)
        if not carga:
            continue
        # Todo por _numero_doc: estos valores llegan del serializer y ahí los
        # decimales son CADENA. Escribirlos tal cual dejaría celdas de texto que
        # el Excel no suma ni formatea.
        escribir(f'C{fila}', _numero_doc(carga.get('litros_diesel')))
        escribir(f'E{fila}', _numero_doc(carga.get('precio_litro')))
        escribir(f'G{fila}', _numero_doc(carga.get('total')))
        escribir(f'I{fila}', _numero_doc(carga.get('litros_urea')))
        escribir(f'K{fila}', _numero_doc(carga.get('total_urea')))

    # Texto libre y sin límite: si no cabe en la línea, se encoge.
    # ponytail: umbral fijo, ~140 caracteres miden D:L en la plantilla.
    escribir('D17', reporte.diesel_llegada)
    if len(reporte.diesel_llegada or '') > _MAX_DIESEL_LLEGADA_EN_UNA_LINEA:
        _encoger_para_caber(ws, 'D17')

    escribir('C18', reporte.litros_aceite if reporte.litros_aceite is not None else '')
    escribir('E18', reporte.precio_aceite if reporte.precio_aceite is not None else '')
    _marcar_si_no(ws, 'G18', reporte.reparacion)
    escribir('I18', reporte.reparacion_que)
    escribir('K18', reporte.reparacion_costo if reporte.reparacion_costo is not None else '')
    _marcar_si_no(ws, 'C19', reporte.rescate)
    escribir('G19', reporte.rescate_unidad)
    escribir('J19', reporte.rescate_operador)

    # ── Regreso ──
    escribir('E21', _fecha_hora_doc(reporte.llegada_manzanillo))
    # Tres respuestas: "N/A" pisa la etiqueta igual que SI / NO.
    if reporte.maniobra_vacio == 'no_aplica':
        ws['J21'] = 'N/A'
    else:
        _marcar_si_no(ws, 'J21', {'si': True, 'no': False}.get(reporte.maniobra_vacio))
    escribir('C22', reporte.patio_entrega)
    escribir('E22', _fecha_hora_doc(reporte.cita_vacio))
    escribir('H22', reporte.unidad_vacio)
    escribir('J22', reporte.operador_vacio)
    _dejar_solo_la_elegida(ws, 'E23', 'F23', reporte.estadias)
    escribir('I23', reporte.estadias_horas if reporte.estadias_horas is not None else '')

    # ── Pie. F26:L26 (el espacio de la firma) se deja vacío a propósito: se
    # firma en papel. ──
    escribir('A25', reporte.comentarios)


class ReporteViajeViewSet(viewsets.ModelViewSet):
    """Reportes de viaje de los coordinadores. Uno por folio.

    Sin candado de rol para leer, crear ni editar: lo llena y lo ve cualquier
    usuario autenticado (decisión del usuario, 2026-08-24). `destroy` sí se
    reserva a admin, como en el resto del proyecto — un reporte es un documento
    que se firma, y borrarlo no es una corrección, es tirar el registro.

    Paginado de 100 en 100 (usuario, 2026-11-20; el resto va a 60): a diferencia de Folios o Pendientes, esta
    tabla crece sin techo y la pantalla la recorre con buscador, no de una vez.

    `?folio=` para preguntar si un folio ya tiene reporte antes de abrir uno
    nuevo, y no descubrirlo con un 400 al guardar.
    """
    queryset               = ReporteViaje.objects.prefetch_related('cargas')
    serializer_class       = ReporteViajeSerializer
    pagination_class       = PaginaDeCien
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]
    filter_backends        = [DjangoFilterBackend, SearchFilter]
    filterset_fields       = ['folio']
    # ?search= en el servidor: el contador de la pantalla es el `count` de la
    # respuesta, y buscar solo en la página cargada lo dejaría mintiendo.
    search_fields          = ['folio', 'cliente', 'coordinador', 'operador', 'origen', 'destino']

    def list(self, request, *args, **kwargs):
        """Además de la página, `completos`: cuántos de TODOS los filtrados están
        al 100 % (usuario, 2026-10-12). Junto al `count`, para el contador."""
        respuesta = super().list(request, *args, **kwargs)
        if isinstance(respuesta.data, dict):
            # ponytail: avance de cada reporte en Python (cientos); con miles, guardar el % en columna.
            tipos = Tracto.tipos()
            respuesta.data['completos'] = sum(
                ReporteViaje.porcentaje(r.avance(tipos)) == 100
                for r in self.filter_queryset(self.get_queryset()))
        return respuesta

    def get_queryset(self):
        """?fecha= ?desde= ?hasta= ?mes= sobre la SALIDA REAL; ?coordinador=
        ?operador= ?ruta= exactos (usuario, 2026-10-12).

        salida_real es un instante y el día se cuenta en la hora de operación:
        con TIME_ZONE='UTC', un __date partiría en UTC y una salida a las 19:00
        caería en el día siguiente."""
        qs, p = super().get_queryset(), self.request.query_params
        if self.action != 'list':
            return qs

        def dia(clave):
            try:
                return date.fromisoformat(p[clave])
            except ValueError:
                raise ValidationError({'detail': f'{clave} va como AAAA-MM-DD.'})

        def instante(d):
            return datetime.combine(d, datetime.min.time(), tzinfo=_ZONA_OPERACION)

        un_dia = timedelta(days=1)
        if p.get('fecha'):
            d = dia('fecha')
            qs = qs.filter(salida_real__gte=instante(d), salida_real__lt=instante(d + un_dia))
        if p.get('desde'):
            qs = qs.filter(salida_real__gte=instante(dia('desde')))
        if p.get('hasta'):
            qs = qs.filter(salida_real__lt=instante(dia('hasta') + un_dia))
        if p.get('mes'):
            inicio, fin = _mes(p['mes'])
            qs = qs.filter(salida_real__gte=instante(inicio), salida_real__lt=instante(fin))
        for campo in ('coordinador', 'operador'):
            if p.get(campo):
                qs = qs.filter(**{f'{campo}__iexact': p[campo].strip()})
        if p.get('ruta'):
            qs = _por_ruta(qs, p['ruta'])
        return qs

    @action(detail=False, methods=['get'])
    def acceso(self, request):
        """Si quien pide ve el rendimiento del sistema: la pantalla lo calcula
        en vivo y necesita saber si pintarlo antes de guardar nada."""
        return Response({'rendimiento': ve_rendimiento(request.user)})

    @action(detail=False, methods=['get'])
    def opciones(self, request):
        """GET /api/reportes-viaje/opciones/ — los desplegables de filtro."""
        todos = ReporteViaje.objects.all()
        opciones = _opciones_filtro(todos, ['operador'])
        return Response({
            **opciones,
            'operadores': choferes_fraba(opciones['operadores']),
            'coordinadores': _opciones_filtro(todos, ['coordinador'])['operadores'],
        })

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return Response({'detail': 'No tienes permisos para eliminar reportes.'},
                            status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['get'], url_path='documento')
    def documento(self, request, pk=None):
        """GET /api/reportes-viaje/{id}/documento/?formato=excel|pdf

        Rellena la plantilla del papel con lo capturado y la devuelve para
        descargar. `formato=excel` entrega el .xlsx tal cual; cualquier otro
        valor lo pasa por LibreOffice y devuelve el PDF — el mismo camino que las
        cartas porte, con los mismos modos de fallo.

        GET y no POST como los demás documentos: aquí no se manda nada, se pide
        un reporte que ya está guardado.
        """
        reporte = self.get_object()
        datos   = self.get_serializer(reporte).data
        formato = request.query_params.get('formato', 'pdf')

        # El folio va en el nombre del archivo: se limpia por si un registro
        # viejo trae un folio de texto libre con barras, acentos o espacios.
        seguro = re.sub(r'[^A-Za-z0-9_-]+', '_', reporte.folio).strip('_') or 'reporte'

        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                wb = load_workbook(str(_TEMPLATE_REPORTE))
                # worksheets[0] y no wb['Table 1']: el nombre de la hoja es el que
                # traía el archivo original y renombrarla no debe tumbar esto.
                hoja = wb.worksheets[0]
                _llenar_reporte_viaje(hoja, reporte, datos)
                _ajustar_a_una_hoja(hoja)
                return _responder_documento(
                    wb, tmp_dir, f'reporte_viaje_{seguro}', formato)

        except FileNotFoundError:
            return Response(
                {'detail': 'No se encontró la plantilla del reporte. Contacte al administrador.'},
                status=500)
        except subprocess.TimeoutExpired:
            return Response(
                {'detail': 'La conversión a PDF tardó demasiado. Intente de nuevo.'},
                status=500)
        except Exception:
            logger.exception('Error inesperado al generar el reporte de viaje')
            return Response(
                {'detail': 'No se pudo generar el documento. Contacte al administrador.'},
                status=500)


# ── Nómina ───────────────────────────────────────────────────────────────────
# Sueldos, primas y finiquitos. Admin-only, y no solo aquí: la migración 0067
# NO otorga permisos al rol estándar sobre estas dos tablas, así que un usuario
# no-admin no puede leerlas ni aunque un fallo en una vista futura le dejara
# llegar. Es la misma línea del ADR-0014 (ingresos y utilidad solo para staff),
# apretada un punto más porque esto son nóminas.

class SoloAdminMixin:
    """403 para quien no sea staff, en cualquier método.

    Un solo sitio y no un `if` por acción: una vista con seis métodos y el
    candado en cinco es exactamente el agujero que nadie ve al revisarla.
    """
    authentication_classes = [JWTAuthentication]
    permission_classes     = [IsAuthenticated]
    throttle_classes       = [UserRateThrottle, AnonRateThrottle]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not request.user.is_staff:
            raise PermissionDenied('La nómina es solo para administradores.')


class NominaViewSet(SoloAdminMixin, viewsets.ViewSet):
    """La tabla de Nómina: el catálogo de empleados con lo que se les captura.

    Lista EMPLEADOS y no filas de nómina: quien todavía no tiene sueldo puesto
    tiene que salir igual, o no habría dónde escribírselo. A esos se les fabrica
    un NominaEmpleado en blanco, sin guardar nada — la fila real nace en el
    primer PATCH.

    Se direcciona por el ID DEL EMPLEADO y no por el de la fila: es el único que
    el frontend conoce siempre, y así no hay que crear nada antes de escribir.

    Sin paginar: son los empleados de la empresa, no una tabla que crezca sin
    techo, y la pantalla los enseña todos de una vez.
    """

    def _empleados(self):
        # select_related sobre el OneToOne inverso: sin él, una consulta por
        # empleado solo para saber si tiene fila.
        return Empleado.objects.select_related('nomina').all()

    @staticmethod
    def _fila(empleado):
        """La nómina de ese empleado, o una en blanco sin guardar."""
        return getattr(empleado, 'nomina', None) or NominaEmpleado(empleado=empleado)

    def list(self, request):
        filas = [self._fila(e) for e in self._empleados()]
        # Para DÍAS TOMADOS. Un año de aniversario empieza como mucho 366 días
        # atrás y acaba como mucho 366 adelante.
        hoy = date.today()
        vacaciones = defaultdict(list)
        for empleado_id, fecha in VacacionDia.objects.filter(
                fecha__gte=hoy - timedelta(days=366),
                fecha__lt=hoy + timedelta(days=366)).values_list('empleado_id', 'fecha'):
            vacaciones[empleado_id].append(fecha)
        return Response(NominaEmpleadoSerializer(
            filas, many=True, context={'vacaciones': vacaciones}).data)

    def partial_update(self, request, pk=None):
        """PATCH /api/nomina/{empleado_id}/ — captura sueldo, días o finiquito.

        get_or_create: la fila nace aquí, en la primera escritura. Es lo que
        permite que la tabla liste a todo el mundo sin haber creado antes una
        fila vacía por empleado.
        """
        empleado = Empleado.objects.filter(pk=pk).first()
        if empleado is None:
            return Response({'detail': 'Ese empleado no existe.'},
                            status=status.HTTP_404_NOT_FOUND)
        with transaction.atomic(using=get_db_alias()):
            fila, _ = NominaEmpleado.objects.get_or_create(empleado=empleado)
            antes = fila.sueldo
            serializer = NominaEmpleadoSerializer(fila, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            if fila.sueldo != antes:
                self._anotar_sueldo(empleado, fila.sueldo)
        return Response(serializer.data)

    @staticmethod
    def _anotar_sueldo(empleado, sueldo):
        """Historial para la utilidad (ver SueldoHistorial).

        El primer sueldo de alguien vale desde siempre, como los que ya había al
        crear la tabla: es el dato inicial, no un cambio. Los siguientes, desde
        hoy en México; dos cambios el mismo día dejan solo el último.
        """
        primero = not SueldoHistorial.objects.filter(empleado=empleado).exists()
        SueldoHistorial.objects.update_or_create(
            empleado=empleado,
            desde=None if primero else timezone.localdate(timezone=_ZONA_OPERACION),
            defaults={'sueldo': sueldo})


class VacacionDiaViewSet(SoloAdminMixin, viewsets.ModelViewSet):
    """El calendario de vacaciones de la nómina. Un día, un empleado.

    `?anio=2026` acota al año que se está mirando: el calendario enseña un año
    entero y pedir el histórico completo crecería sin freno. Sin el parámetro
    devuelve el año en curso, que es lo que abre la pantalla.

    Sin paginar por el mismo motivo: un año son 365 días como mucho, y el
    calendario los necesita TODOS a la vez para pintar los doce meses — una
    página de 60 dejaría los meses del final en blanco.
    """
    queryset               = VacacionDia.objects.select_related('empleado')
    serializer_class       = VacacionDiaSerializer
    pagination_class       = None

    def get_queryset(self):
        # El año acota SOLO la lista. Aplicarlo tambien al detalle sacaba del
        # queryset cualquier dia de otro año, asi que editarlo o quitarlo
        # devolvia un 404: el id que la lista acaba de dar tiene que seguir
        # siendo direccionable aunque cambie el año que se esta mirando.
        if self.action != 'list':
            return super().get_queryset()
        anio = (self.request.query_params.get('anio') or '').strip()
        try:
            anio = int(anio) if anio else date.today().year
        except ValueError:
            anio = date.today().year
        return super().get_queryset().filter(fecha__year=anio)

    def create(self, request, *args, **kwargs):
        """Da de alta un RANGO de días de una vez.

        `desde`/`hasta` en vez de un día suelto porque unas vacaciones son una
        semana, no una fecha: sin esto habría que hacer cinco peticiones desde la
        pantalla y un choque a mitad dejaría media alta hecha. `hasta` es
        opcional — sin él, es un solo día.

        Atómico: si CUALQUIER día del rango ya está ocupado no se crea ninguno y
        se dice cuál y de quién es. Media semana registrada y media no es peor
        que no registrar nada, porque nadie se entera.
        """
        desde = parse_date((request.data.get('desde') or '').strip() or '')
        hasta = parse_date((request.data.get('hasta') or '').strip() or '') or desde
        if desde is None:
            return Response({'detail': 'Falta la fecha de inicio.'}, status=400)
        if hasta < desde:
            return Response({'detail': 'La fecha final es anterior a la inicial.'}, status=400)
        # Tope de seguridad: el rango llega del cliente y sin límite un
        # "2026-01-01 a 2999-12-31" intentaría crear 350.000 filas.
        dias = (hasta - desde).days + 1
        if dias > 366:
            return Response({'detail': 'El rango no puede pasar de un año.'}, status=400)

        creados = []
        with transaction.atomic(using=get_db_alias()):
            for i in range(dias):
                datos = {
                    'fecha':    (desde + timedelta(days=i)).isoformat(),
                    'empleado': request.data.get('empleado'),
                    'nota':     request.data.get('nota', ''),
                    'color':    request.data.get('color', ''),
                }
                serializer = self.get_serializer(data=datos)
                serializer.is_valid(raise_exception=True)
                serializer.save()
                creados.append(serializer.data)
        return Response(creados, status=status.HTTP_201_CREATED)
