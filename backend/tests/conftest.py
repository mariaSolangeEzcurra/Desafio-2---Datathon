import os
import sys

# Variables obligatorias, antes de importar la app. BD SQLite en memoria, datos sintéticos.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SECRET_KEY"] = "clave-sintetica-solo-para-pruebas-0123456789"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient


@pytest.fixture()
def db_engine():
    from app import model
    from app.database import Base
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def client(db_engine):
    from app.main import app
    from app.database import get_db
    Session = sessionmaker(bind=db_engine, autocommit=False, autoflush=False)

    def _get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _get_db
    c = TestClient(app, raise_server_exceptions=False)
    c.Session = Session
    yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def token_de(client):
    """Crea un usuario sintético activo con el rol dado y devuelve su token."""
    from app import model
    from app.services.auth_service import crear_access_token

    def _make(rol, estado="Activo"):
        correo = f"{rol.lower()}.{estado.lower()}@ejemplo.test"
        with client.Session() as db:
            db.add(model.Usuario(id_usuario=f"u-{rol}-{estado}", nombre=rol, correo=correo, rol=rol, estado=estado))
            db.commit()
        return crear_access_token({"sub": correo, "rol": rol})

    return _make
