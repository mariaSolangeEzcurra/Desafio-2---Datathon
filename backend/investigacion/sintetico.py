"""Generador de jornadas día-trabajador SINTÉTICAS y reproducibles (semilla fija).

Sirve para probar el pipeline y para que cualquiera lo reproduzca sin datos reales.
La columna `_verdad_sintetica` marca las anomalías inyectadas; los métodos NUNCA la
usan: solo permite verificar el pipeline de evaluación.
"""
from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.services.umbrales_adaptativos import COLUMNAS_CORTES, COLUMNAS_LECTURA


def generar(proceso: str = "lectura", n_zonas: int = 4, n_trabajadores_por_zona: int = 8, n_dias: int = 90,
            inicio: date = date(2026, 1, 5), tasa_anomalia: float = 0.06, semilla: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(semilla)
    filas = []
    for z in range(n_zonas):
        # cada zona tiene su propia "normalidad": lo que es normal en una zona no lo es en otra
        base = {
            "cumplimiento": rng.uniform(86, 97), "productividad": rng.uniform(17, 30), "tiempo_prom": rng.uniform(1.0, 1.8),
            "impedimentos_pct": rng.uniform(4, 15), "observaciones_pct": rng.uniform(0.5, 3.0),
            "cobertura_gps": rng.uniform(88, 99), "fuera_pct": rng.uniform(1, 7),
        }
        for t in range(n_trabajadores_por_zona):
            prs = f"{z * 100 + t + 1:08d}"
            for d in range(n_dias):
                fecha = inicio + timedelta(days=d)
                if fecha.weekday() == 6:        # sin domingos
                    continue
                v = {
                    "cumplimiento": np.clip(rng.normal(base["cumplimiento"], 3), 0, 100),
                    "productividad": max(0.1, rng.normal(base["productividad"], 2.5)),
                    "tiempo_prom": max(0.2, rng.normal(base["tiempo_prom"], 0.2)),
                    "impedimentos_pct": np.clip(rng.normal(base["impedimentos_pct"], 3), 0, 100),
                    "observaciones_pct": np.clip(rng.normal(base["observaciones_pct"], 0.8), 0, 100),
                    "cobertura_gps": np.clip(rng.normal(base["cobertura_gps"], 3), 0, 100),
                    "fuera_pct": np.clip(rng.normal(base["fuera_pct"], 2.5), 0, 100),
                }
                anomalo = rng.random() < tasa_anomalia
                if anomalo:
                    campo = rng.choice(list(v))
                    malo_bajo = campo in ("cumplimiento", "productividad", "cobertura_gps")
                    v[campo] = v[campo] * (rng.uniform(0.35, 0.65) if malo_bajo else rng.uniform(2.2, 3.5))
                    v[campo] = float(np.clip(v[campo], 0, 100)) if campo.endswith(("_pct", "miento", "gps")) else v[campo]
                if rng.random() < 0.03:          # algunos indicadores no evaluables (sin denominador)
                    v[rng.choice(["fuera_pct", "cobertura_gps"])] = np.nan
                filas.append({"ccodprs": prs, "fecha": fecha, "zona": f"{z + 1:04d}", **v, "_verdad_sintetica": int(anomalo)})
    t = pd.DataFrame(filas)
    cols = COLUMNAS_LECTURA if proceso == "lectura" else COLUMNAS_CORTES
    return t[["ccodprs", "fecha", "zona", *cols, "_verdad_sintetica"]].sort_values(["fecha", "ccodprs"]).reset_index(drop=True)
