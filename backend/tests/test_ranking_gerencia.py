"""El ranking de Gerencia usa los valores del periodo consultado, no los del último día (datos sintéticos)."""
from datetime import date

import pytest

from app import model


@pytest.fixture()
def ranking(client, token_de):
    # (trabajador, día, lecturas, minutos, eficiencia); el 3 de marzo queda fuera del periodo de dos días
    filas = [("T1", 1, 100, 200.0, 0.9), ("T1", 2, 80, 160.0, 0.7), ("T1", 3, 10, 50.0, 0.1),
             ("T2", 1, 50, 120.0, 0.6), ("T2", 2, 50, 130.0, 0.6), ("T2", 3, 90, 180.0, 1.0)]
    with client.Session() as db:
        for t in ("T1", "T2"):
            db.add(model.Trabajador(ccodprs=t, nombre=t))
        for t, dia, n, minutos, e in filas:
            db.add(model.ResumenDiarioLector(ccodprs=t, fecha=date(2026, 3, dia), cantidad_lecturas=n,
                                             lecturas_realizadas=n, duracion_total_min=minutos, eficiencia=e))
        db.commit()
    cab = {"Authorization": f"Bearer {token_de('Gerencia')}"}

    def _pedir(inicio, fin):
        r = client.get("/api/gerencia/rankings/personal", headers=cab,
                       params={"fecha_inicio": f"2026-03-{inicio:02d}", "fecha_fin": f"2026-03-{fin:02d}"})
        assert r.status_code == 200
        return [(x["ccodprs"], x["eficiencia"], x["lecturas_realizadas"], x["duracion_total_min"])
                for x in r.json()["ranking"]]
    return _pedir


def test_valores_del_periodo(ranking):
    assert ranking(1, 2) == [("T1", 0.8, 180, 360.0), ("T2", 0.6, 100, 250.0)]


def test_cambiar_el_periodo_cambia_el_ranking(ranking):
    assert ranking(3, 3) == [("T2", 1.0, 90, 180.0), ("T1", 0.1, 10, 50.0)]


def test_eficiencia_cero_no_se_reemplaza_por_otro_dia(client, ranking):
    with client.Session() as db:
        db.query(model.ResumenDiarioLector).filter_by(ccodprs="T1", fecha=date(2026, 3, 1)).update({"eficiencia": 0.0})
        db.commit()
    assert ("T1", 0.0, 100, 200.0) in ranking(1, 1)
