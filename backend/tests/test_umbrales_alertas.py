"""Cada regla de alerta por debajo, igual y por encima de su umbral (datos sintéticos)."""
from datetime import date

import pytest

from app import model
from app.services.Corte.alerta_service import evaluar_alertas_cortes
from app.services.Lectura.alertas_service import AlertasService

F = date(2026, 3, 1)


@pytest.fixture()
def db(client):
    with client.Session() as s:
        yield s


def _resumen(db, prog=100, real=100, imp=0, obs=0, dur=None):
    db.add(model.Zona(zona_id="Z1", distrito="D", cmetfac="0001"))
    db.add(model.Trabajador(ccodprs="T1", nombre="Sintetico"))
    db.add(model.ResumenDiarioLector(
        ccodprs="T1", fecha=F, cantidad_lecturas=prog, lecturas_realizadas=real,
        cantidad_impedimentos=imp, cantidad_observaciones=obs, cmetfac="0001",
        duracion_total_min=dur if dur is not None else real * 1.0))
    db.commit()


def _kpis(db):
    AlertasService.evaluar_y_generar_alertas(db, F)
    return {a.kpi for a in db.query(model.Alerta).all()}


# (regla, parámetros, ¿alerta?)  — umbrales: cumplimiento <80, imp >20, obs >4, prod <15, tprom >2
CASOS_LECTURA = [
    ("Cumplimiento de lectura", dict(real=79), True),
    ("Cumplimiento de lectura", dict(real=80), False),
    ("Cumplimiento de lectura", dict(real=81), False),
    ("Impedimentos de lectura", dict(imp=19), False),
    ("Impedimentos de lectura", dict(imp=20), False),
    ("Impedimentos de lectura", dict(imp=21), True),
    ("Observaciones de lectura", dict(obs=3), False),
    ("Observaciones de lectura", dict(obs=4), False),
    ("Observaciones de lectura", dict(obs=5), True),
    ("Productividad de lectura", dict(real=100, dur=100 / 16 * 60), False),   # 16 lect/h
    ("Productividad de lectura", dict(real=100, dur=100 / 15 * 60), False),   # 15 lect/h (igual)
    ("Productividad de lectura", dict(real=100, dur=100 / 14 * 60), True),    # 14 lect/h
    ("Tiempo promedio de lectura", dict(real=100, dur=199.0), False),
    ("Tiempo promedio de lectura", dict(real=100, dur=200.0), False),
    ("Tiempo promedio de lectura", dict(real=100, dur=201.0), True),
]


@pytest.mark.parametrize("kpi,params,esperada", CASOS_LECTURA)
def test_reglas_lectura_en_el_umbral(db, kpi, params, esperada):
    _resumen(db, **params)
    assert (kpi in _kpis(db)) is esperada


def test_lectura_sin_programadas_ni_realizadas_no_divide_por_cero(db):
    _resumen(db, prog=0, real=0, imp=0, obs=0, dur=0)
    assert _kpis(db) == set()          # denominadores 0: no se evalúa ninguna regla


def _ordenes(db, n_e=0, n_s=0, n_a=0, con_gps=None):
    db.add(model.Zona(zona_id="Z1", distrito="D", cmetfac="0001"))
    db.add(model.Conexion(ccodcnx="C1", zona_id="Z1"))
    i = 0
    for sit, n in (("E", n_e), ("S", n_s), ("A", n_a)):
        for _ in range(n):
            gps = (i < con_gps) if con_gps is not None else True
            db.add(model.OrdenCorte(ccodprg=f"P{i}", dgenprg=F, ccodcnx="C1", ntotdeu=1.0, csitreg=sit,
                                    cutmx=280000.0 if gps else None, cutmy=8100000.0 if gps else None, distrito="D"))
            i += 1
    db.commit()


def _nivel(db, kpi):
    r = evaluar_alertas_cortes(db, F, F)
    return next(a["nivel_alerta"] for a in r["alertas"] if a["kpi"] == kpi)


@pytest.mark.parametrize("ejecutadas,nivel", [
    (79, "ROJO"), (80, "AMARILLO"), (85, "AMARILLO"),
    (89, "AMARILLO"), (90, "VERDE"), (91, "VERDE"),
])
def test_cumplimiento_cortes_umbrales(db, ejecutadas, nivel):
    # 100 órdenes: `ejecutadas` en E y el resto pendientes (A)
    _ordenes(db, n_e=ejecutadas, n_a=100 - ejecutadas)
    assert _nivel(db, "Cumplimiento de cortes") == nivel


@pytest.mark.parametrize("sin_accion,nivel", [(9, "VERDE"), (10, "AMARILLO"), (20, "AMARILLO"), (21, "ROJO")])
def test_impedimentos_cortes_umbrales(db, sin_accion, nivel):
    _ordenes(db, n_e=100 - sin_accion, n_s=sin_accion)
    assert _nivel(db, "Impedimentos de corte") == nivel


@pytest.mark.parametrize("con_gps,nivel", [(79, "ROJO"), (80, "AMARILLO"), (89, "AMARILLO"), (90, "VERDE")])
def test_cobertura_gps_cortes_umbrales(db, con_gps, nivel):
    _ordenes(db, n_e=100, con_gps=con_gps)
    assert _nivel(db, "Cobertura geográfica de corte") == nivel


def test_cortes_sin_ordenes_no_divide_por_cero(db):
    r = evaluar_alertas_cortes(db, F, F)
    assert all(a["valor_actual"] == 0.0 for a in r["alertas"])
