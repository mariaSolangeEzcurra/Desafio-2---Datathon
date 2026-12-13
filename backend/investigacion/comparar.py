"""Compara reglas fijas, umbrales adaptativos, z-score, Isolation Forest y LOF.

Uso (desde backend/):
  python -m investigacion.comparar --proceso lectura --sintetico --salida salida/      # datos sintéticos
  python -m investigacion.comparar --proceso cortes  --entrada jornadas.csv --salida salida/
  python -m investigacion.comparar --proceso lectura --db --salida salida/             # lee de la BD configurada

Salidas en --salida: flags_<proceso>.csv (INTERNO: contiene códigos reales),
acuerdo_<proceso>.csv, resumen_<proceso>.csv y parametros_<proceso>.json (reproducibilidad).
Con la misma entrada, parámetros y --semilla el resultado es idéntico.
"""
import argparse
import hashlib
import json
import os
import platform

import numpy as np
import pandas as pd
import sklearn

from app.services.umbrales_adaptativos import ConfigUmbrales
from investigacion.metodos import acuerdo_entre_metodos, evaluar_metodos, resumen_por_metodo


def cargar_tabla(args) -> pd.DataFrame:
    if args.sintetico:
        from investigacion.sintetico import generar
        return generar(args.proceso, semilla=args.semilla)
    if args.entrada:
        t = pd.read_csv(args.entrada, dtype={"ccodprs": str, "zona": str})
        t["fecha"] = pd.to_datetime(t["fecha"]).dt.date
        return t
    from app.database import SessionLocal
    from app.services.jornadas import tabla_cortes, tabla_lectura
    with SessionLocal() as db:
        return (tabla_lectura if args.proceso == "lectura" else tabla_cortes)(db)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--proceso", choices=["lectura", "cortes"], required=True)
    fuente = ap.add_mutually_exclusive_group(required=True)
    fuente.add_argument("--sintetico", action="store_true")
    fuente.add_argument("--entrada")
    fuente.add_argument("--db", action="store_true")
    ap.add_argument("--salida", default="salida")
    ap.add_argument("--semilla", type=int, default=42)
    ap.add_argument("--metodo-umbral", choices=["mad", "percentil"], default="mad")
    ap.add_argument("--k", type=float, default=3.0)
    ap.add_argument("--percentil", type=float, default=10.0)
    ap.add_argument("--ventana-dias", type=int, default=60)
    ap.add_argument("--min-muestras", type=int, default=30)
    ap.add_argument("--z", type=float, default=3.0)
    ap.add_argument("--contaminacion", type=float, default=0.05)
    ap.add_argument("--vecinos", type=int, default=20)
    ap.add_argument("--arboles", type=int, default=200, help="árboles de Isolation Forest")
    ap.add_argument("--ambos-lados", action="store_true", help="IF/LOF también marcan desvíos hacia el lado bueno")
    args = ap.parse_args(argv)

    cfg = ConfigUmbrales(modo="adaptativo", metodo=args.metodo_umbral, k=args.k, percentil=args.percentil,
                         ventana_dias=args.ventana_dias, min_muestras=args.min_muestras)
    tabla = cargar_tabla(args)
    res = evaluar_metodos(tabla, args.proceso, cfg, z_umbral=args.z, contaminacion=args.contaminacion,
                          vecinos=args.vecinos, solo_lado_malo=not args.ambos_lados, semilla=args.semilla, arboles=args.arboles)
    os.makedirs(args.salida, exist_ok=True)
    res.to_csv(os.path.join(args.salida, f"flags_{args.proceso}.csv"), index=False)
    acuerdo = acuerdo_entre_metodos(res)
    acuerdo.to_csv(os.path.join(args.salida, f"acuerdo_{args.proceso}.csv"), index=False)
    resumen = resumen_por_metodo(res)
    resumen.to_csv(os.path.join(args.salida, f"resumen_{args.proceso}.csv"), index=False)
    huella = hashlib.sha256(pd.util.hash_pandas_object(tabla.drop(columns=["_verdad_sintetica"], errors="ignore"),
                                                       index=False).values.tobytes()).hexdigest()
    with open(os.path.join(args.salida, f"parametros_{args.proceso}.json"), "w", encoding="utf-8") as fh:
        json.dump({"proceso": args.proceso, "semilla": args.semilla, "umbrales": vars(cfg), "z": args.z,
                   "contaminacion": args.contaminacion, "vecinos": args.vecinos, "arboles": args.arboles, "solo_lado_malo": not args.ambos_lados,
                   "n_jornadas": int(len(tabla)), "sha256_entrada": huella,
                   "versiones": {"python": platform.python_version(), "numpy": np.__version__,
                                 "pandas": pd.__version__, "scikit-learn": sklearn.__version__}}, fh, indent=2, default=str)
    print(resumen.to_string(index=False))
    print(acuerdo.to_string(index=False))


if __name__ == "__main__":
    main()
