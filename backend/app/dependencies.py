"""Autenticación y autorización por rol (RBAC) para los endpoints."""
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy.orm import Session

from app import model
from app.database import get_db
from app.services import auth_service

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login-password")

TI = "TI"
SUPERVISOR = "Supervisor"
COORDINADOR = "Coordinador"
GERENCIA = "Gerencia"

# Matriz de permisos (ver README de seguridad).
ROLES_CARGAS_USUARIOS_CATALOGOS = (TI,)
ROLES_OPERATIVOS = (SUPERVISOR, COORDINADOR)            # KPI, mapas, personal, reportes, estado de alertas
ROLES_KPI_REPORTES = (SUPERVISOR, COORDINADOR, GERENCIA)  # KPI y reportes (lectura)
ROLES_GERENCIA = (GERENCIA,)
ROLES_AUTENTICADOS = (TI, SUPERVISOR, COORDINADOR, GERENCIA)


def obtener_usuario_actual(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> model.Usuario:
    """Valida el JWT y devuelve el usuario activo. 401 si no es válido."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="No se pudieron validar las credenciales.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = auth_service.decodificar_token(token)
        correo = payload.get("sub")
        if not correo:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    usuario = db.query(model.Usuario).filter(model.Usuario.correo == correo).first()
    if usuario is None or usuario.estado != "Activo":
        raise credentials_exception
    return usuario


def requiere_roles(*roles: str):
    """Dependencia: 401 sin token válido, 403 si el rol (leído de la BD) no está permitido."""
    permitidos = set(roles)

    def _verificar(usuario: model.Usuario = Depends(obtener_usuario_actual)) -> model.Usuario:
        rol = auth_service.obtener_tipo_rol(usuario.rol)
        if rol not in permitidos:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Su rol no tiene permiso para este recurso.",
            )
        return usuario

    return _verificar
