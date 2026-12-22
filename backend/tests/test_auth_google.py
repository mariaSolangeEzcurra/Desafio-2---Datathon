"""Login con Google con verificación REAL del ID token.

Se firma un JWT RS256 con una clave local y solo se sustituye la descarga de
certificados de Google; audiencia, expiración y emisor los valida google-auth.
"""
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from google.auth import crypt, jwt
from google.oauth2 import id_token

from app import model

CLIENT_ID = "cliente-sintetico.apps.googleusercontent.com"
CORREO = "ana@example.com"
KID = "kid-prueba"
ISS = "https://accounts.google.com"


@pytest.fixture(scope="module")
def clave():
    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem_priv = privada.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    pem_pub = privada.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()
    return crypt.RSASigner.from_string(pem_priv, KID), pem_pub


@pytest.fixture()
def emitir(clave, monkeypatch):
    signer, pem_pub = clave
    monkeypatch.setattr(id_token, "_fetch_certs", lambda request, url: {KID: pem_pub})
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)

    def _emitir(aud=CLIENT_ID, iss=ISS, email=CORREO, exp_delta=3600, verificado=True):
        ahora = int(time.time())
        payload = {"iss": iss, "aud": aud, "iat": ahora, "exp": ahora + exp_delta,
                   "email": email, "email_verified": verificado}
        return jwt.encode(signer, payload).decode()

    return _emitir


@pytest.fixture()
def usuario(client):
    with client.Session() as db:
        db.add(model.Usuario(id_usuario="u1", nombre="Ana", correo=CORREO, rol="Supervisor", estado="Activo"))
        db.commit()


def _login(client, token):
    return client.post("/auth/login", json={"token_google": token})


def test_token_valido_inicia_sesion(client, emitir, usuario):
    r = _login(client, emitir())
    assert r.status_code == 200
    assert r.json()["usuario"]["correo"] == CORREO


def test_audiencia_de_otra_app_rechazada(client, emitir, usuario):
    assert _login(client, emitir(aud="otra-app.apps.googleusercontent.com")).status_code == 401


def test_token_expirado_rechazado(client, emitir, usuario):
    assert _login(client, emitir(exp_delta=-3600)).status_code == 401


def test_emisor_falso_rechazado(client, emitir, usuario):
    assert _login(client, emitir(iss="https://evil.example.com")).status_code == 401


def test_firma_de_otra_clave_rechazada(client, emitir, usuario, monkeypatch):
    otra = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = otra.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()
    token = emitir()
    monkeypatch.setattr(id_token, "_fetch_certs", lambda request, url: {KID: pem})
    assert _login(client, token).status_code == 401


def test_correo_no_registrado_rechazado(client, emitir):
    assert _login(client, emitir(email="intruso@example.com")).status_code == 401


def test_correo_registrado_pero_no_verificado_rechazado(client, emitir, usuario):
    assert _login(client, emitir(verificado=False)).status_code == 401


def test_sin_client_id_configurado_responde_503(client, emitir, usuario, monkeypatch):
    token = emitir()
    monkeypatch.delenv("GOOGLE_CLIENT_ID")
    assert _login(client, token).status_code == 503
