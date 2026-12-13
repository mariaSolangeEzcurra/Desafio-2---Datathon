from pydantic import BaseModel
from typing import List, Optional

class DashboardKpiResponse(BaseModel):
    total_ordenes: int
    ordenes_ejecutadas: int
    ordenes_sin_accion: int = 0
    ordenes_pendientes: int
    ordenes_sin_clasificar: int = 0
    tasa_efectividad_porcentaje: float
    monto_total_deuda: float
    monto_deuda_ejecutada: float   # Deuda de órdenes ejecutadas (NO es dinero cobrado)
    monto_deuda_sin_accion: float = 0.0
    monto_deuda_en_riesgo: float   # Pendientes

class ResumenDistritoItem(BaseModel):
    distrito: str
    total_ordenes: int
    ejecutadas: int
    sin_accion: int = 0
    pendientes: int
    deuda_total: float

class ResumenTipoProgramaItem(BaseModel):
    ctipprg: Optional[int] = 1
    total_ordenes: int
    ejecutadas: int
    sin_accion: int = 0
    pendientes: int
    deuda_total: float

class ResumenCortesResponse(BaseModel):
    por_distrito: List[ResumenDistritoItem]
    por_tipo_programa: List[ResumenTipoProgramaItem]