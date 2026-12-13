"""Muestra estratificada y anonimizada para que supervisores etiqueten a ciegas.

  python -m investigacion.muestra --flags salida/flags_lectura.csv --proceso lectura \
        --n 200 --semilla 7 --sal <texto-secreto> --salida salida/

Estratos: número de métodos que alertan sobre la jornada (0, 1, 2, 3+), tomando solo
las jornadas comparables. Se reparte la muestra a partes iguales entre estratos
(los vacíos se ignoran); el estrato "0 métodos" garantiza casos SIN alerta y
permite estimar la exhaustividad. Cada jornada tiene probabilidad de inclusión
n_h / N_h, que se guarda para corregir el muestreo al evaluar.

Salidas:
  muestra_para_etiquetar_<proceso>.csv  -> se entrega a supervisores. Sin códigos reales,
        sin fechas, sin estratos ni salidas de ningún método, en orden aleatorio.
  clave_muestra_<proceso>.csv           -> RESERVADA. id -> jornada real, estrato, peso, flags.
"""
import argparse
import hashlib
import os

import numpy as np
import pandas as pd

from investigacion.metodos import METODOS
from app.services.umbrales_adaptativos import COLUMNAS_CORTES, COLUMNAS_LECTURA


def _seudonimo(prefijo: str, valor: str, sal: str) -> str:
    return f"{prefijo}{hashlib.sha256((sal + '|' + str(valor)).encode()).hexdigest()[:6].upper()}"


def estrato(n_alertan: int) -> str:
    return "0" if n_alertan == 0 else "1" if n_alertan == 1 else "2" if n_alertan == 2 else "3+"


def crear_muestra(flags: pd.DataFrame, proceso: str, n_total: int, semilla: int, sal: str):
    cols = COLUMNAS_LECTURA if proceso == "lectura" else COLUMNAS_CORTES
    pop = flags[flags["comparable"]].copy()
    pop["n_alertan"] = pop[[f"flag_{m}" for m in METODOS]].sum(axis=1).astype(int)
    pop["estrato"] = pop["n_alertan"].map(estrato)
    N = pop.groupby("estrato").size()
    if len(N) == 0:
        raise ValueError("No hay jornadas comparables.")
    rng = np.random.default_rng(semilla)
    # reparto igual entre estratos; si un estrato tiene menos jornadas, se toma todo y el resto se redistribuye
    n_h, restante, pendientes = {}, n_total, sorted(N.index, key=lambda s: N[s])
    for i, s in enumerate(pendientes):
        cuota = restante // (len(pendientes) - i)
        n_h[s] = int(min(N[s], cuota))
        restante -= n_h[s]
    partes = []
    for s, k in n_h.items():
        sub = pop[pop["estrato"] == s]
        elegidos = sub.iloc[rng.choice(len(sub), size=k, replace=False)].copy()
        elegidos["N_h"], elegidos["n_h"] = int(N[s]), k
        elegidos["peso"] = N[s] / k
        partes.append(elegidos)
    m = pd.concat(partes).sample(frac=1.0, random_state=semilla).reset_index(drop=True)   # orden aleatorio
    m["id_muestra"] = [f"M{i + 1:04d}" for i in range(len(m))]
    clave = m[["id_muestra", "ccodprs", "fecha", "zona", "estrato", "N_h", "n_h", "peso",
               *[f"flag_{x}" for x in METODOS], *cols]].copy()
    anon = m[["id_muestra"]].copy()
    anon["proceso"] = proceso
    anon["trabajador_anon"] = [_seudonimo("T", v, sal) for v in m["ccodprs"]]
    anon["zona_anon"] = [_seudonimo("Z", v, sal) for v in m["zona"]]
    anon["dia_semana"] = pd.to_datetime(m["fecha"]).dt.dayofweek
    for c in cols:
        anon[c] = m[c].round(2)
    anon["etiqueta"] = ""        # 1 = requiere atención del supervisor, 0 = no
    return anon, clave


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--flags", required=True)
    ap.add_argument("--proceso", choices=["lectura", "cortes"], required=True)
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--semilla", type=int, default=7)
    ap.add_argument("--sal", required=True, help="texto secreto para seudonimizar; no se guarda en ningún archivo")
    ap.add_argument("--salida", default="salida")
    a = ap.parse_args(argv)
    flags = pd.read_csv(a.flags, dtype={"ccodprs": str, "zona": str})
    anon, clave = crear_muestra(flags, a.proceso, a.n, a.semilla, a.sal)
    os.makedirs(a.salida, exist_ok=True)
    anon.to_csv(os.path.join(a.salida, f"muestra_para_etiquetar_{a.proceso}.csv"), index=False)
    clave.to_csv(os.path.join(a.salida, f"clave_muestra_{a.proceso}.csv"), index=False)
    print(f"{len(anon)} jornadas muestreadas; estratos: {clave.groupby('estrato')['n_h'].first().to_dict()}")


if __name__ == "__main__":
    main()
