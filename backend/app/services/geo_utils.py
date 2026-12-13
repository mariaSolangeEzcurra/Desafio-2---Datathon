import math
import os
from datetime import datetime
from math import radians, sin, cos, sqrt, atan2
import pandas as pd

# Único radio de tolerancia (m) para considerar una lectura "fuera de punto".
# Configurable con la variable de entorno RADIO_FUERA_PUNTO_M (por defecto 50).
RADIO_FUERA_PUNTO_M = float(os.getenv("RADIO_FUERA_PUNTO_M", "50"))
GAP_MAXIMO_VALIDO_MIN = 60
LAT_MIN, LAT_MAX = -18.0, -15.0
LON_MIN, LON_MAX = -73.0, -70.0
CODIGOS_VACIOS = ("0", "00", "0.0", "00.0", "")

def limpiar_coordenada(valor, tipo: str) -> float | None:
    if pd.isna(valor):
        return None
    val_str = str(valor).strip().replace(" ", "").replace(".", "")
    if "9999" in val_str or val_str == "" or val_str == "0":
        return None
    negativo = val_str.startswith("-")
    solo_digitos = "".join(c for c in val_str if c.isdigit())
    if not solo_digitos:
        return None
    try:
        entero = solo_digitos[:2]
        decimal = solo_digitos[2:]
        if not decimal:
            return None
        coordenada = float(f"{entero}.{decimal}")
        if negativo:
            coordenada = -coordenada
        if tipo == "lat" and not (LAT_MIN <= coordenada <= LAT_MAX):
            return None
        if tipo == "lon" and not (LON_MIN <= coordenada <= LON_MAX):
            return None
        return coordenada
    except ValueError:
        return None

def distancia_metros(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371000
    phi1, phi2 = radians(lat1), radians(lat2)
    dphi = radians(lat2 - lat1)
    dlambda = radians(lon2 - lon1)
    a = sin(dphi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(dlambda / 2) ** 2
    return 2 * R * atan2(sqrt(a), sqrt(1 - a))

def limpiar_fecha(valor) -> datetime:
    if pd.isna(valor):
        return datetime.now()
    val_str = str(valor).strip()
    try:
        return datetime.strptime(val_str, "%m/%d/%Y, %H:%M:%S")
    except ValueError:
        try:
            return datetime.fromisoformat(val_str)
        except ValueError:
            try:
                return pd.to_datetime(valor).to_pydatetime()
            except Exception:
                return datetime.now()


# ---------------------------------------------------------------------------
# Validación GPS de lecturas (fuente única de la clasificación)
# ---------------------------------------------------------------------------
EN_PUNTO = "en_punto"
FUERA_DE_PUNTO = "fuera_de_punto"
SIN_GPS = "sin_gps"
SIN_REFERENCIA = "sin_referencia"
ESTADOS_GPS = (EN_PUNTO, FUERA_DE_PUNTO, SIN_GPS, SIN_REFERENCIA)
ETIQUETA_GPS = {
    EN_PUNTO: "En Punto",
    FUERA_DE_PUNTO: "Fuera de Punto",
    SIN_GPS: "Sin GPS",
    SIN_REFERENCIA: "Sin Referencia Catastral",
}


def coordenada_valida(valor) -> bool:
    """Una coordenada UTM es utilizable si es un número finito distinto de 0."""
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return False
    return math.isfinite(v) and v != 0.0


def clasificar_gps(x, y, x_ref, y_ref, radio: float | None = None):
    """Clasifica una lectura. Devuelve (estado, distancia_m | None).

    Orden de precedencia (estados excluyentes):
      1. sin GPS: la lectura no trae coordenadas válidas.
      2. sin referencia catastral: hay GPS pero la conexión no tiene coordenadas.
      3. fuera de punto: distancia > radio.   4. en punto: distancia <= radio.
    """
    radio = RADIO_FUERA_PUNTO_M if radio is None else radio
    if not (coordenada_valida(x) and coordenada_valida(y)):
        return SIN_GPS, None
    if not (coordenada_valida(x_ref) and coordenada_valida(y_ref)):
        return SIN_REFERENCIA, None
    distancia = round(math.hypot(float(x) - float(x_ref), float(y) - float(y_ref)), 2)
    return (FUERA_DE_PUNTO if distancia > radio else EN_PUNTO), distancia


def metricas_gps(en_punto: int, fuera: int, sin_gps: int, sin_ref: int) -> dict:
    """Cobertura y % fuera de punto con sus denominadores explícitos.

    cobertura_gps        = lecturas con GPS válido / total de lecturas clasificadas
    pct_fuera_de_punto   = fuera de punto / lecturas con GPS y referencia
    Con denominador 0 devuelve 0.0 (y 'evaluable_*' False para no generar alertas).
    """
    en_punto, fuera, sin_gps, sin_ref = (int(v or 0) for v in (en_punto, fuera, sin_gps, sin_ref))
    total = en_punto + fuera + sin_gps + sin_ref
    con_gps = en_punto + fuera + sin_ref
    evaluables = en_punto + fuera
    return {
        "total": total,
        "en_punto": en_punto,
        "fuera_de_punto": fuera,
        "sin_gps": sin_gps,
        "sin_referencia": sin_ref,
        "cobertura_gps": round(con_gps / total * 100, 2) if total > 0 else 0.0,
        "pct_fuera_de_punto": round(fuera / evaluables * 100, 2) if evaluables > 0 else 0.0,
        "evaluable_cobertura": total > 0,
        "evaluable_fuera": evaluables > 0,
    }
