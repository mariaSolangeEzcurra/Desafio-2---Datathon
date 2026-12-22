import pytest
from passlib.context import CryptContext

from app import model
from app.services import auth_service
from app.services.auth_service import obtener_tipo_rol, decodificar_token

CORREO = "ana@example.com"
CLIENT_ID = "cliente-sintetico.apps.googleusercontent.com"


def _crear_usuario(client, correo=CORREO, rol="Supervisor", estado="Activo", password=None):
    h = CryptContext(schemes=["bcrypt"]).hash(password) if password else None
    with client.Session() as db:
        db.add(model.Usuario(id_usuario=f"u-{correo}", nombre="Ana", correo=correo,
                             rol=rol, estado=estado, contrasena_hash=h))
        db.commit()


@pytest.fixture()
def google(monkeypatch):
    """Simula la verificación de Google; devuelve un dict para controlar el resultado."""
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)
    estado = {"info": {"email": CORREO, "email_verified": True}, "error": None, "audience": None}

    def fake_verify(token, request, audience=None):
        estado["audience"] = audience
        if estado["error"]:
            raise estado["error"]
        return estado["info"]

    monkeypatch.setattr(auth_service.id_token, "verify_oauth2_token", fake_verify)
    return estado


# ---------- Google ----------
def test_google_ok_devuelve_token_con_rol(client, google):
    _crear_usuario(client)
    r = client.post("/auth/login", json={"token_google": "x"})
    assert r.status_code == 200
    body = r.json()
    assert body["usuario"]["rol"] == "Supervisor"
    assert decodificar_token(body["access_token"])["sub"] == CORREO


def test_google_verifica_audience(client, google):
    _crear_usuario(client)
    client.post("/auth/login", json={"token_google": "x"})
    assert google["audience"] == CLIENT_ID


def test_google_token_invalido_401(client, google):
    _crear_usuario(client)
    google["error"] = ValueError("audience incorrecta")
    assert client.post("/auth/login", json={"token_google": "x"}).status_code == 401


def test_google_correo_no_registrado_401(client, google):
    assert client.post("/auth/login", json={"token_google": "x"}).status_code == 401


def test_google_usuario_inactivo_401(client, google):
    _crear_usuario(client, estado="Inactivo")
    assert client.post("/auth/login", json={"token_google": "x"}).status_code == 401


def test_google_correo_no_verificado_401(client, google):
    _crear_usuario(client)
    google["info"] = {"email": CORREO, "email_verified": False}
    assert client.post("/auth/login", json={"token_google": "x"}).status_code == 401


def test_google_sin_client_id_configurado_503(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    assert client.post("/auth/login", json={"token_google": "x"}).status_code == 503


def test_google_sin_token_401(client, google):
    assert client.post("/auth/login", json={}).status_code == 401


# ---------- Contraseña ----------
def test_password_ok(client):
    _crear_usuario(client, password="Secreta123")
    r = client.post("/auth/login-password", json={"correo": CORREO, "password": "Secreta123"})
    assert r.status_code == 200
    assert r.json()["usuario"]["correo"] == CORREO


def test_password_incorrecta_401(client):
    _crear_usuario(client, password="Secreta123")
    r = client.post("/auth/login-password", json={"correo": CORREO, "password": "otra"})
    assert r.status_code == 401


def test_password_usuario_google_sin_hash_401(client):
    _crear_usuario(client, password=None)
    r = client.post("/auth/login-password", json={"correo": CORREO, "password": "lo-que-sea"})
    assert r.status_code == 401


def test_password_usuario_inactivo_401(client):
    _crear_usuario(client, estado="Inactivo", password="Secreta123")
    r = client.post("/auth/login-password", json={"correo": CORREO, "password": "Secreta123"})
    assert r.status_code == 401


def test_password_usuario_inexistente_401(client):
    r = client.post("/auth/login-password", json={"correo": "nadie@example.com", "password": "x"})
    assert r.status_code == 401


# ---------- Normalización de roles ----------
@pytest.mark.parametrize("entrada,esperado", [
    ("Supervisor de campo", "Supervisor"),
    ("coordinador", "Coordinador"),
    ("Gerencia General", "Gerencia"),
    ("TI", "TI"),
    ("Soporte-TI", "TI"),
    ("Analista", "Usuario"),
    ("", "Usuario"),
    (None, "Usuario"),
])
def test_obtener_tipo_rol(entrada, esperado):
    assert obtener_tipo_rol(entrada) == esperado
