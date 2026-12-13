from sqlalchemy.orm import Session
from sqlalchemy import func, case
from typing import Optional, List, Dict, Any
from datetime import date, timedelta
from app.model import OrdenCorte
from app.services.Corte.clasificacion import (EJECUTADA, SIN_ACCION, PENDIENTE, SIN_CLASIFICAR,
    contar_si, sumar_si, tasa_efectividad)

def _calcular_fechas_por_periodo(
    periodo: Optional[str] = None, 
    fecha_inicio: Optional[date] = None, 
    fecha_fin: Optional[date] = None
):
    if fecha_inicio and fecha_fin:
        return fecha_inicio, fecha_fin
        
    hoy = date.today()
    if periodo == "hoy":
        return hoy, hoy
    elif periodo == "semana":
        return hoy - timedelta(days=7), hoy
    elif periodo == "mes":
        return hoy - timedelta(days=30), hoy
    elif periodo == "3meses":
        return hoy - timedelta(days=90), hoy
        
    return fecha_inicio, fecha_fin

def calcular_dashboard_kpis(
    db: Session,
    fecha_inicio: Optional[date] = None,
    fecha_fin: Optional[date] = None,
    periodo: Optional[str] = None,
    distrito: Optional[str] = None,
    ccodprs: Optional[str] = None
) -> Dict[str, Any]:
    f_inicio, f_fin = _calcular_fechas_por_periodo(periodo, fecha_inicio, fecha_fin)
    c = OrdenCorte.csitreg

    query = db.query(
        func.count(OrdenCorte.id_orden).label("total"),
        contar_si(c, EJECUTADA).label("ejecutadas"),
        contar_si(c, SIN_ACCION).label("sin_accion"),
        contar_si(c, PENDIENTE).label("pendientes"),
        contar_si(c, SIN_CLASIFICAR).label("sin_clasificar"),
        func.coalesce(func.sum(OrdenCorte.ntotdeu), 0.0).label("deuda_total"),
        sumar_si(c, EJECUTADA, OrdenCorte.ntotdeu).label("deuda_ejecutada"),
        sumar_si(c, SIN_ACCION, OrdenCorte.ntotdeu).label("deuda_sin_accion"),
        sumar_si(c, PENDIENTE, OrdenCorte.ntotdeu).label("deuda_riesgo")
    )

    if f_inicio:
        query = query.filter(OrdenCorte.dgenprg >= f_inicio)
    if f_fin:
        query = query.filter(OrdenCorte.dgenprg <= f_fin)
    if distrito:
        query = query.filter(OrdenCorte.distrito == distrito.strip().upper())
    if ccodprs:
        query = query.filter(OrdenCorte.ccodprs == ccodprs)
        
    stats = query.first()
    
    total = stats.total
    ejecutadas = stats.ejecutadas
    pendientes = stats.pendientes
    deuda_total = float(stats.deuda_total)
    deuda_ejecutada = float(stats.deuda_ejecutada)
    deuda_sin_accion = float(stats.deuda_sin_accion)
    deuda_riesgo = float(stats.deuda_riesgo)
    
    tasa = tasa_efectividad(ejecutadas, total)
    
    return {
        "total_ordenes": total,
        "ordenes_ejecutadas": ejecutadas,
        "ordenes_sin_accion": stats.sin_accion,
        "ordenes_pendientes": pendientes,
        "ordenes_sin_clasificar": stats.sin_clasificar,
        "tasa_efectividad_porcentaje": tasa,
        "monto_total_deuda": round(deuda_total, 2),
        "monto_deuda_ejecutada": round(deuda_ejecutada, 2),
        "monto_deuda_sin_accion": round(deuda_sin_accion, 2),
        "monto_deuda_en_riesgo": round(deuda_riesgo, 2)
    }

def calcular_resumen_cortes(
    db: Session,
    fecha_inicio: Optional[date] = None,
    fecha_fin: Optional[date] = None,
    periodo: Optional[str] = None
) -> Dict[str, List[Dict[str, Any]]]:
    f_inicio, f_fin = _calcular_fechas_por_periodo(periodo, fecha_inicio, fecha_fin)

    c = OrdenCorte.csitreg

    q_distrito = db.query(
        OrdenCorte.distrito,
        func.count(OrdenCorte.id_orden).label("total"),
        contar_si(c, EJECUTADA).label("ejecutadas"),
        contar_si(c, SIN_ACCION).label("sin_accion"),
        contar_si(c, PENDIENTE).label("pendientes"),
        func.coalesce(func.sum(OrdenCorte.ntotdeu), 0.0).label("deuda")
    )
    if f_inicio:
        q_distrito = q_distrito.filter(OrdenCorte.dgenprg >= f_inicio)
    if f_fin:
        q_distrito = q_distrito.filter(OrdenCorte.dgenprg <= f_fin)
        
    resumen_distrito_query = q_distrito.group_by(OrdenCorte.distrito).all()
    
    por_distrito = [
        {
            "distrito": row.distrito or "NO ESPECIFICADO",
            "total_ordenes": row.total,
            "ejecutadas": row.ejecutadas,
            "sin_accion": row.sin_accion,
            "pendientes": row.pendientes,
            "deuda_total": round(float(row.deuda), 2)
        }
        for row in resumen_distrito_query
    ]
    
    q_tipo = db.query(
        OrdenCorte.ctipprg,
        func.count(OrdenCorte.id_orden).label("total"),
        contar_si(c, EJECUTADA).label("ejecutadas"),
        contar_si(c, SIN_ACCION).label("sin_accion"),
        contar_si(c, PENDIENTE).label("pendientes"),
        func.coalesce(func.sum(OrdenCorte.ntotdeu), 0.0).label("deuda")
    )
    if f_inicio:
        q_tipo = q_tipo.filter(OrdenCorte.dgenprg >= f_inicio)
    if f_fin:
        q_tipo = q_tipo.filter(OrdenCorte.dgenprg <= f_fin)
        
    resumen_tipo_query = q_tipo.group_by(OrdenCorte.ctipprg).all()
    
    por_tipo_programa = [
        {
            "ctipprg": row.ctipprg if row.ctipprg is not None else 1,
            "total_ordenes": row.total,
            "ejecutadas": row.ejecutadas,
            "sin_accion": row.sin_accion,
            "pendientes": row.pendientes,
            "deuda_total": round(float(row.deuda), 2)
        }
        for row in resumen_tipo_query
    ]
    
    return {
        "por_distrito": por_distrito,
        "por_tipo_programa": por_tipo_programa
    }