"""La validación usa el GPS del lector y no la coordenada de la conexión (datos sintéticos)."""
import io
from datetime import date

import pandas as pd
import pytest

from app import model
from app.Scrips.recalcular_estado_gps import corregir_referencias, recalcular_actividades
from app.services.geo_utils import EN_PUNTO, FUERA_DE_PUNTO, SIN_GPS, convertir_utm_a_latlon, posicion_lector
from app.services.Lectura.alertas_service import AlertasService
from app.services.Lectura.mapas_service import MapasService
from app.services.Lectura.uploadLectura_service import procesar_archivo_excel

CNX = (229000.0, 8184000.0)          # ubicación de la conexión (CUTMX, CUTMY)
RELLENO = (231500.0, 8185000.0)      # mismo punto para todas las conexiones
F = date(2026, 3, 1)


@pytest.fixture()
def db(client):
    with client.Session() as s:
        yield s


def _cargar(db, gps, columnas_gps=True, nombre="l.xlsx", **extra):
    """gps: lista de (lat, lon), una por conexión."""
    filas = []
    for i, (lat, lon) in enumerate(gps):
        f = {"CCODCNX": f"C{i}", "CMETFAC": "1001", "DISTRITO": "DISTRITO X", "CCODPRS": "00000001",
             "DLECTUR": "2026-03-01", "HORA": 8, "MIN": i, "SEGUNDO": 0, "CUTMX": CNX[0], "CUTMY": CNX[1], **extra}
        if columnas_gps:
            f.update(CGPSLAT=lat, CGPSLON=lon)
        filas.append(f)
    buf = io.BytesIO()
    pd.DataFrame(filas).to_excel(buf, index=False)
    return procesar_archivo_excel(buf.getvalue(), nombre, "Lectura", db)


def _estados(db):
    return {a.ccodcnx: (a.estado_gps, a.distancia_metros) for a in db.query(model.Actividad)}


def _a(metros):
    return convertir_utm_a_latlon(CNX[0] + metros, CNX[1])


@pytest.mark.parametrize("lat,lon", [(None, None), ("", ""), (0, 0), (9999, 9999), (1e10, 1e10),
                                     (float("nan"), -71.5), (float("inf"), -71.5), (40.4, -3.7), ("abc", "x")])
def test_posicion_invalida_del_lector(lat, lon):
    assert posicion_lector(lat, lon) == (None, None, None, None)


def test_posicion_valida_con_varios_nueves():
    lat, lon, x, y = posicion_lector(-16.399991, -71.539999)
    assert (lat, lon) == (-16.399991, -71.539999) and 225000 < x < 235000 and 8180000 < y < 8190000


def test_copia_de_la_conexion_no_es_gps_del_lector():
    assert posicion_lector(*_a(0), *CNX) == (None, None, None, None)
    assert posicion_lector(*_a(1), *CNX)[2] == pytest.approx(CNX[0] + 1, abs=0.01)


def test_carga_compara_lector_con_conexion(db):
    _cargar(db, [_a(8), _a(200), (None, None), _a(0)])
    e = _estados(db)
    assert e["C0"] == (EN_PUNTO, pytest.approx(8, abs=0.02))
    assert e["C1"] == (FUERA_DE_PUNTO, pytest.approx(200, abs=0.02))
    assert e["C2"] == e["C3"] == (SIN_GPS, None)


@pytest.mark.parametrize("columnas_gps", [False, True])
def test_archivo_sin_gps_del_lector_no_se_evalua(db, columnas_gps):
    _cargar(db, [_a(0), _a(0)], columnas_gps=columnas_gps)     # sin columnas, o con la coordenada copiada
    assert set(_estados(db).values()) == {(None, None)}
    assert {a.resultado for a in db.query(model.Actividad)} == {"GPS no incluido"}
    assert {(d.cgpslat, d.cgpslon) for d in db.query(model.ActividadLectura)} == {(None, None)}
    assert AlertasService.evaluar_y_generar_alertas(db, F) == 0


def test_la_carga_reemplaza_una_referencia_de_relleno(db):
    db.add(model.Zona(zona_id="Z-DIS-1001", distrito="DISTRITO X", cmetfac="1001"))
    db.add(model.Conexion(ccodcnx="C0", zona_id="Z-DIS-1001", utm_x=RELLENO[0], utm_y=RELLENO[1]))
    db.commit()
    _cargar(db, [_a(8)])
    c = db.query(model.Conexion).one()
    assert (c.utm_x, c.utm_y) == CNX and _estados(db)["C0"][0] == EN_PUNTO


def test_recalculo_corrige_referencia_y_descarta_copias(db):
    _cargar(db, [_a(8), _a(200)])
    _cargar(db, [_a(0)], nombre="copia.xlsx", HORA=9)
    # estado heredado: referencia de relleno, copia convertida guardada como GPS y todo "en punto"
    for c in db.query(model.Conexion):
        c.utm_x, c.utm_y = RELLENO
    for a in db.query(model.Actividad):
        a.estado_gps, a.distancia_metros = EN_PUNTO, 0.0
    for d in db.query(model.ActividadLectura).filter(model.ActividadLectura.cgpslat.is_(None)):
        d.cgpslat, d.cgpslon = _a(0)
    db.commit()
    assert corregir_referencias(db) == 2
    assert recalcular_actividades(db)["despues"] == {EN_PUNTO: 1, FUERA_DE_PUNTO: 1, "no_evaluada": 1}
    assert corregir_referencias(db) == 0                       # idempotente
    assert recalcular_actividades(db)["actividades_modificadas"] == 0


def test_mapas_usan_la_ubicacion_de_la_conexion(db):
    _cargar(db, [_a(200), (None, None)], CIMPLEC="13")
    d = MapasService.obtener_discrepancias_espaciales(db)["elementos"]
    assert len(d) == 1 and d[0]["teorica"]["lat"] == pytest.approx(_a(0)[0], abs=1e-7)
    assert d[0]["real"]["lng"] == pytest.approx(_a(200)[1], abs=1e-7)
    calor = MapasService.obtener_heatmap_impedimentos(db)["puntos"]
    assert {round(p["lng"], 6) for p in calor} == {round(_a(200)[1], 6), round(_a(0)[1], 6)}
