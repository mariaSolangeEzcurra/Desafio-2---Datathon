from sqlalchemy.orm import Session
from sqlalchemy import desc, func, case
from datetime import date, timedelta
from fastapi import HTTPException
from typing import Optional, List
import logging

from app.model import Alerta, Conexion, Intervencion, ResumenDiarioLector, Trabajador, Actividad, Usuario, Zona
from app.services.geo_utils import EN_PUNTO, FUERA_DE_PUNTO, SIN_GPS, SIN_REFERENCIA, metricas_gps
from app.services.umbrales_adaptativos import ConfigUmbrales, REGLAS_LECTURA, umbral_para
from app.services.jornadas import tabla_lectura

logger = logging.getLogger(__name__)

class AlertasService:

    @staticmethod
    def _calcular_fechas_por_periodo(periodo: Optional[str], fecha_inicio: Optional[date] = None, fecha_fin: Optional[date] = None):
        if fecha_inicio or fecha_fin:
            return fecha_inicio, fecha_fin
            
        hoy = date.today()
        if periodo == "hoy":
            return hoy, hoy
        elif periodo == "semana":
            return hoy - timedelta(days=7), hoy
        elif periodo == "mes":
            return hoy - timedelta(days=30), hoy
        elif periodo == "3meses":
            return hoy - timedelta(days=90), hoy
            
        return None, None

    @staticmethod
    def listar_alertas(
        db: Session, 
        estado: Optional[str] = None, 
        zona_id: Optional[str] = None, 
        ccodprs: Optional[str] = None, 
        fecha: Optional[date] = None,
        fecha_inicio: Optional[date] = None,
        fecha_fin: Optional[date] = None,
        periodo: Optional[str] = None
    ) -> List[Alerta]:
        query = db.query(Alerta)
        
        if estado:
            query = query.filter(Alerta.estado_alerta == estado)
        if zona_id:
            # Acepta el ID de zona (Z-DIS-1001) o el grupo de facturación (1001)
            query = query.filter((Alerta.zona_id == zona_id) | Alerta.zona.has(Zona.cmetfac == zona_id))
        if ccodprs:
            query = query.filter(Alerta.ccodprs == ccodprs)

        f_inicio, f_fin = AlertasService._calcular_fechas_por_periodo(periodo, fecha_inicio, fecha_fin)
        
        if fecha:
            query = query.filter(Alerta.fecha == fecha)
        elif f_inicio and f_fin:
            query = query.filter(Alerta.fecha.between(f_inicio, f_fin))
        elif f_inicio:
            query = query.filter(Alerta.fecha >= f_inicio)
        elif f_fin:
            query = query.filter(Alerta.fecha <= f_fin)

        return query.order_by(desc(Alerta.fecha_generacion)).all()

    @staticmethod
    def cambiar_estado_operativo(
        db: Session, 
        alerta_id: str, 
        nuevo_estado: str, 
        comentario: str, 
        supervisor_id: Optional[str] = None
    ) -> Alerta:
        alerta = db.query(Alerta).filter(Alerta.alerta_id == alerta_id).first()
        if not alerta:
            raise HTTPException(status_code=404, detail="Alerta no encontrada.")
            
        estados_validos = ["Pendiente", "En Revisión", "Escalada", "Resuelto"]
        if nuevo_estado not in estados_validos:
            raise HTTPException(
                status_code=400, 
                detail=f"Estado inválido. Los estados permitidos son: {', '.join(estados_validos)}"
            )
            
        limpio_supervisor_id = None if supervisor_id in [None, "", "string"] else supervisor_id
        if limpio_supervisor_id:
            supervisor_existe = db.query(Usuario).filter(Usuario.id_usuario == limpio_supervisor_id).first()
            if not supervisor_existe:
                raise HTTPException(
                    status_code=400, 
                    detail=f"El supervisor con ID '{limpio_supervisor_id}' no existe en la base de datos."
                )
        try:
            alerta.estado_alerta = nuevo_estado
            alerta.comentario_resolucion = comentario
            alerta.supervisor_id = limpio_supervisor_id
            intervencion = Intervencion(
                alerta_id=alerta_id,
                supervisor_id=limpio_supervisor_id,
                accion_tomada=f"Cambio de estado a [{nuevo_estado}]: {comentario}"
            )
            db.add(intervencion)
            db.commit()
            db.refresh(alerta)
            return alerta
        except Exception as e:
            db.rollback()
            logger.error(f"Error al actualizar estado de alerta {alerta_id}: {str(e)}")
            raise HTTPException(status_code=500, detail="Error interno al actualizar la alerta.")

    @staticmethod
    def evaluar_reglas_gps(en_punto, fuera, sin_gps, sin_ref, umbral_cobertura: float = 80.0, umbral_fuera: float = 10.0):
        """Reglas de alerta GPS de un trabajador/zona/día.

        Devuelve tuplas (kpi_nombre, cod_kpi, valor, umbral, motivo, nivel) para
        registrar_alerta. Una regla sin denominador (0) no se evalúa.
        """
        m = metricas_gps(en_punto, fuera, sin_gps, sin_ref)
        reglas = []
        if m["evaluable_cobertura"] and m["cobertura_gps"] < umbral_cobertura:
            reglas.append(("Cobertura georreferenciada", "GPS", m["cobertura_gps"], umbral_cobertura,
                           f"Cobertura GPS baja: {m['cobertura_gps']}% (Mínimo esperado: {umbral_cobertura:.4g}%).", "Medio"))
        if m["evaluable_fuera"] and m["pct_fuera_de_punto"] > umbral_fuera:
            reglas.append(("Actividades fuera de punto", "FUERA", m["pct_fuera_de_punto"], umbral_fuera,
                           f"Exceso de lecturas fuera del radio permitido: {m['pct_fuera_de_punto']}% (Umbral máximo: {umbral_fuera:.4g}%).", "Alto"))
        return reglas

    @staticmethod
    def zonas_por_grupo(db: Session, fecha: Optional[date] = None) -> dict:
        """Traduce (trabajador, grupo de facturación, fecha) al zona_id de la tabla zonas.

        Alerta.zona_id es clave foránea de zonas ("Z-DIS-1001"), mientras que las actividades
        guardan solo el grupo ("1001"). Si un trabajador tiene lecturas del mismo grupo en
        varios distritos, se usa la zona con más lecturas.
        """
        total = func.count(Actividad.actividad_id)
        consulta = (
            db.query(Actividad.ccodprs, Actividad.cmetfac, Actividad.fecha, Zona.zona_id)
            .join(Conexion, Conexion.ccodcnx == Actividad.ccodcnx)
            .join(Zona, Zona.zona_id == Conexion.zona_id)
            .filter(Zona.cmetfac == Actividad.cmetfac)
        )
        if fecha:
            consulta = consulta.filter(func.date(Actividad.fecha) == fecha)
        filas = (
            consulta.group_by(Actividad.ccodprs, Actividad.cmetfac, Actividad.fecha, Zona.zona_id)
            .order_by(total.desc(), Zona.zona_id)
            .all()
        )
        zonas = {}
        for ccodprs, cmetfac, dia, zona_id in filas:
            zonas.setdefault((ccodprs, cmetfac, dia), zona_id)
        return zonas

    @staticmethod
    def evaluar_y_generar_alertas(db: Session, fecha_evaluacion: Optional[date] = None, modo_umbral: Optional[str] = None) -> int:
        """Evalúa los KPIs por trabajador y genera alertas automáticas.

        modo_umbral: "fijo" (por defecto, o UMBRALES_MODO) o "adaptativo" (umbral por zona
        con mediana/MAD o percentiles de días anteriores; si la zona no tiene historia
        suficiente se usa el umbral fijo).
        """
        target_fecha = fecha_evaluacion or date.today()
        cfg = ConfigUmbrales.desde_entorno(modo=modo_umbral)
        historia = (tabla_lectura(db, target_fecha - timedelta(days=cfg.ventana_dias), target_fecha - timedelta(days=1))
                    if cfg.modo == "adaptativo" else None)

        def U(cod, zona):
            columna, direccion, fijo = REGLAS_LECTURA[cod]
            return umbral_para(historia, zona, columna, direccion, fijo, target_fecha, cfg)[0]
        alertas_creadas = 0        
        alertas_existentes = set(
            res[0] for res in db.query(Alerta.alerta_id).filter(Alerta.fecha == target_fecha).all()
        )

        try:
            zonas = AlertasService.zonas_por_grupo(db, target_fecha)

            def registrar_alerta(ccodprs, zona, kpi_nombre, cod_kpi, valor, umbral, motivo, nivel_prioridad):
                nonlocal alertas_creadas
                alerta_id = f"ALT-{str(ccodprs).strip()}-{target_fecha.strftime('%Y%m%d')}-{cod_kpi}"
                
                if alerta_id not in alertas_existentes:
                    nueva = Alerta(
                        alerta_id=alerta_id,
                        nivel=nivel_prioridad,
                        kpi=kpi_nombre,
                        motivo=motivo,
                        fecha=target_fecha,
                        estado_alerta="Pendiente",
                        ccodprs=str(ccodprs).strip(),
                        zona_id=zonas.get((ccodprs, zona, target_fecha)),
                        valor_actual=round(float(valor), 2),
                        valor_umbral=float(umbral),
                        prioridad=nivel_prioridad
                    )
                    db.add(nueva)
                    alertas_existentes.add(alerta_id)
                    alertas_creadas += 1

            resumenes = db.query(ResumenDiarioLector, Trabajador)\
                .join(Trabajador, ResumenDiarioLector.ccodprs == Trabajador.ccodprs)\
                .filter(func.date(ResumenDiarioLector.fecha) == target_fecha)\
                .all()

            for resumen, trabajador in resumenes:
                prog = resumen.cantidad_lecturas or 0
                real = resumen.lecturas_realizadas or 0
                impedimentos = resumen.cantidad_impedimentos or 0
                observaciones = resumen.cantidad_observaciones or 0
                duracion_total_min = resumen.duracion_total_min or 0.0
                ccodprs = trabajador.ccodprs
                zona = resumen.cmetfac
                
                horas_campo = duracion_total_min / 60.0
                cumplimiento = (real / prog * 100) if prog > 0 else 0.0
                productividad = (real / horas_campo) if horas_campo > 0 else 0.0
                tiempo_prom = (duracion_total_min / real) if real > 0 else 0.0
                pct_imp = (impedimentos / prog * 100) if prog > 0 else 0.0
                pct_obs = (observaciones / real * 100) if real > 0 else 0.0
                
                u = U("CUMP", zona)
                if prog > 0 and cumplimiento < u:
                    nivel = "Alto" if cumplimiento < 70.0 else "Medio"
                    registrar_alerta(ccodprs, zona, "Cumplimiento de lectura", "CUMP", cumplimiento, u, 
                                     f"Cumplimiento bajo: {round(cumplimiento, 2)}% (Mínimo esperado: {u:.4g}%).", nivel)
                u = U("PROD", zona)
                if horas_campo > 0 and productividad < u:
                    registrar_alerta(ccodprs, zona, "Productividad de lectura", "PROD", productividad, u, 
                                     f"Productividad baja: {round(productividad, 2)} lect./hora.", "Medio")
                u = U("TPROM", zona)
                if real > 0 and tiempo_prom > u:
                    registrar_alerta(ccodprs, zona, "Tiempo promedio de lectura", "TPROM", tiempo_prom, u, 
                                     f"Tiempo promedio elevado: {round(tiempo_prom, 2)} min/lectura.", "Medio")
                u = U("IMP", zona)
                if prog > 0 and pct_imp > u:
                    registrar_alerta(ccodprs, zona, "Impedimentos de lectura", "IMP", pct_imp, u, 
                                     f"Alto índice de impedimentos: {round(pct_imp, 2)}% (Umbral máximo: {u:.4g}%).", "Alto")
                u = U("OBS", zona)
                if real > 0 and pct_obs > u:
                    registrar_alerta(ccodprs, zona, "Observaciones de lectura", "OBS", pct_obs, u, 
                                     f"Exceso de observaciones: {round(pct_obs, 2)}% (Umbral máximo: {u:.4g}%).", "Alto")

            def _cuenta(estado):
                return func.coalesce(func.sum(case((Actividad.estado_gps == estado, 1), else_=0)), 0)

            actividades_por_trabajador = db.query(
                Actividad.ccodprs,
                Actividad.cmetfac,
                _cuenta(EN_PUNTO).label("en_punto"),
                _cuenta(FUERA_DE_PUNTO).label("fuera"),
                _cuenta(SIN_GPS).label("sin_gps"),
                _cuenta(SIN_REFERENCIA).label("sin_ref")
            ).filter(func.date(Actividad.fecha) == target_fecha)\
            .group_by(Actividad.ccodprs, Actividad.cmetfac)\
            .all()

            for ccodprs, zona_act, en_punto, fuera, sin_gps, sin_ref in actividades_por_trabajador:
                for kpi_gps in AlertasService.evaluar_reglas_gps(en_punto, fuera, sin_gps, sin_ref,
                                                                 U("GPS", zona_act), U("FUERA", zona_act)):
                    registrar_alerta(ccodprs, zona_act, *kpi_gps)

            db.commit()
            return alertas_creadas

        except Exception as e:
            db.rollback()
            logger.error(f"Error al evaluar y generar alertas para la fecha {target_fecha}: {str(e)}", exc_info=True)
            raise HTTPException(status_code=500, detail="Error interno durante el procesamiento de alertas.")