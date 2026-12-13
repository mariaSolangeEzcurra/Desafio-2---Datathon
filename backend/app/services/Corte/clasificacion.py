"""Clasificación única de órdenes de corte según CSITREG.

Fuente de verdad para KPI, semáforos, mapas, personal, reportes y exportaciones.
Significado confirmado por el negocio:
    E = ejecutada, S = sin acción, A = pendiente.
Cualquier otro valor (incluido nulo) es "sin_clasificar": cuenta en el total
pero no en ejecutadas, sin acción ni pendientes. DEJECUC no interviene.
"""
from typing import Optional

from sqlalchemy import case, func

EJECUTADA = "ejecutada"
SIN_ACCION = "sin_accion"
PENDIENTE = "pendiente"
SIN_CLASIFICAR = "sin_clasificar"

CODIGO_A_ESTADO = {"E": EJECUTADA, "S": SIN_ACCION, "A": PENDIENTE}
ESTADO_A_CODIGO = {v: k for k, v in CODIGO_A_ESTADO.items()}


def clasificar_orden(csitreg: Optional[str]) -> str:
    """Estado de una orden a partir de su CSITREG (insensible a mayúsculas y espacios)."""
    if csitreg is None:
        return SIN_CLASIFICAR
    return CODIGO_A_ESTADO.get(str(csitreg).strip().upper(), SIN_CLASIFICAR)


def _norm(columna):
    return func.upper(func.trim(columna))


def condicion_sql(columna_csitreg, estado: str):
    """Condición SQLAlchemy equivalente a clasificar_orden(...) == estado."""
    if estado == SIN_CLASIFICAR:
        return (columna_csitreg.is_(None)) | (~_norm(columna_csitreg).in_(list(CODIGO_A_ESTADO)))
    return _norm(columna_csitreg) == ESTADO_A_CODIGO[estado]


def contar_si(columna_csitreg, estado: str):
    """SUM(CASE WHEN estado THEN 1 ELSE 0) como entero (0 si no hay filas)."""
    return func.coalesce(func.sum(case((condicion_sql(columna_csitreg, estado), 1), else_=0)), 0)


def sumar_si(columna_csitreg, estado: str, columna_valor):
    """SUM(CASE WHEN estado THEN valor ELSE 0) (0 si no hay filas)."""
    return func.coalesce(func.sum(case((condicion_sql(columna_csitreg, estado), columna_valor), else_=0.0)), 0.0)


def tasa_efectividad(ejecutadas: int, total: int) -> float:
    """Efectividad (%) = ejecutadas / total; 0.0 si el total es 0."""
    return round(ejecutadas / total * 100, 2) if total and total > 0 else 0.0
