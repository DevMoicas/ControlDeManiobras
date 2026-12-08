"""BITÁCORA (usuario, 2026-12-07): quién cambió qué y cuándo, en TODAS las tablas.

Nació de la factura S 1665: estaba cancelada y solo quedaba `updated_by` de la
última edición, sin decir qué se hizo. Ahora un trigger de PostgreSQL por tabla
copia cada alta, cambio y baja a `api_bitacora`. Va en la base y no en el código
para que nada se la salte: ni un `.update()` del ORM, ni un script de
migrar_prod.sh, ni una tabla nueva — `instalar()` corre tras cada `migrate`
(post_migrate en Apps.py) y engancha las que falten.

- Quién: RoleRoutingMiddleware llama a `marcar_usuario()` al empezar cada
  petición. Sin petición (scripts, migraciones, el admin de Django) queda
  'bd:<rol de la base>'.
- Lo que NO se copia: columnas secretas (contraseña, clave TOTP, hash del token
  de dispositivo) y binarias (fotos), en cualquier tabla, también las futuras.
  Ni las tablas de sesiones, tokens JWT, axes y migraciones: son ruido o ya
  son su propio registro.
- Un UPDATE que solo toca updated_at/updated_by no se apunta: no cambió nada.
- Solo la ve staff: la API exige is_staff y el rol estándar de la base no
  tiene ningún GRANT sobre la tabla.

ponytail: sin retención; crece unos KB por cambio. Si un día pesa, purgar lo
viejo con el trigger `bitacora_inmutable` desactivado a mano.
"""
from datetime import datetime, time, timedelta

from django.apps import apps
from django.db import connections
from django.db.models import TextField, Value
from django.db.models.functions import Cast, Coalesce, Concat
from django.utils.text import capfirst
from rest_framework import mixins, viewsets
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from .facturacion import ZONA_OPERACION, PaginaDeCien, _TERMINO
from .models import Bitacora

EXCLUIDAS = ('api\\_bitacora', 'django\\_%', 'token\\_blacklist\\_%', 'axes\\_%')
SECRETAS = ('password', 'key', 'token', 'token_hash', 'secret', 'session_data')
RUIDO = ('updated_at', 'updated_by')


def _lista_sql(valores):
    return 'ARRAY[%s]::text[]' % ', '.join("'%s'" % v for v in valores)


FUNCION = f"""
CREATE OR REPLACE FUNCTION api_bitacora_registrar() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE
  ocultas text[];
  antes jsonb;
  despues jsonb;
BEGIN
  SELECT coalesce(array_agg(attname::text), '{{}}') INTO ocultas FROM pg_attribute
   WHERE attrelid = TG_RELID AND attnum > 0 AND NOT attisdropped
     AND (atttypid = 'bytea'::regtype OR attname::text = ANY ({_lista_sql(SECRETAS)}));
  IF TG_OP <> 'INSERT' THEN antes := to_jsonb(OLD) - ocultas; END IF;
  IF TG_OP <> 'DELETE' THEN despues := to_jsonb(NEW) - ocultas; END IF;
  IF TG_OP = 'UPDATE' AND antes - {_lista_sql(RUIDO)} = despues - {_lista_sql(RUIDO)} THEN
    RETURN NULL;
  END IF;
  INSERT INTO public.api_bitacora (fecha, usuario, tabla, accion, registro, antes, despues)
  VALUES (now(), coalesce(nullif(current_setting('app.usuario', true), ''), 'bd:' || session_user),
          TG_TABLE_NAME, TG_OP, coalesce(despues->>'id', antes->>'id', ''), antes, despues);
  RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION api_bitacora_inmutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'La bitácora no se edita ni se borra.';
END $$;

DROP TRIGGER IF EXISTS bitacora_inmutable ON public.api_bitacora;
CREATE TRIGGER bitacora_inmutable BEFORE UPDATE OR DELETE ON public.api_bitacora
  FOR EACH ROW EXECUTE FUNCTION api_bitacora_inmutable();

DO $$
DECLARE t record;
BEGIN
  FOR t IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition
              AND c.relname NOT LIKE ALL ({_lista_sql(EXCLUIDAS)})
              AND NOT EXISTS (SELECT 1 FROM pg_trigger g WHERE g.tgrelid = c.oid AND g.tgname = 'bitacora')
  LOOP
    BEGIN
      EXECUTE format('CREATE TRIGGER bitacora AFTER INSERT OR UPDATE OR DELETE ON public.%I '
                     'FOR EACH ROW EXECUTE FUNCTION api_bitacora_registrar()', t.relname);
    EXCEPTION WHEN insufficient_privilege THEN
      -- Una tabla de otro dueño no se engancha; migrar_prod.sh la lista al migrar.
      RAISE WARNING 'bitácora: sin permiso para auditar %', t.relname;
    END;
  END LOOP;
END $$;
"""

QUITAR = """
DO $$
DECLARE t record;
BEGIN
  FOR t IN SELECT c.relname FROM pg_trigger g JOIN pg_class c ON c.oid = g.tgrelid
            WHERE g.tgname = 'bitacora' LOOP
    EXECUTE format('DROP TRIGGER bitacora ON public.%I', t.relname);
  END LOOP;
END $$;
DROP FUNCTION IF EXISTS api_bitacora_registrar();
DROP TRIGGER IF EXISTS bitacora_inmutable ON public.api_bitacora;
DROP FUNCTION IF EXISTS api_bitacora_inmutable();
"""


def instalar(sender=None, using='default', **kwargs):
    """post_migrate: idempotente. Sin la tabla (migrate hacia atrás) no hace
    nada: un trigger que escribe en una tabla que no existe rompería toda escritura."""
    if using != 'default':
        return
    with connections[using].cursor() as c:
        c.execute("SELECT to_regclass('public.api_bitacora')")
        if c.fetchone()[0]:
            c.execute(FUNCION)


def marcar_usuario(alias, user_id):
    """El usuario de la petición, para el trigger. Se llama en TODA petición,
    también sin usuario (lo deja vacío): la conexión se reutiliza
    (CONN_MAX_AGE) y si no, la siguiente petición heredaría al anterior.
    ponytail: una consulta extra por petición (~1 ms); va en una sola ida."""
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        user_id = None
    with connections[alias].cursor() as c:
        c.execute("SELECT set_config('app.usuario', "
                  "coalesce((SELECT username FROM auth_user WHERE id = %s), ''), false)", [user_id])


# ── La pantalla ─────────────────────────────────────────────────────────────
ACCIONES = {'INSERT': 'Alta', 'UPDATE': 'Cambio', 'DELETE': 'Baja'}
REFERENCIAS = ('folio', 'codigo', 'no_eco', 'nombre', 'nombre_trabajador', 'username', 'unidad')
_nombres = None


def _nombres_de_tablas():
    """{tabla: (nombre del módulo, {columna: nombre del campo})}, de los modelos."""
    global _nombres
    if _nombres is None:
        _nombres = {}
        for m in apps.get_models(include_auto_created=True):
            campos = {f.column: capfirst(str(f.verbose_name)) for f in m._meta.concrete_fields}
            _nombres[m._meta.db_table] = (capfirst(str(m._meta.verbose_name_plural)), campos)
    return _nombres


def _referencia(fila):
    """Cómo se reconoce el registro: 'S 1665', 'R-2042', un nombre…"""
    if not fila:
        return ''
    if fila.get('serie') and fila.get('folio'):
        return f"{fila['serie']} {fila['folio']}"
    return next((str(fila[k]) for k in REFERENCIAS if fila.get(k) not in (None, '')), '')


def describir(b):
    modulo, campos = _nombres_de_tablas().get(b.tabla, (b.tabla, {}))
    antes, despues = b.antes or {}, b.despues or {}
    claves = [k for k in dict.fromkeys([*antes, *despues]) if k not in RUIDO]
    if b.accion == 'UPDATE':
        claves = [k for k in claves if antes.get(k) != despues.get(k)]
    else:  # alta o baja: la fila entera, sin los vacíos
        claves = [k for k in claves if (despues or antes).get(k) not in (None, '')]
    return {
        'id': b.id, 'fecha': b.fecha, 'usuario': b.usuario, 'tabla': b.tabla, 'modulo': modulo,
        'accion': ACCIONES.get(b.accion, b.accion), 'registro': b.registro,
        'referencia': _referencia(despues or antes),
        'cambios': [{'campo': campos.get(k, k), 'antes': antes.get(k), 'despues': despues.get(k)}
                    for k in claves],
    }


def _dia(texto):
    return datetime.strptime(texto, '%Y-%m-%d').date()


def _desde_hasta(p):
    """?fecha= ?desde=&hasta= ?mes=AAAA-MM, en días de México, como inicio y fin."""
    if p.get('fecha'):
        ini = fin = _dia(p['fecha'])
    elif p.get('desde') and p.get('hasta'):
        ini, fin = sorted((_dia(p['desde']), _dia(p['hasta'])))
    elif p.get('mes'):
        ini = _dia(p['mes'] + '-01')
        fin = (ini.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    else:
        return None
    return (datetime.combine(ini, time.min, ZONA_OPERACION),
            datetime.combine(fin + timedelta(days=1), time.min, ZONA_OPERACION))


class BitacoraViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """BITÁCORA, solo administradores. De 100 en 100, la más reciente arriba.
    ?search= busca en usuario, tabla, registro y en la fila entera de antes y
    después (así 'S 1665' encuentra también la cancelación, que solo cambia el
    estado). Mismas reglas que las demás: -palabra excluye, "frase" exacta."""
    permission_classes = [IsAuthenticated, IsAdminUser]
    pagination_class = PaginaDeCien
    queryset = Bitacora.objects.all()

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        try:
            rango = _desde_hasta(p)
        except ValueError:
            rango = None  # una fecha mal escrita no filtra, como en las demás tablas
        if rango:
            qs = qs.filter(fecha__gte=rango[0], fecha__lt=rango[1])
        if p.get('accion') in ACCIONES:
            qs = qs.filter(accion=p['accion'])
        terminos = _TERMINO.findall(p.get('search') or '')
        if terminos:
            # ponytail: ILIKE sobre el texto de la fila, recorre la tabla. Con
            # cientos de miles de filas: índice pg_trgm sobre esta expresión.
            texto = lambda c: Coalesce(Cast(c, TextField()), Value('', output_field=TextField()))
            qs = qs.annotate(texto=Concat(
                *(texto(c) for c in ('usuario', 'tabla', 'registro', 'antes', 'despues')),
                output_field=TextField()))
            for bruto in terminos:
                negado = bruto.startswith('-')
                t = (bruto[1:] if negado else bruto).replace('"', '')
                if t:
                    qs = qs.exclude(texto__icontains=t) if negado else qs.filter(texto__icontains=t)
        return qs

    def list(self, request, *args, **kwargs):
        pagina = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response([describir(b) for b in pagina])
