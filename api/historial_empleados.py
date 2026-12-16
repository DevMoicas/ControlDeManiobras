"""HISTORIAL DE EMPLEADOS (usuario, 2026-12-16): cada ingreso y salida, para siempre.

`empleados` solo tiene una fecha de ingreso y una de salida: al reingresar se
pisaban y al borrar al empleado se perdían. Un trigger copia cada periodo a
`api_empleadoperiodo`. Va en la base y no en la vista, como la bitácora, para que
nada se lo salte, y porque el rol estándar edita empleados pero NO puede leer ni
escribir el historial (SECURITY DEFINER; la 0100 no le da GRANT).

Reglas, sobre el último periodo del empleado:
- Tenía salida y le ponen un ingreso nuevo, igual o posterior a ella: REINGRESO.
  Se abre otro periodo y la salida vieja se quita de `empleados`.
- Cualquier otro cambio de fechas es una CORRECCIÓN de ese periodo.
- Quitar la salida lo reactiva, pero se recuerda en `salida_quitada`: si después
  llega un ingreso posterior era un reingreso en dos guardados, y se restaura.
- Un alta se une a los periodos de un empleado BORRADO con el mismo nombre, sin
  contar mayúsculas ni espacios. Por nombre y no por NSS: casi nadie lo tiene.

Solo `empleados`: `choferes` incluye postureros, que no son de la empresa.
"""
from itertools import groupby

from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Empleado, EmpleadoPeriodo

TRIGGER = r"""
CREATE OR REPLACE FUNCTION api_empleado_periodo() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  p public.api_empleadoperiodo%ROWTYPE;
  ultima_salida date;
BEGIN
  IF TG_OP = 'INSERT' THEN
    UPDATE public.api_empleadoperiodo h SET empleado_id = NEW.id
     WHERE upper(regexp_replace(btrim(h.nombre), '\s+', ' ', 'g'))
           = upper(regexp_replace(btrim(NEW.nombre_trabajador), '\s+', ' ', 'g'))
       AND NOT EXISTS (SELECT 1 FROM public.empleados e WHERE e.id = h.empleado_id);
  END IF;

  SELECT * INTO p FROM public.api_empleadoperiodo
   WHERE empleado_id = NEW.id ORDER BY id DESC LIMIT 1;
  ultima_salida := coalesce(p.salida, p.salida_quitada);

  IF p.id IS NOT NULL AND NEW.fecha_ingreso IS DISTINCT FROM p.ingreso
     AND NEW.fecha_ingreso >= ultima_salida THEN
    UPDATE public.api_empleadoperiodo SET salida = ultima_salida, salida_quitada = NULL WHERE id = p.id;
    IF NEW.fecha_salida <= NEW.fecha_ingreso THEN NEW.fecha_salida := NULL; END IF;
    p.id := NULL;
  ELSIF TG_OP = 'INSERT' AND p.ingreso IS NOT NULL
     AND NEW.fecha_ingreso IS DISTINCT FROM p.ingreso THEN
    p.id := NULL;  -- lo borraron y lo volvieron a dar de alta con otra fecha
  END IF;

  IF p.id IS NULL THEN
    INSERT INTO public.api_empleadoperiodo (empleado_id, nombre, cargo, ingreso, salida)
    VALUES (NEW.id, coalesce(NEW.nombre_trabajador, ''), coalesce(NEW.cargo, ''),
            NEW.fecha_ingreso, NEW.fecha_salida);
  ELSE
    UPDATE public.api_empleadoperiodo
       SET ingreso = NEW.fecha_ingreso, salida = NEW.fecha_salida, cargo = coalesce(NEW.cargo, ''),
           salida_quitada = CASE WHEN NEW.fecha_salida IS NULL THEN ultima_salida END
     WHERE id = p.id;
  END IF;
  UPDATE public.api_empleadoperiodo SET nombre = NEW.nombre_trabajador
   WHERE empleado_id = NEW.id AND nombre <> NEW.nombre_trabajador;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS empleado_periodo ON public.empleados;
CREATE TRIGGER empleado_periodo BEFORE INSERT OR UPDATE ON public.empleados
  FOR EACH ROW EXECUTE FUNCTION api_empleado_periodo();
"""

QUITAR = """
DROP TRIGGER IF EXISTS empleado_periodo ON public.empleados;
DROP FUNCTION IF EXISTS api_empleado_periodo();
"""


class HistorialEmpleadosView(APIView):
    """GET /api/historial-empleados/ — un renglón por empleado con sus periodos,
    el más reciente primero. Solo administradores y solo lectura: se llena solo.
    Sin paginar: es la plantilla de la empresa, como en Nómina."""
    permission_classes = [IsAuthenticated, IsAdminUser]

    def get(self, request):
        vivos = set(Empleado.objects.values_list('id', flat=True))
        filas = []
        for empleado_id, grupo in groupby(
                EmpleadoPeriodo.objects.order_by('nombre', 'empleado_id', '-id'),
                key=lambda p: p.empleado_id):
            periodos = list(grupo)
            actual = periodos[0]
            filas.append({
                'empleado_id': empleado_id, 'nombre': actual.nombre, 'cargo': actual.cargo,
                'estado': ('eliminado' if empleado_id not in vivos
                           else 'salio' if actual.salida else 'activo'),
                'periodos': [{'id': p.id, 'ingreso': p.ingreso, 'salida': p.salida}
                             for p in periodos],
            })
        return Response(filas)
