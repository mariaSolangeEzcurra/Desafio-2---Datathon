import os
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
from jose import jwt
from datetime import datetime, timedelta, timezone
from passlib.context import CryptContext
from app import model
from app.schemas.auth import LoginRequest, LoginPasswordRequest

from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY or len(SECRET_KEY) < 32:
    raise RuntimeError("SECRET_KEY es obligatoria y debe tener al menos 32 caracteres.")
ALGORITHM = "HS256"
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def crear_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=60)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def decodificar_token(token: str):
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])

def obtener_tipo_rol(rol: str) -> str:
    rol = (rol or "").strip().lower()
    if "supervisor" in rol: return "Supervisor"
    if "coordinador" in rol: return "Coordinador"
    if "gerencia" in rol: return "Gerencia"
    if "ti" in rol.replace("-", " ").split(): return "TI"
    return "Usuario"

def autenticar_con_google(datos: LoginRequest, db: Session):
    client_id = os.getenv("GOOGLE_CLIENT_ID")
    if not client_id:
        raise HTTPException(status_code=503, detail="Login con Google no configurado")
    try:
        # audience: rechaza ID tokens emitidos para otras aplicaciones de Google
        id_info = id_token.verify_oauth2_token(
            datos.token_google, google_requests.Request(), audience=client_id
        )
        correo_google = id_info.get("email")
    except Exception:
        raise HTTPException(status_code=401, detail="Token de Google inválido")
    if not correo_google or not id_info.get("email_verified", False):
        raise HTTPException(status_code=401, detail="Token de Google inválido")

    usuario = db.query(model.Usuario).filter(model.Usuario.correo == correo_google).first()
    if not usuario or usuario.estado != "Activo":
        raise HTTPException(status_code=401, detail="Usuario no autorizado")
    
    rol = obtener_tipo_rol(usuario.rol)
    token_interno = crear_access_token({
        "sub": usuario.correo,
        "id": usuario.id_usuario,
        "nombre": usuario.nombre,
        "rol": rol
    })
    return {
        "access_token": token_interno,
        "token_type": "bearer",
        "usuario": {"id_usuario": usuario.id_usuario, "nombre": usuario.nombre, "correo": usuario.correo, "rol": rol}
    }

def autenticar_con_password(datos: LoginPasswordRequest, db: Session):
    usuario = db.query(model.Usuario).filter(model.Usuario.correo == datos.correo).first()
    
    if not usuario or usuario.estado != "Activo":
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")
    
    if not usuario.contrasena_hash or not pwd_context.verify(datos.password, usuario.contrasena_hash):
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")
        
    rol = obtener_tipo_rol(usuario.rol)
    token_interno = crear_access_token({
        "sub": usuario.correo,
        "id": usuario.id_usuario,
        "nombre": usuario.nombre,
        "rol": rol
    })
    return {
        "access_token": token_interno,
        "token_type": "bearer",
        "usuario": {"id_usuario": usuario.id_usuario, "nombre": usuario.nombre, "correo": usuario.correo, "rol": rol}
    }