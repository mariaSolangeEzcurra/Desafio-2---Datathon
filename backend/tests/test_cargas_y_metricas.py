"""Cargas (recarga, reversión, métricas), latencia y exportación agregada. Todo sintético."""
import io
from datetime import date

import pandas as pd
import pytest

from app import model
from app.services.geo_utils import convertir_utm_a_latlon

PRS_LECTURA = "00000001"
# Posición del lector (lat, lon) a 10 m y a 200 m al este de la conexión sintética
LECTOR = {d: convertir_utm_a_latlon(280000.0 + d, 8100000.0) for d in (10, 200)}


def _excel(df) -> bytes:
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()


def _lecturas_df(n=4):
    filas = []
    for i in range(n):
        filas.append({
            "CCODCNX": f"C{i}", "CMETFAC": "0001", "DISTRITO": "DISTRITO X", "CCODPRS": PRS_LECTURA,
            "DLECTUR": "2026-03-01", "HORA": 8, "MIN": i, "SEGUNDO": 0,
            # i=0 en punto, 1 fuera de punto, 2 sin GPS, 3 sin referencia
            "UTM_X": None if i == 3 else 280000.0, "UTM_Y": None if i == 3 else 8100000.0,
            "CGPSLAT": None if i == 2 else LECTOR[200 if i == 1 else 10][0],
            "CGPSLON": None if i == 2 else LECTOR[200 if i == 1 else 10][1],
        })
    return pd.DataFrame(filas)


def _cortes_df(estados=("E", "S", "A")):
    return pd.DataFrame([{
        "CCODPRG": f"P{i}", "DGENPRG": "2026-03-01", "CMETFAC": "0001", "CTIPPRG": 1, "CCODCNX": f"K{i}",
        "NTOTDEU": 10.0 * (i + 1), "NMESDEU": 2, "DEJECUC": "2026-03-02" if s == "E" else None,
        "CSITREG": s, "DISTRITO": "DISTRITO X", "CNOMPRS": "OPERARIO SINTETICO", "CCODPRS": "00000009",
    } for i, s in enumerate(estados)])


@pytest.fixture()
def ti(token_de):
    return {"Authorization": f"Bearer {token_de('TI')}"}


def _subir_lecturas(client, ti, df):
    return client.post("/api/lecturas/upload-excel", headers=ti,
                       files={"file": ("lecturas.xlsx", _excel(df))}, data={"proceso": "Lectura"})


def _subir_cortes(client, ti, df):
    return client.post("/api/cortes/cargas/upload", headers=ti,
                       files={"file": ("cortes.xlsx", _excel(df))}, data={"proceso": "CORTE_OPERATIVO"})


def _ultima_carga(client):
    with client.Session() as s:
        return s.query(model.RegistroCarga).order_by(model.RegistroCarga.id_carga.desc()).first().id_carga


def _cuenta(client, modelo):
    with client.Session() as s:
        return s.query(modelo).count()


# ------------------------------------------------------------------ lecturas
def test_carga_lecturas_clasifica_gps_y_registra_metricas(client, ti):
    r = _subir_lecturas(client, ti, _lecturas_df())
    assert r.status_code == 200, r.text
    assert r.json()["registros_insertados"] == 4
    with client.Session() as s:
        estados = {a.estado_gps for a in s.query(model.Actividad)}
        assert estados == {"en_punto", "fuera_de_punto", "sin_gps", "sin_referencia"}
        c = s.query(model.RegistroCarga).one()
        assert (c.filas_leidas, c.registros_insertados, c.registros_error) == (4, 4, 0)
        assert c.duracion_ms is not None and c.duracion_ms >= 0


def test_recarga_del_mismo_archivo_no_duplica_y_queda_registrada_como_fallida(client, ti):
    assert _subir_lecturas(client, ti, _lecturas_df()).status_code == 200
    r = _subir_lecturas(client, ti, _lecturas_df())
    assert r.status_code == 400                           # todo rechazado como ya existente
    assert _cuenta(client, model.Actividad) == 4          # sin duplicados
    with client.Session() as s:
        fallida = s.query(model.RegistroCarga).filter_by(estado="Fallido").one()
        assert (fallida.filas_leidas, fallida.registros_insertados, fallida.registros_error) == (4, 0, 4)
        assert fallida.duracion_ms is not None


def test_reversion_de_lote_lecturas(client, ti):
    _subir_lecturas(client, ti, _lecturas_df())
    id_carga = _ultima_carga(client)
    r = client.delete(f"/api/lecturas/historial/{id_carga}", headers=ti)
    assert r.status_code == 200
    assert _cuenta(client, model.Actividad) == 0
    assert _cuenta(client, model.ActividadLectura) == 0
    assert _cuenta(client, model.RegistroCarga) == 0


def test_reversion_solo_afecta_a_su_lote(client, ti):
    _subir_lecturas(client, ti, _lecturas_df(2))
    a = _ultima_carga(client)
    df2 = _lecturas_df(2)
    df2["HORA"] = 9                                       # otras actividades distintas
    _subir_lecturas(client, ti, df2)
    client.delete(f"/api/lecturas/historial/{a}", headers=ti)
    assert _cuenta(client, model.Actividad) == 2


def test_lectura_con_archivo_invalido(client, ti):
    r = _subir_lecturas(client, ti, pd.DataFrame({"X": [1]}))
    assert r.status_code == 400


# -------------------------------------------------------------------- cortes
def test_carga_cortes_registra_metricas_y_estados(client, ti):
    r = _subir_cortes(client, ti, _cortes_df())
    assert r.status_code == 200, r.text
    with client.Session() as s:
        assert sorted(o.csitreg for o in s.query(model.OrdenCorte)) == ["A", "E", "S"]
        c = s.query(model.RegistroCarga).one()
        assert (c.filas_leidas, c.registros_insertados, c.registros_error) == (3, 3, 0)


def test_cortes_csitreg_vacio_no_se_inventa_como_sin_accion(client, ti):
    df = _cortes_df(("E",))
    df["CSITREG"] = None
    assert _subir_cortes(client, ti, df).status_code == 200
    with client.Session() as s:
        assert s.query(model.OrdenCorte).one().csitreg is None


def test_reversion_de_lote_cortes(client, ti):
    id_carga = _subir_cortes(client, ti, _cortes_df()).json()["id_carga"]
    assert client.delete(f"/api/cortes/cargas/historial/{id_carga}", headers=ti).status_code == 200
    assert _cuenta(client, model.OrdenCorte) == 0
    assert _cuenta(client, model.RegistroCarga) == 0


@pytest.mark.xfail(strict=True, reason="Hallazgo: la carga de cortes no es idempotente. Falta definir la llave de "
                                       "negocio de una orden (¿CCODPRG+CCODCNX?) y si una recarga actualiza o rechaza.")
def test_recarga_del_mismo_archivo_de_cortes_no_duplica(client, ti):
    _subir_cortes(client, ti, _cortes_df())
    _subir_cortes(client, ti, _cortes_df())
    assert _cuenta(client, model.OrdenCorte) == 3


# ------------------------------------------------------------------- latencia
def test_latencia_se_registra_con_ruta_plantilla(client, ti, monkeypatch):
    monkeypatch.setattr("app.metricas.SessionLocal", client.Session)
    client.get("/api/alertas/ALT-123", headers={"Authorization": ti["Authorization"]})   # 403 para TI, igualmente se mide
    client.get("/health")
    with client.Session() as s:
        filas = s.query(model.MetricaEndpoint).all()
    rutas = {f.ruta for f in filas}
    assert "/api/alertas/{alerta_id}" in rutas          # plantilla: no se guarda el id real
    assert not any("ALT-123" in r for r in rutas)
    assert "/health" not in rutas
    assert all(f.duracion_ms >= 0 for f in filas)


def test_latencia_se_puede_desactivar(client, monkeypatch):
    monkeypatch.setattr("app.metricas.SessionLocal", client.Session)
    monkeypatch.setenv("METRICAS_LATENCIA", "0")
    client.get("/api/alertas/x")
    assert _cuenta(client, model.MetricaEndpoint) == 0


def test_fallo_al_guardar_latencia_no_rompe_la_respuesta(client, monkeypatch):
    def roto():
        raise RuntimeError("bd caída")
    monkeypatch.setattr("app.metricas.SessionLocal", roto)
    assert client.get("/api/alertas/x").status_code == 401


# ---------------------------------------------------------------- exportación
def test_exportacion_solo_cifras_agregadas(client, ti, monkeypatch):
    from app.Scrips.exportar_metricas import COLUMNAS, recolectar
    monkeypatch.setattr("app.metricas.SessionLocal", client.Session)
    _subir_lecturas(client, ti, _lecturas_df())
    _subir_cortes(client, ti, _cortes_df())
    for _ in range(20):
        client.get("/api/alertas/", headers=ti)
    with client.Session() as s:
        s.add(model.Alerta(alerta_id="A1", nivel="Alto", kpi="K", motivo="m", fecha=date(2026, 3, 1),
                           estado_alerta="Pendiente", prioridad="Alto", ccodprs=None))
        s.commit()
        filas = recolectar(s)
    assert all(len(f) == len(COLUMNAS) for f in filas)
    d = {(f[0], f[1], f[2], f[3], f[4]): f[5] for f in filas}
    assert d[("registros", "ordenes_corte", "", "", "filas")] == 3
    assert d[("cargas", "Lectura", "TI", "Exitoso", "filas_leidas")] == 4
    assert d[("cargas", "Lectura", "TI", "Exitoso", "filas_insertadas")] == 4
    assert d[("cargas", "CORTE_OPERATIVO", "CORTE", "Exitoso", "filas_insertadas")] == 3
    assert d[("alertas", "K", "Alto", "Pendiente", "n_alertas")] == 1
    assert d[("latencia", "GET", "/api/alertas/", "", "n_peticiones")] == 20
    p50, p95 = d[("latencia", "GET", "/api/alertas/", "", "p50_ms")], d[("latencia", "GET", "/api/alertas/", "", "p95_ms")]
    assert 0 <= p50 <= p95
    # nada identificable: ningún código de trabajador/conexión/nombre aparece en el CSV
    texto = " ".join(str(c) for f in filas for c in f)
    for prohibido in (PRS_LECTURA, "OPERARIO", "DISTRITO X", "C0", "K0"):
        assert prohibido not in texto
