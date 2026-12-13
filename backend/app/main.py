from app.database import engine
from app import model
from fastapi import Depends, FastAPI
from app.dependencies import (requiere_roles, ROLES_CARGAS_USUARIOS_CATALOGOS as _TI, ROLES_OPERATIVOS as _OPER,
                              ROLES_KPI_REPORTES as _KPI, ROLES_GERENCIA as _GER, ROLES_AUTENTICADOS as _AUTH)
from fastapi.middleware.cors import CORSMiddleware 
from app.routers.auth import router as auth_router
from app.routers.usuarios import router as usuarios_router
from app.routers.catalogo import router as catalogo_router
from app.routers.gerencia import router as gerencia_router
from app.routers.Lectura import (uploadLectura, uploadReporteDiario, dashboard_kpis, personal as personal_lectura, mapas, alertas, reportes)
from app.routers.Corte import (uploadCorte, kpisCorte, mapa, reporte, personal as personal_corte,alertas as alertas_corte)

model.Base.metadata.create_all(bind=engine)
from app.metricas import middleware_latencia

app = FastAPI()

app.middleware("http")(middleware_latencia)

app.add_middleware(
    CORSMiddleware,    
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(usuarios_router, dependencies=[Depends(requiere_roles(*_TI))])
app.include_router(catalogo_router, dependencies=[Depends(requiere_roles(*_AUTH))])
app.include_router(gerencia_router, dependencies=[Depends(requiere_roles(*_GER))])

app.include_router(uploadLectura.router, dependencies=[Depends(requiere_roles(*_TI))])
app.include_router(uploadReporteDiario.router, dependencies=[Depends(requiere_roles(*_TI))])
app.include_router(dashboard_kpis.router, dependencies=[Depends(requiere_roles(*_KPI))])
# TI solo lista el personal (pantalla "Carga de Trabajadores"); calcular-desempeno y ficha siguen restringidos a _OPER en el router.
app.include_router(personal_lectura.router, dependencies=[Depends(requiere_roles(*_OPER, *_TI))])
app.include_router(mapas.router, dependencies=[Depends(requiere_roles(*_OPER))])
app.include_router(alertas.router, dependencies=[Depends(requiere_roles(*_OPER))])
app.include_router(reportes.router, dependencies=[Depends(requiere_roles(*_KPI))])

app.include_router(uploadCorte.router, dependencies=[Depends(requiere_roles(*_TI))])
app.include_router(kpisCorte.router, dependencies=[Depends(requiere_roles(*_KPI))])
app.include_router(mapa.router, dependencies=[Depends(requiere_roles(*_OPER))])
app.include_router(reporte.router, dependencies=[Depends(requiere_roles(*_KPI))])
app.include_router(personal_corte.router, dependencies=[Depends(requiere_roles(*_OPER))])
app.include_router(alertas_corte.router, dependencies=[Depends(requiere_roles(*_OPER))])

@app.get("/")
def root():
    return {"status": "online"}


@app.get("/health")
def health():
    return {"status": "ok"}