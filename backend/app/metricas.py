"""Latencia por endpoint: middleware que guarda una fila por petición.

Se registra la RUTA PLANTILLA (p. ej. /api/alertas/{alerta_id}) y no la URL real,
por lo que no se guardan identificadores ni parámetros de usuarios. Un fallo al
registrar nunca afecta a la respuesta. Se desactiva con METRICAS_LATENCIA=0.
"""
import os
import time

from starlette.concurrency import run_in_threadpool

from app.database import SessionLocal
from app.model import MetricaEndpoint

IGNORAR = {"/health", "/"}


def _guardar(metodo: str, ruta: str, estado: int, duracion_ms: float) -> None:
    try:
        with SessionLocal() as db:
            db.add(MetricaEndpoint(metodo=metodo, ruta=ruta, estado_http=estado, duracion_ms=duracion_ms))
            db.commit()
    except Exception:
        pass


async def middleware_latencia(request, call_next):
    if os.getenv("METRICAS_LATENCIA", "1") == "0" or request.method == "OPTIONS":
        return await call_next(request)
    t0 = time.perf_counter()
    estado = 500
    try:
        respuesta = await call_next(request)
        estado = respuesta.status_code
        return respuesta
    finally:
        route = request.scope.get("route")
        ruta = getattr(route, "path", None) or "(sin_ruta)"
        if ruta not in IGNORAR:
            await run_in_threadpool(_guardar, request.method, ruta, estado, (time.perf_counter() - t0) * 1000.0)
