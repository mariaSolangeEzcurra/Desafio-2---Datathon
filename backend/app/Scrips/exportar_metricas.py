"""Exporta SOLO cifras agregadas (sin datos de clientes ni de personas) a CSV.

Uso (desde backend/):
    python -m app.Scrips.exportar_metricas --salida metricas_agregadas.csv

Formato largo: seccion, dimension_1, dimension_2, dimension_3, metrica, valor
Secciones: registros, cargas, latencia, alertas.
"""
import argparse
import csv

import numpy as np
from sqlalchemy import func

from app.database import SessionLocal
from app.model import (Actividad, ActividadLectura, Alerta, MetricaEndpoint, OrdenCorte,
                       RegistroCarga, ResumenDiarioLector)

COLUMNAS = ["seccion", "dimension_1", "dimension_2", "dimension_3", "metrica", "valor"]


def _pct(valores, q):
    return round(float(np.percentile(valores, q)), 2) if len(valores) else ""


def recolectar(db) -> list:
    f = []

    def add(seccion, d1, d2, d3, metrica, valor):
        f.append([seccion, d1, d2, d3, metrica, valor])

    # --- registros almacenados -------------------------------------------------
    for nombre, modelo in (("actividades_lectura", ActividadLectura), ("actividades", Actividad),
                           ("ordenes_corte", OrdenCorte), ("resumenes_diarios", ResumenDiarioLector),
                           ("alertas", Alerta)):
        add("registros", nombre, "", "", "filas", db.query(func.count()).select_from(modelo).scalar() or 0)

    # --- cargas: filas leídas, insertadas, rechazadas y tiempos ------------------
    grupos = {}
    for c in db.query(RegistroCarga).all():
        grupos.setdefault((c.proceso, c.tipo_archivo, c.estado), []).append(c)
    for (proceso, tipo, estado), cs in sorted(grupos.items(), key=lambda kv: tuple(map(str, kv[0]))):
        d = (proceso, tipo, estado)
        add("cargas", *d, "n_cargas", len(cs))
        add("cargas", *d, "filas_leidas", sum(c.filas_leidas or 0 for c in cs))
        add("cargas", *d, "filas_insertadas", sum(c.registros_insertados or 0 for c in cs))
        add("cargas", *d, "filas_rechazadas", sum(c.registros_error or 0 for c in cs))
        tiempos = [c.duracion_ms for c in cs if c.duracion_ms is not None]
        add("cargas", *d, "duracion_ms_p50", _pct(tiempos, 50))
        add("cargas", *d, "duracion_ms_p95", _pct(tiempos, 95))
        add("cargas", *d, "cargas_con_duracion", len(tiempos))

    # --- latencia por endpoint (ruta plantilla) -----------------------------------
    lat = {}
    for metodo, ruta, ms in db.query(MetricaEndpoint.metodo, MetricaEndpoint.ruta, MetricaEndpoint.duracion_ms).all():
        lat.setdefault((metodo, ruta), []).append(ms)
    todos = []
    for (metodo, ruta), ms in sorted(lat.items()):
        todos += ms
        add("latencia", metodo, ruta, "", "n_peticiones", len(ms))
        add("latencia", metodo, ruta, "", "p50_ms", _pct(ms, 50))
        add("latencia", metodo, ruta, "", "p95_ms", _pct(ms, 95))
    add("latencia", "TODOS", "TODAS", "", "n_peticiones", len(todos))
    add("latencia", "TODOS", "TODAS", "", "p50_ms", _pct(todos, 50))
    add("latencia", "TODOS", "TODAS", "", "p95_ms", _pct(todos, 95))

    # --- alertas por KPI, prioridad y estado ----------------------------------------
    q = db.query(Alerta.kpi, Alerta.prioridad, Alerta.estado_alerta, func.count()).group_by(
        Alerta.kpi, Alerta.prioridad, Alerta.estado_alerta)
    for kpi, prioridad, estado, n in sorted(q.all(), key=lambda r: tuple(map(str, r[:3]))):
        add("alertas", kpi, prioridad or "", estado or "", "n_alertas", n)
    return f


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--salida", default="metricas_agregadas.csv")
    args = ap.parse_args()
    with SessionLocal() as db:
        filas = recolectar(db)
    with open(args.salida, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNAS)
        w.writerows(filas)
    print(f"{len(filas)} cifras agregadas escritas en {args.salida}")


if __name__ == "__main__":
    main()
