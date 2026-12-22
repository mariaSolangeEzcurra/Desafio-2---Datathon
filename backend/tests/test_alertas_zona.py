"""Las alertas deben guardar un zona_id que exista en la tabla zonas (datos sintéticos).

SQLite no verifica las claves foráneas por defecto; aquí se activan para que la prueba
falle igual que PostgreSQL cuando el zona_id no existe.
"""
from datetime import date

import pytest
from sqlalchemy import event

from app import model
from app.Scrips.recalcular_estado_gps import recalcular_alertas
from app.services.geo_utils import EN_PUNTO, FUERA_DE_PUNTO, SIN_GPS
from app.services.Lectura.alertas_service import AlertasService
from app.services.Lectura.reportes_service import ReportesService

F = date(2026, 3, 1)


@pytest.fixture()
def db(db_engine, client):
    @event.listens_for(db_engine, "connect")
    def _activar(conexion, _):
        conexion.execute("PRAGMA foreign_keys=ON")
    with db_engine.connect() as c:
        c.exec_driver_sql("PRAGMA foreign_keys=ON")
    with client.Session() as s:
        yield s


def _sembrar(db, lecturas):
    """lecturas: lista de (zona_id, estado_gps); todas del trabajador T1 y del grupo 1001."""
    for zona_id, distrito in (("Z-ARE-1001", "AREQUIPA"), ("Z-SAC-1001", "SACHACA")):
        db.add(model.Zona(zona_id=zona_id, distrito=distrito, cmetfac="1001"))
    db.add(model.Trabajador(ccodprs="T1", nombre="Sintetico"))
    db.flush()
    for i, (zona_id, _) in enumerate(lecturas):
        db.add(model.Conexion(ccodcnx=f"C{i}", zona_id=zona_id))
    db.flush()
    for i, (_, estado) in enumerate(lecturas):
        db.add(model.Actividad(actividad_id=f"a{i}", ccodcnx=f"C{i}", ccodprs="T1", tipo_actividad="Lectura",
                               fecha=F, cmetfac="1001", estado_gps=estado))
    db.flush()
    for i in range(len(lecturas)):
        db.add(model.ActividadLectura(actividad_id=f"a{i}"))
    # 5 de 10 lecturas: cumplimiento 50 %, debe generar su alerta junto con las de GPS
    db.add(model.ResumenDiarioLector(ccodprs="T1", fecha=F, cantidad_lecturas=10, lecturas_realizadas=5,
                                     cantidad_impedimentos=0, cantidad_observaciones=0, duracion_total_min=5.0))
    db.commit()


LECTURAS = [("Z-ARE-1001", FUERA_DE_PUNTO), ("Z-SAC-1001", SIN_GPS), ("Z-SAC-1001", EN_PUNTO)]


def test_alertas_gps_se_guardan_con_zona_existente(db):
    _sembrar(db, LECTURAS)
    assert AlertasService.evaluar_y_generar_alertas(db, F) == 3
    zonas = {a.alerta_id.rsplit("-", 1)[1]: a.zona_id for a in db.query(model.Alerta)}
    # Sachaca tiene más lecturas; la alerta de cumplimiento no tiene grupo y queda sin zona
    assert zonas == {"GPS": "Z-SAC-1001", "FUERA": "Z-SAC-1001", "CUMP": None}


def test_filtro_por_zona_o_por_grupo(db):
    _sembrar(db, LECTURAS)
    AlertasService.evaluar_y_generar_alertas(db, F)
    assert len(AlertasService.listar_alertas(db, zona_id="Z-SAC-1001")) == 2
    assert len(AlertasService.listar_alertas(db, zona_id="1001")) == 2
    assert AlertasService.listar_alertas(db, zona_id="9999") == []
    assert ReportesService.obtener_resumen_kpis(db, F, F, zona_id="1001")["total_alertas"] == 2


def test_recalculo_crea_alertas_con_zona_existente(db):
    _sembrar(db, LECTURAS)
    assert recalcular_alertas(db)["alertas_nuevas"] == 2
    db.commit()
    assert {a.zona_id for a in db.query(model.Alerta)} == {"Z-SAC-1001"}


def test_actividad_sin_zona_del_grupo_no_pierde_la_alerta(db):
    _sembrar(db, LECTURAS)
    for a in db.query(model.Actividad):
        a.cmetfac = "2002"          # grupo sin zona registrada para esas conexiones
    db.commit()
    assert AlertasService.evaluar_y_generar_alertas(db, F) == 3
    assert {a.zona_id for a in db.query(model.Alerta)} == {None}
