from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict

class UploadCorteResultResponse(BaseModel):
    status: str
    message: str
    id_carga: int
    registros_insertados: int
    registros_error: int
    total_filas_excel: int

class HistorialCorteCargaResponse(BaseModel):
    id_carga: int
    nombre_archivo: str
    tipo_archivo: str
    fecha_carga: datetime
    proceso: str
    estado: str
    registros_insertados: int
    registros_error: int
    filas_leidas: Optional[int] = None
    duracion_ms: Optional[int] = None
    detalle_errores: Optional[str] = None
    usuario_id: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)