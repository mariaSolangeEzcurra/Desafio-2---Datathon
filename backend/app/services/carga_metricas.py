"""Medición por carga: filas leídas, insertadas, rechazadas y duración."""
import time

from app.model import RegistroCarga


def iniciar() -> float:
    return time.perf_counter()


def ms_desde(t0: float) -> int:
    return int(round((time.perf_counter() - t0) * 1000))


def registrar_fallo(db, nombre_archivo, tipo_archivo, proceso, filas_leidas, errores, t0, usuario_id=None):
    """Revierte la transacción de la carga y deja constancia de que fue rechazada.

    Sin esto, una carga totalmente rechazada desaparecía junto con su rollback y
    no quedaba ninguna métrica de ella.
    """
    db.rollback()
    try:
        db.add(RegistroCarga(
            nombre_archivo=nombre_archivo, tipo_archivo=tipo_archivo, proceso=proceso,
            estado="Fallido", registros_insertados=0, registros_error=len(errores),
            detalle_errores="\n".join(errores[:50])[:2000] if errores else None,
            filas_leidas=int(filas_leidas), duracion_ms=ms_desde(t0), usuario_id=usuario_id,
        ))
        db.commit()
    except Exception:
        db.rollback()
