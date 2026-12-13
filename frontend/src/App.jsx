import { useEffect, useState } from "react";

import Login from "./Pages/Login";
import DashboardLayout from "./layouts/DashboardLayout";
import Usuarios from "./Pages/Usuarios";

import {
  getUsuario,
  logout,
} from "./services/authService";
import { EVENTO_403 } from "./services/httpAuth";

export default function App() {

  const [usuario, setUsuario] = useState(getUsuario());

  const handleLogout = () => {

    logout();

    setUsuario(null);

  };

const [seccionActiva, setSeccionActiva] = useState("lecturas_resumen");

  const [avisoProhibido, setAvisoProhibido] = useState(null);

  useEffect(() => {
    const alProhibir = (e) => {
      setAvisoProhibido(e.detail);
      setTimeout(() => setAvisoProhibido(null), 5000);
    };
    window.addEventListener(EVENTO_403, alProhibir);
    return () => window.removeEventListener(EVENTO_403, alProhibir);
  }, []);

  if (!usuario) {

    return (

      <Login
        onLogin={setUsuario}
      />

    );

  }

  return (
    <>
      {avisoProhibido && (
        <div
          role="alert"
          style={{
            position: "fixed", top: 16, right: 16, zIndex: 9999,
            background: "#b91c1c", color: "#fff", padding: "10px 16px",
            borderRadius: 8, boxShadow: "0 4px 12px rgba(0,0,0,.25)",
          }}
        >
          {avisoProhibido}
        </div>
      )}
      <DashboardLayout
        usuario={usuario}
        onLogout={handleLogout}
        seccionActiva={seccionActiva}
        setSeccionActiva={setSeccionActiva}
      />
    </>
  );

}