from pydantic import BaseModel
from datetime import datetime
from typing import Optional

class UploadResultResponse(BaseModel):
    status: str
    message: str
    registros_insertados: int
    registros_error: int
    filas_leidas: Optional[int] = None
    duracion_ms: Optional[int] = None
    total_filas_excel: int

class HistorialCargaResponse(BaseModel):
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

    class Config:
        from_attributes = True