import pytest

# (método, ruta, roles permitidos) — matriz acordada.
TI, SUP, COO, GER = "TI", "Supervisor", "Coordinador", "Gerencia"
MATRIZ = [
    ("GET", "/api/usuarios/", {TI}),
    ("GET", "/api/lecturas/historial", {TI}),
    ("DELETE", "/api/lecturas/historial/1", {TI}),
    ("GET", "/api/cortes/cargas/historial", {TI}),
    ("DELETE", "/api/cortes/cargas/historial/1", {TI}),
    ("POST", "/api/catalogos/zonas", {TI}),
    ("GET", "/api/catalogos/zonas", {TI, SUP, COO, GER}),
    ("GET", "/lectura/kpis/resumen", {SUP, COO, GER}),
    ("GET", "/api/cortes/kpis/resumen", {SUP, COO, GER}),
    ("GET", "/api/reportes/kpis-resumen", {SUP, COO, GER}),
    ("GET", "/api/cortes/reportes/financiero/excel", {SUP, COO, GER}),
    ("GET", "/api/maps/discrepancias", {SUP, COO}),
    ("GET", "/api/cortes/geo/heatmap", {SUP, COO}),
    ("GET", "/lectura/personal/", {SUP, COO, TI}),
    ("POST", "/lectura/personal/calcular-desempeno", {SUP, COO}),
    ("GET", "/lectura/personal/X/ficha", {SUP, COO}),
    ("GET", "/api/v1/cortes/personal/rendimiento", {SUP, COO}),
    ("GET", "/api/alertas/", {SUP, COO}),
    ("PATCH", "/api/alertas/x/estado", {SUP, COO}),
    ("GET", "/api/gerencia/cortes/kpis", {GER}),
]
ROLES = [TI, SUP, COO, GER]


@pytest.mark.parametrize("metodo,ruta,permitidos", MATRIZ)
def test_matriz_por_rol(client, token_de, metodo, ruta, permitidos):
    for rol in ROLES:
        r = client.request(metodo, ruta, headers={"Authorization": f"Bearer {token_de(rol)}"})
        if rol in permitidos:
            assert r.status_code not in (401, 403), (rol, ruta, r.status_code)
        else:
            assert r.status_code == 403, (rol, ruta, r.status_code)


@pytest.mark.parametrize("metodo,ruta,_", MATRIZ)
def test_sin_token_es_401(client, metodo, ruta, _):
    assert client.request(metodo, ruta).status_code == 401


def test_token_invalido_es_401(client):
    r = client.get("/api/alertas/", headers={"Authorization": "Bearer basura"})
    assert r.status_code == 401


def test_usuario_inactivo_es_401(client, token_de):
    r = client.get("/api/alertas/", headers={"Authorization": f"Bearer {token_de('Supervisor', 'Inactivo')}"})
    assert r.status_code == 401


def test_rol_en_bd_prevalece_sobre_token(client, token_de):
    from app.services.auth_service import crear_access_token
    token_de(GER)  # crea usuario Gerencia
    forjado = crear_access_token({"sub": "gerencia.activo@ejemplo.test", "rol": "TI"})
    r = client.get("/api/usuarios/", headers={"Authorization": f"Bearer {forjado}"})
    assert r.status_code == 403


def test_health_y_login_son_publicos(client):
    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200
    assert client.post("/auth/login-password", json={"correo": "a@b.c", "password": "x"}).status_code == 401


def test_arranque_falla_sin_secret_key(monkeypatch):
    import importlib
    from app.services import auth_service
    monkeypatch.delenv("SECRET_KEY")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None)
    with pytest.raises(RuntimeError):
        importlib.reload(auth_service)
    monkeypatch.setenv("SECRET_KEY", "clave-sintetica-solo-para-pruebas-0123456789")
    importlib.reload(auth_service)
