"""Cinco métodos sobre las MISMAS jornadas día-trabajador, con protocolo walk-forward.

Para cada día D, todo método que aprende (umbral adaptativo, z-score, Isolation Forest,
LOF) usa SOLO jornadas con fecha < D dentro de la ventana móvil. Las reglas fijas no
aprenden. Una jornada se marca (flag) si CUALQUIERA de sus indicadores se dispara
(en la regla fija/adaptativa/z-score) o si el modelo la considera atípica (IF/LOF).
Una jornada es `comparable` si todos los métodos tenían base suficiente para evaluarla.
"""
from datetime import timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import RobustScaler

from app.services.umbrales_adaptativos import (ConfigUmbrales, REGLAS_CORTES, REGLAS_LECTURA, se_dispara,
                                               umbral_adaptativo)

METODOS = ["fijo", "adaptativo", "zscore", "iforest", "lof"]


def _reglas(proceso):
    return REGLAS_LECTURA if proceso == "lectura" else REGLAS_CORTES


def _lado_malo(x_fila, mediana, direcciones):
    """True si algún indicador está del lado malo de la mediana de entrenamiento."""
    for x, m, d in zip(x_fila, mediana, direcciones):
        if np.isfinite(x) and ((x < m) if d == "bajo" else (x > m)):
            return True
    return False


def evaluar_metodos(tabla: pd.DataFrame, proceso: str, cfg: ConfigUmbrales, z_umbral: float = 3.0,
                    contaminacion: float = 0.05, vecinos: int = 20, solo_lado_malo: bool = True,
                    semilla: int = 42, arboles: int = 200) -> pd.DataFrame:
    reglas = _reglas(proceso)
    cols = [c for c, _, _ in reglas.values()]
    dirs = [d for _, d, _ in reglas.values()]
    fijos = [f for _, _, f in reglas.values()]
    t = tabla.sort_values(["fecha", "ccodprs"]).reset_index(drop=True).copy()
    t["fecha"] = pd.to_datetime(t["fecha"]).dt.date
    for m in METODOS:
        t[f"flag_{m}"] = False
    t["comparable"] = False

    for fecha, dia in t.groupby("fecha", sort=True):
        previo = t[(t["fecha"] < fecha) & (t["fecha"] >= fecha - timedelta(days=cfg.ventana_dias))]
        X_prev = previo[cols].to_numpy(dtype=float)
        ok_global = len(previo) >= cfg.min_muestras
        mediana = np.nanmedian(X_prev, axis=0) if ok_global else None
        modelos = None
        if ok_global:
            Xi = np.where(np.isfinite(X_prev), X_prev, mediana)           # imputación con la mediana previa
            esc = RobustScaler().fit(Xi)
            Xs = esc.transform(Xi)
            iso = IsolationForest(n_estimators=arboles, contamination=contaminacion, random_state=semilla).fit(Xs)
            lof = LocalOutlierFactor(n_neighbors=max(2, min(vecinos, len(Xs) - 1)), novelty=True,
                                     contamination=contaminacion).fit(Xs)
            modelos = (esc, iso, lof)

        for idx, fila in dia.iterrows():
            x = fila[cols].to_numpy(dtype=float)
            # --- reglas fijas (no aprenden)
            t.at[idx, "flag_fijo"] = any(se_dispara(v, u, d) for v, u, d in zip(x, fijos, dirs))
            # --- historia de la zona (estrictamente anterior)
            hz = previo[previo["zona"] == fila["zona"]]
            suficiente_zona = len(hz) >= cfg.min_muestras
            if not (suficiente_zona and ok_global):
                continue
            ad, zs = False, False
            comparable = True
            for j, (c, d) in enumerate(zip(cols, dirs)):
                h = hz[c].dropna().to_numpy(dtype=float)
                u = umbral_adaptativo(h, d, cfg)
                if u is None:
                    comparable = False       # historia insuficiente o sin dispersión para ese indicador
                    continue
                ad = ad or se_dispara(x[j], u, d)
                if np.isfinite(x[j]) and len(h) > 1 and np.std(h, ddof=1) > 0:
                    z = (x[j] - np.mean(h)) / np.std(h, ddof=1)
                    zs = zs or ((z < -z_umbral) if d == "bajo" else (z > z_umbral))
            if not comparable:
                continue
            esc, iso, lof = modelos
            xs = esc.transform(np.where(np.isfinite(x), x, mediana).reshape(1, -1))
            malo = (not solo_lado_malo) or _lado_malo(x, mediana, dirs)
            t.at[idx, "flag_adaptativo"] = bool(ad)
            t.at[idx, "flag_zscore"] = bool(zs)
            t.at[idx, "flag_iforest"] = bool(iso.predict(xs)[0] == -1 and malo)
            t.at[idx, "flag_lof"] = bool(lof.predict(xs)[0] == -1 and malo)
            t.at[idx, "comparable"] = True
    return t


def _kappa(a: np.ndarray, b: np.ndarray) -> float:
    n = len(a)
    if n == 0:
        return float("nan")
    po = np.mean(a == b)
    pe = np.mean(a) * np.mean(b) + (1 - np.mean(a)) * (1 - np.mean(b))
    return float("nan") if pe == 1 else float((po - pe) / (1 - pe))


def acuerdo_entre_metodos(t: pd.DataFrame) -> pd.DataFrame:
    """Coincidencia por pares sobre las jornadas comparables: Jaccard, kappa de Cohen, % de acuerdo."""
    c = t[t["comparable"]]
    filas = []
    for i, a in enumerate(METODOS):
        for b in METODOS[i + 1:]:
            x, y = c[f"flag_{a}"].to_numpy(bool), c[f"flag_{b}"].to_numpy(bool)
            union = np.sum(x | y)
            filas.append({"metodo_a": a, "metodo_b": b, "n_jornadas": len(c),
                          "alertan_ambos": int(np.sum(x & y)), "alertan_solo_a": int(np.sum(x & ~y)),
                          "alertan_solo_b": int(np.sum(~x & y)),
                          "jaccard": float(np.sum(x & y) / union) if union else float("nan"),
                          "kappa_cohen": _kappa(x, y), "acuerdo_pct": float(np.mean(x == y) * 100) if len(c) else float("nan")})
    return pd.DataFrame(filas)


def resumen_por_metodo(t: pd.DataFrame) -> pd.DataFrame:
    c = t[t["comparable"]]
    return pd.DataFrame([{"metodo": m, "n_jornadas_totales": len(t), "n_comparables": len(c),
                          "alertas_en_comparables": int(c[f"flag_{m}"].sum()),
                          "tasa_alertas_comparables_pct": float(c[f"flag_{m}"].mean() * 100) if len(c) else float("nan"),
                          "alertas_fijo_en_todas": int(t["flag_fijo"].sum()) if m == "fijo" else ""} for m in METODOS])
