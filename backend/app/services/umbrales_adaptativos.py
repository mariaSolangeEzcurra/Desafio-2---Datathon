"""Reglas fijas y umbrales adaptativos por zona.

* Las reglas fijas (REGLAS_*) son el valor por defecto y la única fuente de los
  umbrales fijos: las usan el motor de alertas y los scripts de investigación.
* Un umbral adaptativo se calcula SOLO con jornadas (día-trabajador) de la misma
  zona estrictamente anteriores al día evaluado, dentro de una ventana móvil.
  Dos métodos, configurables:
    - "mad":        mediana ∓ k · 1.4826 · MAD   (robusto a atípicos)
    - "percentil":  percentil p (cola mala) de la historia
  Si la historia es insuficiente (< min_muestras) o degenerada (MAD = 0) se
  devuelve None y quien llama usa el umbral fijo.
Variables de entorno: UMBRALES_MODO (fijo|adaptativo, por defecto fijo),
UMBRALES_METODO (mad|percentil), UMBRALES_K (3.0), UMBRALES_PERCENTIL (10),
UMBRALES_VENTANA_DIAS (60), UMBRALES_MIN_MUESTRAS (30).
"""
import os
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Optional

import numpy as np

# cod_kpi: (columna de la tabla día-trabajador, dirección de lo "malo", umbral fijo)
#   "bajo": alerta si valor < umbral   |   "alto": alerta si valor > umbral
REGLAS_LECTURA = {
    "CUMP": ("cumplimiento", "bajo", 80.0),
    "PROD": ("productividad", "bajo", 15.0),
    "TPROM": ("tiempo_prom", "alto", 2.0),
    "IMP": ("impedimentos_pct", "alto", 20.0),
    "OBS": ("observaciones_pct", "alto", 4.0),
    "GPS": ("cobertura_gps", "bajo", 80.0),
    "FUERA": ("fuera_pct", "alto", 10.0),
}
# Cortes: banda ROJA de los semáforos de corte (cumplimiento < 80, impedimentos > 20, cobertura < 80).
REGLAS_CORTES = {
    "CUMP": ("cumplimiento", "bajo", 80.0),
    "IMP": ("impedimentos_pct", "alto", 20.0),
    "GPS": ("cobertura_gps", "bajo", 80.0),
}
COLUMNAS_LECTURA = [c for c, _, _ in REGLAS_LECTURA.values()]
COLUMNAS_CORTES = [c for c, _, _ in REGLAS_CORTES.values()]
MAD_A_SIGMA = 1.4826


@dataclass(frozen=True)
class ConfigUmbrales:
    modo: str = "fijo"            # fijo | adaptativo
    metodo: str = "mad"           # mad | percentil
    k: float = 3.0
    percentil: float = 10.0       # cola mala (10 -> p10 si "bajo", p90 si "alto")
    ventana_dias: int = 60
    min_muestras: int = 30

    @classmethod
    def desde_entorno(cls, **sobrescribir) -> "ConfigUmbrales":
        cfg = cls(
            modo=os.getenv("UMBRALES_MODO", "fijo").strip().lower(),
            metodo=os.getenv("UMBRALES_METODO", "mad").strip().lower(),
            k=float(os.getenv("UMBRALES_K", "3.0")),
            percentil=float(os.getenv("UMBRALES_PERCENTIL", "10")),
            ventana_dias=int(os.getenv("UMBRALES_VENTANA_DIAS", "60")),
            min_muestras=int(os.getenv("UMBRALES_MIN_MUESTRAS", "30")),
        )
        sobrescribir = {k: v for k, v in sobrescribir.items() if v is not None}
        cfg = replace(cfg, **sobrescribir)
        if cfg.modo not in ("fijo", "adaptativo"):
            raise ValueError(f"modo de umbral inválido: {cfg.modo!r}")
        if cfg.metodo not in ("mad", "percentil"):
            raise ValueError(f"método de umbral inválido: {cfg.metodo!r}")
        return cfg


def umbral_adaptativo(valores, direccion: str, cfg: ConfigUmbrales) -> Optional[float]:
    """Umbral a partir de valores históricos, o None si no hay base suficiente."""
    v = np.asarray(valores, dtype=float)
    v = v[np.isfinite(v)]
    if len(v) < cfg.min_muestras:
        return None
    if cfg.metodo == "percentil":
        p = cfg.percentil if direccion == "bajo" else 100.0 - cfg.percentil
        return float(np.percentile(v, p))
    mediana = float(np.median(v))
    mad = float(np.median(np.abs(v - mediana)))
    if mad == 0.0:
        return None          # historia sin dispersión: no hay escala que justifique un umbral
    delta = cfg.k * MAD_A_SIGMA * mad
    return mediana - delta if direccion == "bajo" else mediana + delta


def historia_previa(tabla, zona, columna: str, fecha, cfg: ConfigUmbrales):
    """Valores de la zona estrictamente ANTERIORES a `fecha`, dentro de la ventana móvil."""
    t = tabla
    inicio = fecha - timedelta(days=cfg.ventana_dias)
    m = (t["zona"] == zona) & (t["fecha"] < fecha) & (t["fecha"] >= inicio)
    return t.loc[m, columna].dropna().to_numpy(dtype=float)


def umbral_para(tabla, zona, columna: str, direccion: str, fijo: float, fecha, cfg: ConfigUmbrales):
    """(umbral, origen). Con modo 'fijo' o historia insuficiente devuelve el fijo."""
    if cfg.modo != "adaptativo" or tabla is None:
        return fijo, "fijo"
    u = umbral_adaptativo(historia_previa(tabla, zona, columna, fecha, cfg), direccion, cfg)
    return (fijo, "fijo_por_historia_insuficiente") if u is None else (u, "adaptativo")


def se_dispara(valor, umbral: float, direccion: str) -> bool:
    """Misma comparación estricta que las reglas fijas del motor de alertas."""
    if valor is None or not np.isfinite(valor):
        return False
    return valor < umbral if direccion == "bajo" else valor > umbral
