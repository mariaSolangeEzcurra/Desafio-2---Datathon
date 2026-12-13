"""Fase 5: umbrales adaptativos, métodos, muestra anonimizada y evaluación. Solo datos sintéticos."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app import model
from app.services.Lectura.alertas_service import AlertasService
from app.services.umbrales_adaptativos import (ConfigUmbrales, historia_previa, se_dispara, umbral_adaptativo,
                                               umbral_para)
from investigacion.evaluar import evaluar
from investigacion.metodos import METODOS, acuerdo_entre_metodos, evaluar_metodos
from investigacion.muestra import crear_muestra
from investigacion.sintetico import generar

CFG = ConfigUmbrales(modo="adaptativo", metodo="mad", k=3.0, ventana_dias=60, min_muestras=10)


# ------------------------------------------------------------ umbrales adaptativos
def test_defecto_es_fijo(monkeypatch):
    for v in ("UMBRALES_MODO", "UMBRALES_METODO"):
        monkeypatch.delenv(v, raising=False)
    cfg = ConfigUmbrales.desde_entorno()
    assert cfg.modo == "fijo"
    assert umbral_para(None, "Z", "cumplimiento", "bajo", 80.0, date(2026, 1, 1), cfg) == (80.0, "fijo")


def test_configuracion_por_entorno_y_validacion(monkeypatch):
    monkeypatch.setenv("UMBRALES_MODO", "adaptativo")
    monkeypatch.setenv("UMBRALES_K", "2.5")
    cfg = ConfigUmbrales.desde_entorno()
    assert (cfg.modo, cfg.k) == ("adaptativo", 2.5)
    with pytest.raises(ValueError):
        ConfigUmbrales.desde_entorno(modo="otro")


def test_mad_valor_conocido():
    h = [10, 12, 14, 16, 18] * 4                     # mediana 14, MAD 2 -> σ_robusta 2.9652
    u = umbral_adaptativo(h, "bajo", ConfigUmbrales(min_muestras=5, k=2.0))
    assert u == pytest.approx(14 - 2.0 * 1.4826 * 2)
    assert umbral_adaptativo(h, "alto", ConfigUmbrales(min_muestras=5, k=2.0)) == pytest.approx(14 + 2.0 * 1.4826 * 2)


def test_percentil_valor_conocido():
    h = list(range(1, 101))
    cfg = ConfigUmbrales(metodo="percentil", percentil=10, min_muestras=10)
    assert umbral_adaptativo(h, "bajo", cfg) == pytest.approx(np.percentile(h, 10))
    assert umbral_adaptativo(h, "alto", cfg) == pytest.approx(np.percentile(h, 90))


def test_historia_insuficiente_o_sin_dispersion_devuelve_none():
    assert umbral_adaptativo([1, 2, 3], "bajo", ConfigUmbrales(min_muestras=10)) is None
    assert umbral_adaptativo([5.0] * 50, "bajo", ConfigUmbrales(min_muestras=10)) is None     # MAD = 0
    assert umbral_adaptativo([np.nan] * 50, "bajo", ConfigUmbrales(min_muestras=10)) is None


@pytest.mark.parametrize("valor,umbral,dir,esperado", [
    (79.99, 80, "bajo", True), (80.0, 80, "bajo", False), (80.01, 80, "bajo", False),
    (19.99, 20, "alto", False), (20.0, 20, "alto", False), (20.01, 20, "alto", True),
    (np.nan, 80, "bajo", False), (None, 80, "bajo", False),
])
def test_se_dispara_estricto_en_el_umbral(valor, umbral, dir, esperado):
    assert se_dispara(valor, umbral, dir) is esperado


def test_historia_solo_anterior_al_dia_evaluado():
    f0 = date(2026, 3, 10)
    t = pd.DataFrame({"zona": ["A"] * 6, "fecha": [f0 + timedelta(days=d) for d in (-100, -30, -1, 0, 1, 5)],
                      "cumplimiento": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]})
    h = historia_previa(t, "A", "cumplimiento", f0, ConfigUmbrales(ventana_dias=60))
    assert sorted(h) == [2.0, 3.0]                   # excluye el propio día, el futuro y lo fuera de ventana


def test_umbral_no_cambia_si_se_modifica_hoy_o_el_futuro():
    f0 = date(2026, 3, 10)
    rng = np.random.default_rng(0)
    t = pd.DataFrame({"zona": "A", "fecha": [f0 - timedelta(days=d) for d in range(1, 41)],
                      "cumplimiento": rng.normal(90, 3, 40)})
    extra = pd.DataFrame({"zona": "A", "fecha": [f0 + timedelta(days=d) for d in range(0, 5)], "cumplimiento": [0.0] * 5})
    a = umbral_para(t, "A", "cumplimiento", "bajo", 80.0, f0, CFG)
    b = umbral_para(pd.concat([t, extra]), "A", "cumplimiento", "bajo", 80.0, f0, CFG)
    assert a == b and a[1] == "adaptativo"


# --------------------------------------------------- motor de alertas (integración)
@pytest.fixture()
def db(client):
    with client.Session() as s:
        yield s


def _historia_lectura(db, zona="0001", dias=40, hoy=date(2026, 3, 1), cumplimiento_hoy=85):
    db.add(model.Zona(zona_id="Z1", distrito="D", cmetfac=zona))
    db.add(model.Trabajador(ccodprs="T1", nombre="Sintetico"))
    for d in range(1, dias + 1):
        real = 93 + (d % 5)                           # 93..97
        db.add(model.ResumenDiarioLector(ccodprs="T1", fecha=hoy - timedelta(days=d), cantidad_lecturas=100,
                                         lecturas_realizadas=real, cantidad_impedimentos=0, cantidad_observaciones=0,
                                         cmetfac=zona, duracion_total_min=real * 1.0))
    db.add(model.ResumenDiarioLector(ccodprs="T1", fecha=hoy, cantidad_lecturas=100, lecturas_realizadas=cumplimiento_hoy,
                                     cantidad_impedimentos=0, cantidad_observaciones=0, cmetfac=zona,
                                     duracion_total_min=cumplimiento_hoy * 1.0))
    db.commit()


def _kpis(db):
    return {a.kpi: a for a in db.query(model.Alerta).all()}


def test_motor_fijo_por_defecto_no_alerta_con_85(db):
    _historia_lectura(db)
    AlertasService.evaluar_y_generar_alertas(db, date(2026, 3, 1))
    assert "Cumplimiento de lectura" not in _kpis(db)


def test_motor_adaptativo_alerta_con_85_y_registra_su_umbral(db):
    _historia_lectura(db)
    AlertasService.evaluar_y_generar_alertas(db, date(2026, 3, 1), modo_umbral="adaptativo")
    a = _kpis(db)["Cumplimiento de lectura"]
    assert 85 < a.valor_umbral < 95 and a.valor_actual == 85.0     # umbral de la zona, no 80


def test_motor_adaptativo_sin_historia_usa_fijo(db):
    _historia_lectura(db, dias=5)                     # < 30 jornadas de historia
    AlertasService.evaluar_y_generar_alertas(db, date(2026, 3, 1), modo_umbral="adaptativo")
    assert "Cumplimiento de lectura" not in _kpis(db)  # 85 >= 80 con el umbral fijo


def test_endpoint_acepta_modo_y_lo_valida(client, token_de):
    h = {"Authorization": f"Bearer {token_de('Supervisor')}"}
    assert client.post("/api/alertas/evaluar?modo_umbral=adaptativo", headers=h).status_code == 200
    assert client.post("/api/alertas/evaluar?modo_umbral=raro", headers=h).status_code == 422


# ------------------------------------------------------------------- métodos
@pytest.fixture(scope="module")
def tabla():
    return generar("lectura", n_zonas=2, n_trabajadores_por_zona=4, n_dias=70, semilla=3)


@pytest.fixture(scope="module")
def flags(tabla):
    return evaluar_metodos(tabla.drop(columns="_verdad_sintetica"), "lectura", CFG, semilla=5, arboles=20)


def test_generador_sintetico_es_reproducible():
    a, b = generar(semilla=9, n_dias=20), generar(semilla=9, n_dias=20)
    pd.testing.assert_frame_equal(a, b)


def test_metodos_son_deterministas(tabla, flags):
    otra = evaluar_metodos(tabla.drop(columns="_verdad_sintetica"), "lectura", CFG, semilla=5, arboles=20)
    pd.testing.assert_frame_equal(flags, otra)


def test_metodos_no_usan_datos_futuros(tabla, flags):
    """Alterar por completo las jornadas posteriores a D no cambia ninguna marca de días <= D."""
    corte = sorted(tabla["fecha"].unique())[45]
    t2 = tabla.drop(columns="_verdad_sintetica").copy()
    futuro = t2["fecha"] > corte
    t2.loc[futuro, ["cumplimiento", "productividad"]] = 0.0
    nuevo = evaluar_metodos(t2, "lectura", CFG, semilla=5, arboles=20)
    cols = [f"flag_{m}" for m in METODOS] + ["comparable"]
    antes, despues = flags[flags["fecha"] <= corte], nuevo[nuevo["fecha"] <= corte]
    pd.testing.assert_frame_equal(antes[cols].reset_index(drop=True), despues[cols].reset_index(drop=True))


def test_primeros_dias_no_son_comparables(flags):
    # min_muestras=10 y 4 trabajadores por zona: el primer día no tiene historia alguna
    assert not flags[flags["fecha"] == flags["fecha"].min()]["comparable"].any()
    assert flags["comparable"].sum() > 0


def test_acuerdo_entre_metodos_formato_y_rangos(flags):
    a = acuerdo_entre_metodos(flags)
    assert len(a) == 10                                # C(5,2)
    assert a["jaccard"].between(0, 1).all() and a["kappa_cohen"].between(-1, 1).all()
    assert (a["alertan_ambos"] + a["alertan_solo_a"] + a["alertan_solo_b"] <= a["n_jornadas"]).all()


# ------------------------------------------------------------ muestra anonimizada
def test_muestra_estratificada_anonima_con_y_sin_alerta(flags):
    anon, clave = crear_muestra(flags, "lectura", 60, semilla=1, sal="sal-de-prueba")
    # incluye jornadas SIN ninguna alerta y CON alerta
    assert "0" in set(clave["estrato"]) and len(set(clave["estrato"]) - {"0"}) >= 1
    # el archivo para etiquetar no revela métodos, estratos, fechas ni códigos reales
    prohibidas = {"ccodprs", "fecha", "zona", "estrato", "peso", "N_h", "n_h"} | {f"flag_{m}" for m in METODOS}
    assert not prohibidas & set(anon.columns)
    texto = anon.astype(str).to_csv()
    assert not any(c in texto for c in flags["ccodprs"].unique()[:20])
    assert anon["etiqueta"].eq("").all()
    assert set(anon["id_muestra"]) == set(clave["id_muestra"]) and anon["id_muestra"].is_unique


def test_muestra_pesos_reconstruyen_la_poblacion_y_es_reproducible(flags):
    anon, clave = crear_muestra(flags, "lectura", 60, semilla=1, sal="s")
    poblacion = int(flags["comparable"].sum())
    assert clave["peso"].sum() == pytest.approx(poblacion)          # Σ w = N
    anon2, clave2 = crear_muestra(flags, "lectura", 60, semilla=1, sal="s")
    pd.testing.assert_frame_equal(clave, clave2)
    assert crear_muestra(flags, "lectura", 60, semilla=2, sal="s")[1]["id_muestra"].tolist() != [] 


def test_seudonimo_depende_de_la_sal(flags):
    a, _ = crear_muestra(flags, "lectura", 30, semilla=1, sal="x")
    b, _ = crear_muestra(flags, "lectura", 30, semilla=1, sal="y")
    assert set(a["trabajador_anon"]) != set(b["trabajador_anon"])


# ------------------------------------------------- evaluación con corrección de muestreo
def _caso_conocido():
    """Población 1000 comparables: 100 con alerta del método (todas verdaderas) y 900 sin alerta (90 verdaderas).
    Muestra: 50 con alerta (pesos 2) y 50 sin alerta (pesos 18, 5 verdaderas)."""
    filas = []
    for i in range(50):
        filas.append({"id_muestra": f"A{i}", "estrato": "1", "N_h": 100, "n_h": 50, "flag_fijo": True, "y": 1})
    for i in range(50):
        filas.append({"id_muestra": f"B{i}", "estrato": "0", "N_h": 900, "n_h": 50, "flag_fijo": False, "y": 1 if i < 5 else 0})
    d = pd.DataFrame(filas)
    for m in METODOS:
        if f"flag_{m}" not in d:
            d[f"flag_{m}"] = False
    return d.drop(columns="y"), pd.DataFrame({"id_muestra": d["id_muestra"], "etiqueta": [str(int(v)) for v in
            [1] * 50 + [1 if i < 5 else 0 for i in range(50)]]})


def test_correccion_por_muestreo_cambia_exhaustividad():
    clave, etiquetas = _caso_conocido()
    res, n_sin = evaluar(clave, etiquetas, B=300, semilla=1)
    f = res[res["metodo"] == "fijo"].iloc[0]
    assert n_sin == 0
    assert f["precision"] == pytest.approx(1.0)
    assert f["exhaustividad"] == pytest.approx(100 / 190)             # 0.526 corregida
    naive = 50 / (50 + 5)                                              # 0.909 sin corregir
    assert abs(f["exhaustividad"] - naive) > 0.3
    assert f["exhaustividad_ic95_inf"] <= f["exhaustividad"] <= f["exhaustividad_ic95_sup"]
    assert f["f1"] == pytest.approx(2 * 100 / (2 * 100 + 0 + 90))


def test_evaluacion_sin_etiquetas_no_calcula_nada():
    clave, etiquetas = _caso_conocido()
    etiquetas["etiqueta"] = ""
    res, n_sin = evaluar(clave, etiquetas, B=10)
    assert res is None and n_sin == 100


def test_evaluacion_ignora_filas_sin_etiquetar_y_acepta_si_no():
    clave, etiquetas = _caso_conocido()
    etiquetas["etiqueta"] = etiquetas["etiqueta"].map({"1": "Si", "0": "no"})
    etiquetas.loc[:4, "etiqueta"] = ""
    res, n_sin = evaluar(clave, etiquetas, B=50)
    assert n_sin == 5 and res["n_etiquetadas"].iloc[0] == 95


# ------------------------------------------------------- tablas día-trabajador desde la BD
def test_tabla_lectura_dia_trabajador(db):
    from app.services.jornadas import tabla_lectura
    db.add(model.Zona(zona_id="Z1", distrito="D", cmetfac="0001"))
    db.add(model.Trabajador(ccodprs="T1", nombre="S"))
    db.add(model.Trabajador(ccodprs="T2", nombre="S2"))
    db.add(model.Conexion(ccodcnx="C1", zona_id="Z1"))
    f = date(2026, 3, 1)
    db.add(model.ResumenDiarioLector(ccodprs="T1", fecha=f, cantidad_lecturas=10, lecturas_realizadas=8,
                                     cantidad_impedimentos=1, cantidad_observaciones=2, cmetfac="0001", duracion_total_min=60))
    db.add(model.ResumenDiarioLector(ccodprs="T2", fecha=f, cantidad_lecturas=0, lecturas_realizadas=0, cmetfac="0001"))
    db.add(model.Actividad(actividad_id="a", ccodcnx="C1", ccodprs="T1", tipo_actividad="Lectura", fecha=f,
                           cmetfac="0001", estado_gps="en_punto"))
    db.add(model.Actividad(actividad_id="b", ccodcnx="C1", ccodprs="T1", tipo_actividad="Lectura", fecha=f,
                           cmetfac="0001", estado_gps="sin_gps"))
    db.commit()
    t = tabla_lectura(db).set_index("ccodprs")
    assert len(t) == 2                                              # una fila por trabajador y día
    a = t.loc["T1"]
    assert (a["cumplimiento"], a["impedimentos_pct"], a["observaciones_pct"]) == (80.0, 10.0, 25.0)
    assert a["productividad"] == 8.0 and a["tiempo_prom"] == 7.5
    assert a["cobertura_gps"] == 50.0 and a["fuera_pct"] == 0.0     # 1 de 2 con GPS; 0 de 1 evaluable fuera
    b = t.loc["T2"]                                                 # sin denominadores -> no evaluable, no 0
    assert b[["cumplimiento", "productividad", "tiempo_prom", "cobertura_gps", "fuera_pct"]].isna().all()


def test_tabla_cortes_dia_trabajador(db):
    from app.services.jornadas import tabla_cortes
    db.add(model.Zona(zona_id="Z1", distrito="D", cmetfac="0001"))
    db.add(model.Trabajador(ccodprs="T1", nombre="S"))
    db.add(model.Conexion(ccodcnx="C1", zona_id="Z1"))
    f = date(2026, 3, 1)
    for i, (sit, gps) in enumerate([("E", True), ("E", True), ("S", False), ("A", True)]):
        db.add(model.OrdenCorte(ccodprg=f"P{i}", dgenprg=f, ccodprs="T1", ccodcnx="C1", cmetfac="0001", csitreg=sit,
                                cutmx=280000.0 if gps else None, cutmy=8100000.0 if gps else None))
    db.commit()
    r = tabla_cortes(db).iloc[0]
    assert (r["n_ordenes"], r["cumplimiento"], r["impedimentos_pct"], r["cobertura_gps"]) == (4, 50.0, 25.0, 75.0)


def test_cli_extremo_a_extremo_con_etiquetas_simuladas(tmp_path):
    """comparar -> muestra -> (etiquetas simuladas) -> evaluar, con datos sintéticos."""
    from investigacion import comparar, evaluar as ev, muestra
    out = str(tmp_path)
    comparar.main(["--proceso", "cortes", "--sintetico", "--salida", out, "--min-muestras", "10", "--arboles", "20"])
    muestra.main(["--flags", f"{out}/flags_cortes.csv", "--proceso", "cortes", "--n", "40", "--sal", "x", "--salida", out])
    anon = pd.read_csv(f"{out}/muestra_para_etiquetar_cortes.csv")
    anon["etiqueta"] = np.arange(len(anon)) % 2                    # etiquetas simuladas
    anon.to_csv(f"{out}/etiquetada.csv", index=False)
    ev.main(["--clave", f"{out}/clave_muestra_cortes.csv", "--etiquetas", f"{out}/etiquetada.csv",
             "--proceso", "cortes", "--salida", out, "--replicas", "50"])
    m = pd.read_csv(f"{out}/metricas_cortes.csv")
    assert set(m["metodo"]) == set(METODOS) and m["f1"].between(0, 1).all()
