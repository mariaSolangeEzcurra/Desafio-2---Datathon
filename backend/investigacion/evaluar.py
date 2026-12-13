"""Precisión, exhaustividad y F1 de cada método con IC 95 %, corrigiendo el muestreo.

  python -m investigacion.evaluar --clave salida/clave_muestra_lectura.csv \
        --etiquetas muestra_etiquetada_lectura.csv --proceso lectura --salida salida/

Estimación (Horvitz-Thompson): cada jornada muestreada pesa 1/π = N_h/n_h.
  TP = Σ w·flag·y   FP = Σ w·flag·(1−y)   FN = Σ w·(1−flag)·y
  precisión = TP/(TP+FP)   exhaustividad = TP/(TP+FN)   F1 = 2TP/(2TP+FP+FN)
IC: bootstrap percentil re-muestreando DENTRO de cada estrato (B réplicas, semilla fija).
Sin etiquetas (columna vacía) no se calcula nada de esto: solo vale la coincidencia entre
métodos de `acuerdo_<proceso>.csv`.
"""
import argparse
import os

import numpy as np
import pandas as pd

from investigacion.metodos import METODOS

SI = {"1", "si", "sí", "s", "true", "verdadero", "y", "yes"}
NO = {"0", "no", "n", "false", "falso"}


def _etiqueta(v):
    s = str(v).strip().lower()
    return 1.0 if s in SI else 0.0 if s in NO else np.nan


def _metricas(w, flag, y):
    tp = np.sum(w * flag * y)
    fp = np.sum(w * flag * (1 - y))
    fn = np.sum(w * (1 - flag) * y)
    p = tp / (tp + fp) if (tp + fp) > 0 else np.nan
    r = tp / (tp + fn) if (tp + fn) > 0 else np.nan
    f1 = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) > 0 else np.nan
    return p, r, f1


def evaluar(clave: pd.DataFrame, etiquetas: pd.DataFrame, B: int = 2000, semilla: int = 123):
    e = etiquetas[["id_muestra", "etiqueta"]].copy()
    e["y"] = e["etiqueta"].map(_etiqueta)
    d = clave.merge(e[["id_muestra", "y"]], on="id_muestra", how="left")
    n_sin = int(d["y"].isna().sum())
    d = d.dropna(subset=["y"]).reset_index(drop=True)
    if d.empty:
        return None, n_sin
    rng = np.random.default_rng(semilla)
    estratos = {s: np.flatnonzero(d["estrato"].to_numpy() == s) for s in d["estrato"].unique()}
    # el peso se recalcula con lo efectivamente etiquetado en cada estrato (N_h / etiquetadas_h)
    n_et = d.groupby("estrato").size()
    w = d["N_h"].to_numpy(float) / d["estrato"].map(n_et).to_numpy(float)
    y = d["y"].to_numpy(float)
    filas = []
    for m in METODOS:
        flag = d[f"flag_{m}"].to_numpy(float)
        punto = _metricas(w, flag, y)
        boots = []
        for _ in range(B):
            idx = np.concatenate([rng.choice(ix, size=len(ix), replace=True) for ix in estratos.values()])
            boots.append(_metricas(w[idx], flag[idx], y[idx]))
        boots = np.array(boots, dtype=float)
        fila = {"metodo": m, "n_etiquetadas": len(d)}
        for j, nombre in enumerate(["precision", "exhaustividad", "f1"]):
            lo, hi = np.nanpercentile(boots[:, j], [2.5, 97.5]) if np.isfinite(boots[:, j]).any() else (np.nan, np.nan)
            fila.update({nombre: punto[j], f"{nombre}_ic95_inf": lo, f"{nombre}_ic95_sup": hi})
        filas.append(fila)
    return pd.DataFrame(filas), n_sin


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clave", required=True)
    ap.add_argument("--etiquetas", required=True)
    ap.add_argument("--proceso", choices=["lectura", "cortes"], required=True)
    ap.add_argument("--salida", default="salida")
    ap.add_argument("--replicas", type=int, default=2000)
    ap.add_argument("--semilla", type=int, default=123)
    a = ap.parse_args(argv)
    res, n_sin = evaluar(pd.read_csv(a.clave, dtype={"ccodprs": str, "zona": str}),
                         pd.read_csv(a.etiquetas, dtype=str), a.replicas, a.semilla)
    if res is None:
        print("Sin etiquetas: no se calculan precisión/exhaustividad/F1. Solo hay coincidencia entre métodos "
              f"(acuerdo_{a.proceso}.csv).")
        return
    os.makedirs(a.salida, exist_ok=True)
    res.to_csv(os.path.join(a.salida, f"metricas_{a.proceso}.csv"), index=False)
    print(f"Jornadas sin etiqueta ignoradas: {n_sin}")
    print(res.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
