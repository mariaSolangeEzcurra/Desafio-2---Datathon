from datetime import date

import pytest

from app import model
from app.services import geo_utils as g
from app.services.geo_utils import (EN_PUNTO, FUERA_DE_PUNTO, SIN_GPS, SIN_REFERENCIA,
                                    clasificar_gps, convertir_utm_a_latlon, metricas_gps, posicion_lector)
from app.services.Lectura.alertas_service import AlertasService
from app.services.Lectura.dashboard_kpis_service import KpiLecturaService

REF = (280000.0, 8100000.0)


def test_radio_unico_configurable_por_defecto_50():
    assert g.RADIO_FUERA_PUNTO_M == 50.0
    assert not hasattr(g, "RADIO_TOLERANCIA_METROS")


@pytest.mark.parametrize("desplazamiento,esperado", [
    (49.99, EN_PUNTO), (50.0, EN_PUNTO), (50.01, FUERA_DE_PUNTO), (0.0, EN_PUNTO), (500.0, FUERA_DE_PUNTO),
])
def test_umbral_por_debajo_igual_y_por_encima(desplazamiento, esperado):
    estado, dist = clasificar_gps(REF[0] + desplazamiento, REF[1], *REF)
    assert estado == esperado
    assert dist == pytest.approx(desplazamiento, abs=0.01)


def test_radio_parametrizable():
    assert clasificar_gps(REF[0] + 80, REF[1], *REF, radio=100)[0] == EN_PUNTO
    assert clasificar_gps(REF[0] + 80, REF[1], *REF, radio=50)[0] == FUERA_DE_PUNTO


@pytest.mark.parametrize("x,y", [(None, None), (None, 8100000.0), (0, 0), (0.0, 8100000.0), (float("nan"), 1.0), ("abc", "x")])
def test_sin_gps_no_es_ok(x, y):
    assert clasificar_gps(x, y, *REF) == (SIN_GPS, None)


@pytest.mark.parametrize("xr,yr", [(None, None), (0, 0), (REF[0], None)])
def test_sin_referencia_catastral(xr, yr):
    assert clasificar_gps(REF[0], REF[1], xr, yr) == (SIN_REFERENCIA, None)


def test_sin_gps_tiene_precedencia_sobre_sin_referencia():
    assert clasificar_gps(None, None, None, None)[0] == SIN_GPS


def test_metricas_denominadores():
    m = metricas_gps(en_punto=6, fuera=2, sin_gps=1, sin_ref=1)    # total 10, con GPS 9, evaluables 8
    assert m["cobertura_gps"] == 90.0
    assert m["pct_fuera_de_punto"] == 25.0


def test_metricas_denominador_cero():
    m = metricas_gps(0, 0, 0, 0)
    assert (m["cobertura_gps"], m["pct_fuera_de_punto"]) == (0.0, 0.0)
    assert not m["evaluable_cobertura"] and not m["evaluable_fuera"]
    m = metricas_gps(0, 0, 3, 2)          # nada evaluable para fuera de punto
    assert m["pct_fuera_de_punto"] == 0.0 and not m["evaluable_fuera"] and m["cobertura_gps"] == 40.0


def test_cobertura_ya_no_es_100_menos_fuera():
    m = metricas_gps(en_punto=5, fuera=0, sin_gps=5, sin_ref=0)
    assert m["pct_fuera_de_punto"] == 0.0 and m["cobertura_gps"] == 50.0


def test_reglas_de_alerta_gps():
    assert AlertasService.evaluar_reglas_gps(9, 1, 0, 0) == []                       # 10 % no supera 10
    assert [r[1] for r in AlertasService.evaluar_reglas_gps(8, 2, 0, 0)] == ["FUERA"]  # 20 %
    assert [r[1] for r in AlertasService.evaluar_reglas_gps(5, 0, 5, 0)] == ["GPS"]    # cobertura 50 %
    assert AlertasService.evaluar_reglas_gps(0, 0, 0, 0) == []
    assert AlertasService.evaluar_reglas_gps(0, 0, 0, 3) == []                         # cobertura 100 %, nada evaluable


# ---------- integración con BD sintética ----------
def _sembrar(db):
    db.add(model.Zona(zona_id="Z1", distrito="D", cmetfac="0001"))
    db.add(model.Trabajador(ccodprs="T1", nombre="Sintetico"))
    db.add(model.Conexion(ccodcnx="C1", zona_id="Z1", utm_x=REF[0], utm_y=REF[1]))
    db.add(model.Conexion(ccodcnx="C2", zona_id="Z1"))  # sin referencia catastral
    casos = [  # (id, conexion, x, y)
        ("a1", "C1", REF[0] + 10, REF[1]),      # en punto
        ("a2", "C1", REF[0] + 50, REF[1]),      # igual al umbral -> en punto
        ("a3", "C1", REF[0] + 51, REF[1]),      # fuera
        ("a4", "C1", None, None),               # sin GPS
        ("a5", "C2", REF[0], REF[1]),           # sin referencia
    ]
    for aid, cnx, x, y in casos:
        est, dist = clasificar_gps(x, y, REF[0] if cnx == "C1" else None, REF[1] if cnx == "C1" else None)
        db.add(model.Actividad(actividad_id=aid, ccodcnx=cnx, ccodprs="T1", tipo_actividad="Lectura",
                               fecha=date(2026, 3, 1), cmetfac="0001", estado_gps=est, distancia_metros=dist))
        lat, lon = convertir_utm_a_latlon(x, y)
        db.add(model.ActividadLectura(actividad_id=aid, cgpslat=lat, cgpslon=lon,
                                      cutmx=REF[0] if cnx == "C1" else None, cutmy=REF[1] if cnx == "C1" else None))
    db.commit()


@pytest.fixture()
def db(client):
    with client.Session() as s:
        yield s


def test_dashboard_kpis_gps(db):
    _sembrar(db)
    r = KpiLecturaService.obtener_kpis_generales(db, fecha_inicio=date(2026, 3, 1), fecha_fin=date(2026, 3, 1))
    assert (r["lecturas_en_punto"], r["lecturas_fuera_de_punto"], r["lecturas_sin_gps"], r["lecturas_sin_referencia"]) == (2, 1, 1, 1)
    assert r["cobertura_georreferenciada"] == 80.0       # 4 con GPS / 5
    assert r["actividades_fuera_de_punto"] == 33.33      # 1 / 3 con GPS y referencia


def test_recalculo_conserva_intervenciones(db):
    from app.Scrips.recalcular_estado_gps import recalcular_actividades, recalcular_alertas
    _sembrar(db)
    # estado "legado": todo OK / sin estado, y una alerta FUERA con intervención
    for a in db.query(model.Actividad).all():
        a.estado_gps, a.resultado, a.distancia_metros = None, "OK", None
    db.add(model.Usuario(id_usuario="u1", nombre="S", correo="s@e.test", rol="Supervisor"))
    db.add(model.Alerta(alerta_id="ALT-T1-20260301-FUERA", nivel="Alto", kpi="Actividades fuera de punto", motivo="viejo",
                        fecha=date(2026, 3, 1), estado_alerta="En Revisión", ccodprs="T1", zona_id="Z1",
                        valor_actual=1.0, valor_umbral=10.0, prioridad="Alto"))
    db.add(model.Intervencion(alerta_id="ALT-T1-20260301-FUERA", supervisor_id="u1", accion_tomada="Llamada"))
    db.commit()

    res = recalcular_actividades(db)
    assert res["despues"] == {EN_PUNTO: 2, FUERA_DE_PUNTO: 1, SIN_GPS: 1, SIN_REFERENCIA: 1}
    assert {a.resultado for a in db.query(model.Actividad)} == {"En Punto", "Fuera de Punto", "Sin GPS", "Sin Referencia Catastral"}
    ra = recalcular_alertas(db)
    db.commit()
    alerta = db.query(model.Alerta).filter_by(alerta_id="ALT-T1-20260301-FUERA").one()
    assert alerta.valor_actual == 33.33 and alerta.motivo != "viejo"       # actualizada en sitio
    assert alerta.estado_alerta == "En Revisión"                           # estado conservado
    assert db.query(model.Intervencion).filter_by(alerta_id=alerta.alerta_id).count() == 1
    assert ra["alertas_actualizadas"] == 1 and ra["alertas_obsoletas_sin_modificar"] == 0
    # idempotente
    assert recalcular_actividades(db)["actividades_modificadas"] == 0
