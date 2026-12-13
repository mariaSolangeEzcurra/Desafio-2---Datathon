"""Tablas día-trabajador (una fila por trabajador y día) para Lectura y Cortes.

Es la unidad de análisis común del motor de alertas adaptativo y de los scripts
de investigación. Un indicador sin denominador (p. ej. 0 lecturas programadas)
queda en NaN: "no evaluable", nunca 0.
"""
from datetime import date
from typing import Optional

import numpy as np
import pandas as pd
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.model import Actividad, OrdenCorte, ResumenDiarioLector
from app.services.Corte.clasificacion import EJECUTADA, SIN_ACCION, contar_si
from app.services.geo_utils import EN_PUNTO, FUERA_DE_PUNTO, SIN_GPS, SIN_REFERENCIA, metricas_gps
from app.services.umbrales_adaptativos import COLUMNAS_CORTES, COLUMNAS_LECTURA



def _div(a, b, factor=1.0):
    return (a / b * factor) if b and b > 0 else np.nan


def tabla_lectura(db: Session, desde: Optional[date] = None, hasta: Optional[date] = None) -> pd.DataFrame:
    q = db.query(ResumenDiarioLector)
    if desde:
        q = q.filter(ResumenDiarioLector.fecha >= desde)
    if hasta:
        q = q.filter(ResumenDiarioLector.fecha <= hasta)
    filas = []
    for r in q.all():
        prog, real = r.cantidad_lecturas or 0, r.lecturas_realizadas or 0
        dur = r.duracion_total_min or 0.0
        filas.append({
            "ccodprs": r.ccodprs, "fecha": r.fecha, "zona": r.cmetfac,
            "cumplimiento": _div(real, prog, 100), "productividad": _div(real, dur / 60.0),
            "tiempo_prom": _div(dur, real), "impedimentos_pct": _div(r.cantidad_impedimentos or 0, prog, 100),
            "observaciones_pct": _div(r.cantidad_observaciones or 0, real, 100),
        })
    base = pd.DataFrame(filas, columns=["ccodprs", "fecha", "zona", *COLUMNAS_LECTURA[:5]])

    def _c(estado):
        return func.coalesce(func.sum(case((Actividad.estado_gps == estado, 1), else_=0)), 0)

    qa = db.query(Actividad.ccodprs, Actividad.fecha, Actividad.cmetfac, _c(EN_PUNTO), _c(FUERA_DE_PUNTO),
                  _c(SIN_GPS), _c(SIN_REFERENCIA)).filter(Actividad.ccodprs.isnot(None), Actividad.estado_gps.isnot(None))
    if desde:
        qa = qa.filter(Actividad.fecha >= desde)
    if hasta:
        qa = qa.filter(Actividad.fecha <= hasta)
    gps = []
    for prs, f, zona, ep, fu, sg, sr in qa.group_by(Actividad.ccodprs, Actividad.fecha, Actividad.cmetfac).all():
        m = metricas_gps(ep, fu, sg, sr)
        gps.append({"ccodprs": prs, "fecha": f, "zona_gps": zona,
                    "cobertura_gps": m["cobertura_gps"] if m["evaluable_cobertura"] else np.nan,
                    "fuera_pct": m["pct_fuera_de_punto"] if m["evaluable_fuera"] else np.nan})
    gps = pd.DataFrame(gps, columns=["ccodprs", "fecha", "zona_gps", "cobertura_gps", "fuera_pct"])
    if not gps.empty:
        gps = gps.sort_values(["ccodprs", "fecha", "zona_gps"]).drop_duplicates(["ccodprs", "fecha"])  # misma regla que el motor: gana la primera zona
    t = base.merge(gps, on=["ccodprs", "fecha"], how="outer")
    t["zona"] = t["zona"].where(t["zona"].notna(), t["zona_gps"])
    t = t.drop(columns=["zona_gps"])
    for c in COLUMNAS_LECTURA:
        if c not in t:
            t[c] = np.nan
    return t[["ccodprs", "fecha", "zona", *COLUMNAS_LECTURA]].sort_values(["fecha", "ccodprs"]).reset_index(drop=True)


def tabla_cortes(db: Session, desde: Optional[date] = None, hasta: Optional[date] = None) -> pd.DataFrame:
    c = OrdenCorte.csitreg
    tiene_gps = ((OrdenCorte.cutmx.isnot(None)) & (OrdenCorte.cutmy.isnot(None)) &
                 (OrdenCorte.cutmx != 0) & (OrdenCorte.cutmy != 0))
    q = db.query(OrdenCorte.ccodprs, OrdenCorte.dgenprg, OrdenCorte.cmetfac, func.count(OrdenCorte.id_orden),
                 contar_si(c, EJECUTADA), contar_si(c, SIN_ACCION),
                 func.coalesce(func.sum(case((tiene_gps, 1), else_=0)), 0)
                 ).filter(OrdenCorte.ccodprs.isnot(None), OrdenCorte.dgenprg.isnot(None))
    if desde:
        q = q.filter(OrdenCorte.dgenprg >= desde)
    if hasta:
        q = q.filter(OrdenCorte.dgenprg <= hasta)
    filas = [{"ccodprs": prs, "fecha": f, "zona": z, "n_ordenes": n, "cumplimiento": _div(e, n, 100),
              "impedimentos_pct": _div(s, n, 100), "cobertura_gps": _div(g, n, 100)}
             for prs, f, z, n, e, s, g in q.group_by(OrdenCorte.ccodprs, OrdenCorte.dgenprg, OrdenCorte.cmetfac).all()]
    t = pd.DataFrame(filas, columns=["ccodprs", "fecha", "zona", "n_ordenes", *COLUMNAS_CORTES])
    return t.sort_values(["fecha", "ccodprs"]).reset_index(drop=True)
