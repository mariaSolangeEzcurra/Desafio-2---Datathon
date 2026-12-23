"""Atención de alertas: el supervisor registrado es siempre el usuario de la sesión (datos sintéticos)."""
from datetime import date

import pytest

from app import model

F = date(2026, 3, 1)
URL = "/api/alertas/ALT-1/estado"


@pytest.fixture()
def alerta(client):
    with client.Session() as db:
        db.add(model.Trabajador(ccodprs="T1", nombre="Sintetico"))
        db.add(model.Alerta(alerta_id="ALT-1", nivel="Medio", kpi="Productividad de lectura", motivo="Sintetico",
                            fecha=F, ccodprs="T1"))
        db.commit()


def _cab(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("rol", ["Supervisor", "Coordinador"])
def test_guarda_la_atencion_a_nombre_de_la_sesion(client, token_de, alerta, rol):
    r = client.patch(URL, headers=_cab(token_de(rol)), json={"estado_alerta": "Resuelto", "comentario": "Verificado"})
    assert r.status_code == 200
    assert (r.json()["supervisor_id"], r.json()["supervisor_nombre"]) == (f"u-{rol}-Activo", rol)
    with client.Session() as db:
        i = db.query(model.Intervencion).one()
        assert (i.alerta_id, i.supervisor_id) == ("ALT-1", f"u-{rol}-Activo")
        assert "Resuelto" in i.accion_tomada and "Verificado" in i.accion_tomada


def test_no_se_puede_atender_a_nombre_de_otra_persona(client, token_de, alerta):
    token_de("Coordinador")
    r = client.patch(URL, headers=_cab(token_de("Supervisor")),
                     json={"estado_alerta": "Escalada", "comentario": "x", "supervisor_id": "u-Coordinador-Activo"})
    assert r.status_code == 200 and r.json()["supervisor_id"] == "u-Supervisor-Activo"
    with client.Session() as db:
        assert db.query(model.Intervencion).one().supervisor_id == "u-Supervisor-Activo"


def test_cada_cambio_conserva_a_su_autor(client, token_de, alerta):
    for rol, estado in (("Supervisor", "En Revisión"), ("Coordinador", "Resuelto")):
        assert client.patch(URL, headers=_cab(token_de(rol)),
                            json={"estado_alerta": estado, "comentario": "x"}).status_code == 200
    with client.Session() as db:
        autores = [i.supervisor_id for i in db.query(model.Intervencion).order_by(model.Intervencion.id_intervencion)]
    assert autores == ["u-Supervisor-Activo", "u-Coordinador-Activo"]


def test_el_detalle_muestra_quien_atendio(client, token_de, alerta):
    cab = _cab(token_de("Supervisor"))
    assert client.get("/api/alertas/ALT-1", headers=cab).json()["supervisor_nombre"] is None
    client.patch(URL, headers=cab, json={"estado_alerta": "Resuelto", "comentario": "x"})
    assert client.get("/api/alertas/ALT-1", headers=cab).json()["supervisor_nombre"] == "Supervisor"


def test_sin_comentario_no_se_registra(client, token_de, alerta):
    r = client.patch(URL, headers=_cab(token_de("Supervisor")), json={"estado_alerta": "Resuelto", "comentario": ""})
    assert r.status_code == 422
    with client.Session() as db:
        assert db.query(model.Intervencion).count() == 0
