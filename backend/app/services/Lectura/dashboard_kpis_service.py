from datetime import date, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import func, case
from app.model import ResumenDiarioLector, Actividad, Trabajador
from app.services.geo_utils import EN_PUNTO, FUERA_DE_PUNTO, SIN_GPS, SIN_REFERENCIA, metricas_gps

class KpiLecturaService:

    @staticmethod
    def _calcular_fechas_por_periodo(periodo: str = None, fecha_inicio: date = None, fecha_fin: date = None):
        if fecha_inicio and fecha_fin:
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
        
        return fecha_inicio, fecha_fin

    @classmethod
    def obtener_kpis_generales(cls, db: Session, fecha_inicio: date = None, fecha_fin: date = None, zona_id: str = None, periodo: str = None) -> dict:
        f_inicio, f_fin = cls._calcular_fechas_por_periodo(periodo, fecha_inicio, fecha_fin)
        query_resumen = db.query(
            func.sum(ResumenDiarioLector.cantidad_lecturas).label("prog"),
            func.sum(ResumenDiarioLector.lecturas_realizadas).label("real"),
            func.avg(ResumenDiarioLector.eficiencia).label("eficiencia_prom"),
            func.sum(ResumenDiarioLector.cantidad_impedimentos).label("impedimentos"),
            func.sum(ResumenDiarioLector.cantidad_observaciones).label("observaciones"),
            func.sum(ResumenDiarioLector.duracion_total_min).label("duracion_total_minutos")
        )        
        if f_inicio and f_fin:
            query_resumen = query_resumen.filter(ResumenDiarioLector.fecha.between(f_inicio, f_fin))    
            
        if zona_id:
            subq_zona = db.query(Actividad.ccodprs).filter(Actividad.cmetfac == zona_id)
            if f_inicio and f_fin:
                subq_zona = subq_zona.filter(func.date(Actividad.fecha).between(f_inicio, f_fin))
            lectores_en_zona = subq_zona.distinct().subquery()
            
            query_resumen = query_resumen.filter(ResumenDiarioLector.ccodprs.in_(lectores_en_zona))
            
        res_resumen = query_resumen.first()
        prog = float(res_resumen.prog or 0)
        real = float(res_resumen.real or 0)
        impedimentos = float(res_resumen.impedimentos or 0)
        observaciones = float(res_resumen.observaciones or 0)
        duracion_total_min = float(res_resumen.duracion_total_minutos or 0.0)
        
        cumplimiento_lectura = round((real / prog * 100), 2) if prog > 0 else 0.0
        horas_campo = duracion_total_min / 60.0
        productividad_lectura = round(real / horas_campo, 2) if horas_campo > 0 else 0.0
        tiempo_promedio_lectura = round(duracion_total_min / real, 2) if real > 0 else 0.0
        impedimentos_lectura = round((impedimentos / prog * 100), 2) if prog > 0 else 0.0
        observaciones_lectura = round((observaciones / real * 100), 2) if real > 0 else 0.0
        
        def _cuenta(estado):
            return func.coalesce(func.sum(case((Actividad.estado_gps == estado, 1), else_=0)), 0)

        query_act = db.query(
            _cuenta(EN_PUNTO).label("en_punto"),
            _cuenta(FUERA_DE_PUNTO).label("fuera"),
            _cuenta(SIN_GPS).label("sin_gps"),
            _cuenta(SIN_REFERENCIA).label("sin_ref"),
        )
        
        if f_inicio and f_fin:
            query_act = query_act.filter(func.date(Actividad.fecha).between(f_inicio, f_fin))    
            
        if zona_id:
            query_act = query_act.filter(Actividad.cmetfac == zona_id)
            
        res_act = query_act.first()
        gps = metricas_gps(
            res_act.en_punto if res_act else 0, res_act.fuera if res_act else 0,
            res_act.sin_gps if res_act else 0, res_act.sin_ref if res_act else 0,
        )
        cobertura_georreferenciada = gps["cobertura_gps"]
        actividades_fuera_de_punto = gps["pct_fuera_de_punto"]
        
        return {
            "total_lecturas_programadas": int(prog),
            "total_lecturas_realizadas": int(real),
            "cumplimiento_lectura": cumplimiento_lectura,
            "productividad_lectura": productividad_lectura,
            "tiempo_promedio_lectura": tiempo_promedio_lectura,
            "impedimentos_lectura": impedimentos_lectura,
            "observaciones_lectura": observaciones_lectura,
            "cobertura_georreferenciada": cobertura_georreferenciada,
            "actividades_fuera_de_punto": actividades_fuera_de_punto,
            "lecturas_en_punto": gps["en_punto"],
            "lecturas_fuera_de_punto": gps["fuera_de_punto"],
            "lecturas_sin_gps": gps["sin_gps"],
            "lecturas_sin_referencia": gps["sin_referencia"],
            "total_impedimentos": int(impedimentos),
            "total_observaciones": int(observaciones)
        }

    @classmethod
    def obtener_ranking_lectores(cls, db: Session, fecha_inicio: date = None, fecha_fin: date = None, limit: int = 10, periodo: str = None) -> list:
        f_inicio, f_fin = cls._calcular_fechas_por_periodo(periodo, fecha_inicio, fecha_fin)

        query = db.query(
            Trabajador.ccodprs,
            Trabajador.nombre,
            func.sum(ResumenDiarioLector.lecturas_realizadas).label("total_lecturas"),
            func.avg(ResumenDiarioLector.eficiencia).label("eficiencia_prom"),
            func.avg(ResumenDiarioLector.promedio_min).label("tiempo_prom"),
            func.sum(ResumenDiarioLector.duracion_total_min).label("duracion_total")
        ).join(ResumenDiarioLector, Trabajador.ccodprs == ResumenDiarioLector.ccodprs)
        
        if f_inicio and f_fin:
            query = query.filter(ResumenDiarioLector.fecha.between(f_inicio, f_fin))
            
        query = query.group_by(Trabajador.ccodprs, Trabajador.nombre)\
                     .order_by(func.avg(ResumenDiarioLector.eficiencia).desc())\
                     .limit(limit)
                     
        resultados = query.all()
        ranking = []
        for r in resultados:
            ranking.append({
                "ccodprs": r.ccodprs,
                "nombre": r.nombre,
                "total_lecturas": int(r.total_lecturas or 0),
                "eficiencia_promedio": round(float(r.eficiencia_prom or 0.0), 2),
                "promedio_min_por_lectura": round(float(r.tiempo_prom or 0.0), 2),
                "duracion_total_min": round(float(r.duracion_total or 0.0), 2)
            })
        return ranking