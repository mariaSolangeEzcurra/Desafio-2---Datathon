from datetime import date

import pytest

from app import model
from app.services.Corte import clasificacion as cl
from app.services.Corte.kpisCorte_service import calcular_dashboard_kpis, calcular_resumen_cortes
from app.services.Corte.personal_service import obtener_rendimiento_personal
from app.services.Corte.mapa_service import obtener_datos_heatmap, obtener_datos_impedimentos
from app.services.Corte.reportes_service import CortesReportesService


@pytest.mark.parametrize("valor,esperado", [
    ("E", cl.EJECUTADA), ("e", cl.EJECUTADA), (" E ", cl.EJECUTADA),
    ("S", cl.SIN_ACCION), ("A", cl.PENDIENTE),
    ("N", cl.SIN_CLASIFICAR), ("", cl.SIN_CLASIFICAR), (None, cl.SIN_CLASIFICAR), ("X", cl.SIN_CLASIFICAR),
])
def test_clasificar_orden(valor, esperado):
    assert cl.clasificar_orden(valor) == esperado


def test_tasa_efectividad_denominador_cero():
    assert cl.tasa_efectividad(0, 0) == 0.0
    assert cl.tasa_efectividad(1, 4) == 25.0


def _sembrar(db):
    """E=2 (deuda 100+50), S=1 (30), A=1 (20), None=1 (10). Todas con DEJECUC para
    comprobar que ya no determina el estado. Datos sintéticos."""
    db.add(model.Zona(zona_id="Z1", distrito="DISTRITO X", cmetfac="0001"))
    db.add(model.Trabajador(ccodprs="T1", nombre="Operario Sintetico"))
    db.add(model.Conexion(ccodcnx="C1", zona_id="Z1"))
    filas = [("E", 100.0), ("E", 50.0), ("S", 30.0), ("A", 20.0), (None, 10.0)]
    for i, (sit, deuda) in enumerate(filas):
        db.add(model.OrdenCorte(
            ccodprg=f"P{i}", dgenprg=date(2026, 1, 10), ccodprs="T1", ccodcnx="C1",
            ntotdeu=deuda, dejecuc=date(2026, 1, 11), csitreg=sit, distrito="DISTRITO X",
            cutmx=280000.0 + i, cutmy=8100000.0 + i,
        ))
    db.commit()


@pytest.fixture()
def db(client):
    with client.Session() as s:
        yield s


def test_kpis_cuentan_por_csitreg_no_por_dejecuc(db):
    _sembrar(db)
    k = calcular_dashboard_kpis(db)
    assert k["total_ordenes"] == 5
    assert k["ordenes_ejecutadas"] == 2
    assert k["ordenes_sin_accion"] == 1
    assert k["ordenes_pendientes"] == 1
    assert k["ordenes_sin_clasificar"] == 1
    assert k["tasa_efectividad_porcentaje"] == 40.0          # 2 / 5
    assert k["monto_deuda_ejecutada"] == 150.0
    assert k["monto_deuda_sin_accion"] == 30.0
    assert k["monto_deuda_en_riesgo"] == 20.0
    assert k["monto_total_deuda"] == 210.0
    assert "monto_deuda_recuperada" not in k


def test_kpis_sin_datos_no_divide_por_cero(db):
    k = calcular_dashboard_kpis(db)
    assert k["total_ordenes"] == 0 and k["tasa_efectividad_porcentaje"] == 0.0


def test_resumen_distrito(db):
    _sembrar(db)
    d = calcular_resumen_cortes(db)["por_distrito"][0]
    assert (d["total_ordenes"], d["ejecutadas"], d["sin_accion"], d["pendientes"]) == (5, 2, 1, 1)


def test_personal(db):
    _sembrar(db)
    p = obtener_rendimiento_personal(db)[0]
    assert (p["ejecutadas"], p["sin_accion"], p["pendientes"]) == (2, 1, 1)
    assert p["tasa_efectividad"] == 40.0 and p["deuda_ejecutada"] == 150.0


def test_mapas(db):
    _sembrar(db)
    puntos = obtener_datos_heatmap(db, periodo="todo", fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 12, 31))["puntos"]
    assert sorted(p["estado"] for p in puntos) == sorted(["ejecutada", "ejecutada", "sin_accion", "pendiente", "sin_clasificar"])
    assert sum(p["ejecutada"] for p in puntos) == 2
    imp = obtener_datos_impedimentos(db, fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 12, 31))
    assert imp["total_impedimentos"] == 1


def test_reportes_excel_usan_la_misma_clasificacion(db):
    import pandas as pd
    _sembrar(db)
    buf, _, _ = CortesReportesService.exportar_reporte_financiero_excel(db, date(2026, 1, 1), date(2026, 12, 31))
    df = pd.read_excel(buf, sheet_name="Resumen Financiero")
    assert "Dinero Recuperado (S/)" not in df.columns
    fila = df.iloc[0]
    assert (fila["Órdenes Ejecutadas"], fila["Órdenes Sin Acción"], fila["Órdenes Pendientes"]) == (2, 1, 1)
    assert fila["Deuda en Órdenes Ejecutadas (S/)"] == 150.0
    buf, _, _ = CortesReportesService.exportar_reporte_personal_excel(db, date(2026, 1, 1), date(2026, 12, 31))
    df = pd.read_excel(buf)
    assert df.iloc[0]["% Efectividad Operativa"] == 40.0
