# Investigación offline (Fase 5)

Todo es reproducible con semilla fija y no toca la API. Dependencias extra: `pip install -r investigacion/requirements-investigacion.txt`.
Ejecutar desde `backend/`.

1. **Comparar métodos** (reglas fijas, umbral adaptativo, z-score, Isolation Forest, LOF) sobre las mismas jornadas día-trabajador:
   `python -m investigacion.comparar --proceso lectura --db --salida salida/`
   (`--sintetico` para probar sin datos; `--entrada jornadas.csv` para un CSV con columnas `ccodprs,fecha,zona,<indicadores>`).
   Salidas: `flags_*.csv` (interno), `acuerdo_*.csv` (Jaccard, kappa, % acuerdo), `resumen_*.csv`, `parametros_*.json`.
2. **Muestra a ciegas**: `python -m investigacion.muestra --flags salida/flags_lectura.csv --proceso lectura --n 200 --sal <secreto>`
   Entregar SOLO `muestra_para_etiquetar_*.csv`; guardar `clave_muestra_*.csv`.
   Etiqueta: `1` = el día-trabajador requiere atención del supervisor, `0` = no.
3. **Evaluar** (con etiquetas): `python -m investigacion.evaluar --clave salida/clave_muestra_lectura.csv --etiquetas etiquetada.csv --proceso lectura`.
   Sin etiquetas, reportar solo `acuerdo_*.csv`.

Protocolo: cada método que aprende usa únicamente jornadas anteriores al día evaluado (ventana móvil).
Una jornada se compara solo si todos los métodos tenían historia suficiente (`comparable`).
Isolation Forest y LOF solo cuentan desvíos hacia el lado malo (`--ambos-lados` para desactivarlo).
Alertas adaptativas en la API: `POST /api/alertas/evaluar?modo_umbral=adaptativo` (por defecto `fijo`); variables `UMBRALES_*` en `app/services/umbrales_adaptativos.py`.
