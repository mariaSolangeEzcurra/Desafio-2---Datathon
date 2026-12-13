"""Recalcula el estado GPS de las lecturas ya cargadas y sus alertas GPS.

Uso (desde backend/):
    python -m app.Scrips.recalcular_estado_gps            # simulación (no escribe)
    python -m app.Scrips.recalcular_estado_gps --aplicar  # escribe

Reglas de seguridad:
  * Idempotente: puede ejecutarse varias veces (p. ej. tras cambiar RADIO_FUERA_PUNTO_M).
  * Nunca borra alertas ni intervenciones. Las alertas GPS/FUERA existentes se
    actualizan en sitio (valor, umbral, motivo, nivel) conservando alerta_id,
    estado_alerta, comentario, supervisor e intervenciones.
  * Alertas que ya no se dispararían con la regla nueva NO se modifican: se
    listan como "obsoletas" para que las revise un supervisor.
  * Solo se tocan las actividades con detalle de lectura (ActividadLectura).
"""
import argparse
from collections import defaultdict
from datetime import date

from sqlalchemy import case, func

from app.database import SessionLocal
from app.model import Actividad, ActividadLectura, Alerta, Conexion
from app.services.geo_utils import (
    ETIQUETA_GPS, ESTADOS_GPS, RADIO_FUERA_PUNTO_M, clasificar_gps,
)
from app.services.Lectura.alertas_service import AlertasService

CODIGOS_GPS = {"GPS": "Cobertura georreferenciada", "FUERA": "Actividades fuera de punto"}


def recalcular_actividades(db, lote: int = 5000, radio: float = None) -> dict:
    radio = RADIO_FUERA_PUNTO_M if radio is None else radio
    filas = (
        db.query(Actividad, ActividadLectura.cutmx, ActividadLectura.cutmy, Conexion.utm_x, Conexion.utm_y)
        .join(ActividadLectura, ActividadLectura.actividad_id == Actividad.actividad_id)
        .outerjoin(Conexion, Conexion.ccodcnx == Actividad.ccodcnx)
        .yield_per(lote)
    )
    antes, despues, cambiadas = defaultdict(int), defaultdict(int), 0
    for act, x, y, xr, yr in filas:
        estado, dist = clasificar_gps(x, y, xr, yr, radio)
        antes[act.estado_gps or "sin_calcular"] += 1
        despues[estado] += 1
        if (act.estado_gps, act.resultado, act.distancia_metros) != (estado, ETIQUETA_GPS[estado], dist):
            cambiadas += 1
            act.estado_gps, act.resultado, act.distancia_metros = estado, ETIQUETA_GPS[estado], dist
    db.flush()
    return {"antes": dict(antes), "despues": dict(despues), "actividades_modificadas": cambiadas}


def recalcular_alertas(db) -> dict:
    """Reevalúa las reglas GPS por (trabajador, zona, día) con los estados ya guardados."""
    def cuenta(estado):
        return func.coalesce(func.sum(case((Actividad.estado_gps == estado, 1), else_=0)), 0)

    grupos = (
        db.query(Actividad.ccodprs, Actividad.cmetfac, Actividad.fecha,
                 *[cuenta(e) for e in ESTADOS_GPS])
        .join(ActividadLectura, ActividadLectura.actividad_id == Actividad.actividad_id)
        .filter(Actividad.estado_gps.isnot(None), Actividad.ccodprs.isnot(None))
        .group_by(Actividad.ccodprs, Actividad.cmetfac, Actividad.fecha)
        .order_by(Actividad.fecha, Actividad.ccodprs, Actividad.cmetfac)
        .all()
    )
    existentes = {a.alerta_id: a for a in db.query(Alerta).filter(Alerta.alerta_id.like("ALT-%-GPS") | Alerta.alerta_id.like("ALT-%-FUERA")).all()}
    vistos, actualizadas, nuevas = set(), 0, 0
    for prs, zona, fecha, en_punto, fuera, sin_gps, sin_ref in grupos:
        for nombre, cod, valor, umbral, motivo, nivel in AlertasService.evaluar_reglas_gps(en_punto, fuera, sin_gps, sin_ref):
            aid = f"ALT-{str(prs).strip()}-{fecha.strftime('%Y%m%d')}-{cod}"
            if aid in vistos:      # misma regla de la evaluación diaria: gana la primera zona
                continue
            vistos.add(aid)
            alerta = existentes.get(aid)
            if alerta is not None:
                alerta.kpi, alerta.motivo = nombre, motivo
                alerta.valor_actual, alerta.valor_umbral = round(float(valor), 2), float(umbral)
                alerta.nivel = alerta.prioridad = nivel
                actualizadas += 1
            else:
                zona_limpia = zona.strip() if isinstance(zona, str) and zona.strip() else None
                db.add(Alerta(alerta_id=aid, nivel=nivel, kpi=nombre, motivo=motivo, fecha=fecha,
                              estado_alerta="Pendiente", ccodprs=str(prs).strip(), zona_id=zona_limpia,
                              valor_actual=round(float(valor), 2), valor_umbral=float(umbral), prioridad=nivel))
                nuevas += 1
    obsoletas = sorted(a for a in existentes if a not in vistos)
    db.flush()
    return {"alertas_actualizadas": actualizadas, "alertas_nuevas": nuevas,
            "alertas_obsoletas_sin_modificar": len(obsoletas), "ids_obsoletas": obsoletas[:50]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--aplicar", action="store_true", help="Escribe los cambios (por defecto solo simula).")
    args = ap.parse_args()
    db = SessionLocal()
    try:
        print(f"Radio fuera de punto: {RADIO_FUERA_PUNTO_M} m | modo: {'APLICAR' if args.aplicar else 'SIMULACION'}")
        # Una sola transacción: en simulación se calcula todo y se hace rollback.
        print("Actividades:", recalcular_actividades(db))
        print("Alertas:", recalcular_alertas(db))
        if args.aplicar:
            db.commit()
            print("Cambios aplicados.")
        else:
            db.rollback()
            print("Simulación: no se guardó nada. Use --aplicar para escribir.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
