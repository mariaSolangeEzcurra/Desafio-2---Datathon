import axios from "axios";
import { api as apiCargas } from "./uploadService";

// Punto único de autenticación HTTP: añade el JWT a toda llamada hacia la API
// (axios y fetch, incluidas las descargas de reportes) y maneja 401/403.

const API_URL = import.meta.env.VITE_API_URL;
const EVENTO_403 = "api:prohibido";

const esLlamadaApi = (url) =>
  typeof url === "string" && !!API_URL && url.startsWith(API_URL);

const esLogin = (url) => typeof url === "string" && url.includes("/auth/login");

function cerrarSesion() {
  localStorage.removeItem("token");
  localStorage.removeItem("usuario");
  // La app muestra <Login/> cuando no hay usuario guardado: basta recargar.
  window.location.reload();
}

function notificarProhibido() {
  window.dispatchEvent(
    new CustomEvent(EVENTO_403, {
      detail: "Su rol no tiene permiso para realizar esta acción.",
    })
  );
}

function manejarEstado(status, url) {
  if (esLogin(url)) return;
  if (status === 401) cerrarSesion();
  else if (status === 403) notificarProhibido();
}

function instalarEnAxios(instancia) {
  instancia.interceptors.request.use((config) => {
    const token = localStorage.getItem("token");
    const url = `${config.baseURL || ""}${config.url || ""}`;
    if (token && (esLlamadaApi(url) || esLlamadaApi(config.url))) {
      config.headers = config.headers || {};
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  });
  instancia.interceptors.response.use(
    (r) => r,
    (error) => {
      const cfg = error.config || {};
      manejarEstado(error.response?.status, `${cfg.baseURL || ""}${cfg.url || ""}`);
      return Promise.reject(error);
    }
  );
}

instalarEnAxios(axios);
instalarEnAxios(apiCargas); // axios.create() no hereda los interceptores globales

const fetchOriginal = window.fetch.bind(window);
window.fetch = async (input, init = {}) => {
  const url = typeof input === "string" ? input : input?.url;
  if (!esLlamadaApi(url)) return fetchOriginal(input, init);

  const token = localStorage.getItem("token");
  const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const respuesta = await fetchOriginal(input, { ...init, headers });
  manejarEstado(respuesta.status, url);
  return respuesta;
};

export { EVENTO_403 };
