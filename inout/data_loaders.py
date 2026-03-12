"""
Funciones de carga de datos reales desde CSVs.
Integra datos de oferta, tarifas, controles, tiempos y demanda con clusters.
"""
import os
import pandas as pd
from typing import Optional
from config import Config
from core.state import hhmm_to_minutes
from log.simple_logger import log_load, log_process, log_warn

# Mapeo de tipos de vehículo del CSV al formato del simulador
VEHICLE_TYPE_MAPPING = {
    'Auto': 'Car',
    'Moto': 'Motorbike',
    'Camion': 'Truck',
    'Bus': 'Bus'
}

def normalize_vehicle_type(tipo: str) -> str:
    """Normaliza tipo de vehículo del CSV al formato del simulador."""
    return VEHICLE_TYPE_MAPPING.get(tipo, tipo)


def load_capacity_data(cfg: Config) -> None:
    """
    Carga oferta_zer_lote.csv y oferta_via_nr.csv
    Actualiza cfg.capacity_by_class_type y cfg.unregulated_equivalents
    
    IMPORTANTE: Cuando USE_REAL_CAPACITIES está activo, esta función es la ÚNICA fuente de datos
    de capacidades. Limpia/sobrescribe cualquier dato sintético previo y solo usa datos reales.
    NO se mezcla con datos del sistema antiguo (build_unregulated_capacity, derive_capacity_by_class_type).
    """
    if not cfg.USE_REAL_CAPACITIES:
        return
    
    import math
    
    zonas_cargadas = set()
    
    # Leer oferta_zer_lote.csv (ZER y OffStreet)
    if cfg.REAL_CAPACITIES_PATH and os.path.exists(cfg.REAL_CAPACITIES_PATH):
        try:
            df = pd.read_csv(
                cfg.REAL_CAPACITIES_PATH,
                dtype={
                    'id_hexagono': 'int16',
                    'cupos': 'int32'
                }
            )
            
            # Convertir a string antes de mapear para evitar problemas con categorías
            df['tipologia_parqueadero'] = df['tipologia_parqueadero'].astype(str)
            df['tipo_vehiculo'] = df['tipo_vehiculo'].astype(str)
            
            # Mapear tipos de vehículo
            df['tipo_vehiculo'] = df['tipo_vehiculo'].map(VEHICLE_TYPE_MAPPING).fillna(df['tipo_vehiculo'])
            
            # Construir estructura: {zona: {tipologia: {tipo_veh: cupos}}}
            # IMPORTANTE: Cuando USE_REAL_CAPACITIES está activo, los datos reales reemplazan completamente
            # cualquier dato sintético previo. No se preservan datos del sistema antiguo.
            for _, row in df.iterrows():
                zid = int(row['id_hexagono'])
                tipologia = str(row['tipologia_parqueadero'])
                tipo_veh = str(row['tipo_vehiculo'])
                cupos = int(row['cupos'])
                
                # Inicializar zona desde cero (sin depender de datos sintéticos)
                if zid not in cfg.capacity_by_class_type:
                    cfg.capacity_by_class_type[zid] = {}
                
                # Inicializar tipología desde cero
                if tipologia not in cfg.capacity_by_class_type[zid]:
                    cfg.capacity_by_class_type[zid][tipologia] = {}
                
                # Asignar capacidad real (sobrescribe cualquier valor previo)
                cfg.capacity_by_class_type[zid][tipologia][tipo_veh] = cupos
                zonas_cargadas.add(zid)
            
            log_load(f"Capacidades cargadas desde {cfg.REAL_CAPACITIES_PATH}: {len(zonas_cargadas)} zonas únicas, {len(df)} filas procesadas", cfg)
        except Exception as e:
            from log.simple_logger import log_warn
            log_warn(f"Error cargando capacidades: {e}", cfg)
    
    # Leer oferta_via_nr.csv y construir Unregulated desde equivalentes
    if cfg.REAL_UNREGULATED_PATH and os.path.exists(cfg.REAL_UNREGULATED_PATH):
        try:
            df = pd.read_csv(
                cfg.REAL_UNREGULATED_PATH,
                dtype={'id_hexagono': 'int16', 'vehiculos_equivalentes': 'float32'}
            )
            
            for _, row in df.iterrows():
                zid = int(row['id_hexagono'])
                car_equiv = float(row['vehiculos_equivalentes'])
                
                # Guardar equivalente para uso futuro
                if car_equiv < 0:
                    car_equiv = 0.0
                cfg.unregulated_equivalents[zid] = car_equiv
                
                # Construir capacidad Unregulated por tipo de vehículo desde equivalentes
                # (misma lógica que build_unregulated_capacity)
                if zid not in cfg.capacity_by_class_type:
                    cfg.capacity_by_class_type[zid] = {}
                
                if "Unregulated" not in cfg.capacity_by_class_type[zid]:
                    cfg.capacity_by_class_type[zid]["Unregulated"] = {}
                
                # Car: 1.0x
                cap_car = math.floor(car_equiv) if car_equiv > 0 else 0
                # Motorbike: 0.25x => 4 motos / cupo auto
                cap_moto = math.floor(car_equiv * 4.0) if car_equiv > 0 else 0
                # Bus: 3.0x => 1 bus = 3 cupos auto
                cap_bus = math.floor(car_equiv / 3.0) if car_equiv > 0 else 0
                # Truck: 3.5x => 1 camión = 3.5 cupos auto
                cap_truck = math.floor(car_equiv / 3.5) if car_equiv > 0 else 0
                
                cfg.capacity_by_class_type[zid]["Unregulated"] = {
                    "Car": cap_car,
                    "Motorbike": cap_moto,
                    "Truck": cap_truck,
                    "Bus": cap_bus
                }
            
            log_load(f"Equivalentes no regulados cargados desde {cfg.REAL_UNREGULATED_PATH}: {len(cfg.unregulated_equivalents)} zonas", cfg)
        except Exception as e:
            log_warn(f"Error cargando equivalentes no regulados: {e}", cfg)


def load_tariff_data(cfg: Config) -> None:
    """
    Carga oferta_tarifas_hexagonos_tipologias.csv y oferta_tarifas_hexagonos.csv
    Actualiza cfg.tarifas_by_tipologia y cfg.tarifas_agregadas
    """
    if not cfg.USE_REAL_TARIFFS:
        return
    
    # Leer tarifas por tipología
    if cfg.REAL_TARIFFS_TIPOLOGIAS_PATH and os.path.exists(cfg.REAL_TARIFFS_TIPOLOGIAS_PATH):
        try:
            try:
                df = pd.read_csv(
                    cfg.REAL_TARIFFS_TIPOLOGIAS_PATH,
                    dtype={"id_hexagono": "int16", "tarifa_hr": "float32"},
                )
                if df.shape[1] == 1:
                    raise ValueError("single-column parse; retry with ';'")
            except Exception:
                df = pd.read_csv(
                    cfg.REAL_TARIFFS_TIPOLOGIAS_PATH,
                    sep=";",
                    dtype={"id_hexagono": "int16", "tarifa_hr": "float32"},
                )
            df.columns = (
                df.columns
                .astype(str)
                .str.replace("\ufeff", "", regex=False)  # BOM
                .str.replace("\r", "", regex=False)
                .str.replace("\n", "", regex=False)
                .str.strip()
            )
            # Convertir a string antes de mapear
            df['tipologia_parqueadero'] = df['tipologia_parqueadero'].astype(str)
            df['tipo_vehiculo'] = df['tipo_vehiculo'].astype(str)
            df['franja'] = df['franja'].astype(str)
            
            # Mapear tipos de vehículo
            df['tipo_vehiculo'] = df['tipo_vehiculo'].map(VEHICLE_TYPE_MAPPING).fillna(df['tipo_vehiculo'])
            
            # Construir estructura anidada
            for _, row in df.iterrows():
                zid = int(row['id_hexagono'])
                tipologia = str(row['tipologia_parqueadero'])
                tipo_veh = str(row['tipo_vehiculo'])
                franja = str(row['franja']).zfill(4)  # Asegurar formato HHMM
                tarifa = float(row['tarifa_hr'])
                
                if zid not in cfg.tarifas_by_tipologia:
                    cfg.tarifas_by_tipologia[zid] = {}
                if tipologia not in cfg.tarifas_by_tipologia[zid]:
                    cfg.tarifas_by_tipologia[zid][tipologia] = {}
                if tipo_veh not in cfg.tarifas_by_tipologia[zid][tipologia]:
                    cfg.tarifas_by_tipologia[zid][tipologia][tipo_veh] = {}
                
                cfg.tarifas_by_tipologia[zid][tipologia][tipo_veh][franja] = tarifa
            
            log_load(f"Tarifas por tipología cargadas desde {cfg.REAL_TARIFFS_TIPOLOGIAS_PATH}", cfg)
        except Exception as e:
            log_warn(f"Error cargando tarifas por tipología: {e}", cfg)
    
    # Leer tarifas agregadas
    if cfg.REAL_TARIFFS_HEXAGONOS_PATH and os.path.exists(cfg.REAL_TARIFFS_HEXAGONOS_PATH):
        try:
            df = pd.read_csv(
                cfg.REAL_TARIFFS_HEXAGONOS_PATH,
                dtype={
                    'id_hexagono': 'int16',
                    'tarifa_hr': 'float32'
                }
            )

            # Convertir a string antes de mapear
            df['tipo_vehiculo'] = df['tipo_vehiculo'].astype(str)
            df['franja'] = df['franja'].astype(str)
            
            df['tipo_vehiculo'] = df['tipo_vehiculo'].map(VEHICLE_TYPE_MAPPING).fillna(df['tipo_vehiculo'])
            
            for _, row in df.iterrows():
                zid = int(row['id_hexagono'])
                tipo_veh = str(row['tipo_vehiculo'])
                franja = str(row['franja']).zfill(4)
                tarifa = float(row['tarifa_hr'])
                
                if zid not in cfg.tarifas_agregadas:
                    cfg.tarifas_agregadas[zid] = {}
                if tipo_veh not in cfg.tarifas_agregadas[zid]:
                    cfg.tarifas_agregadas[zid][tipo_veh] = {}
                
                cfg.tarifas_agregadas[zid][tipo_veh][franja] = tarifa
            
            log_load(f"Tarifas agregadas cargadas desde {cfg.REAL_TARIFFS_HEXAGONOS_PATH}", cfg)
        except Exception as e:
            log_warn(f"Error cargando tarifas agregadas: {e}", cfg)
    
    # Calcular tarifas globales agregadas si tenemos tanto capacidades como tarifas
    if cfg.USE_REAL_CAPACITIES and cfg.USE_REAL_TARIFFS:
        _calculate_global_aggregated_tariffs(cfg)


def _calculate_global_aggregated_tariffs(cfg: Config) -> None:
    """
    Calcula tarifas globales agregadas (promedio ponderado por capacidades)
    para usar como fallback cuando una zona no tiene tarifa agregada.
    
    Estructura resultante: {tipo_vehiculo: {franja: tarifa}}
    """
    from collections import defaultdict
    
    # Agrupar tarifas y capacidades por (tipo_veh, franja, tipologia)
    # Para ZER y OffStreet solamente
    tarifas_por_grupo = defaultdict(list)  # (tipo_veh, franja) -> [(tarifa, capacidad)]
    tarifas_sin_peso = defaultdict(list)    # (tipo_veh, franja) -> [tarifa] (para inconsistencias)
    
    # Recorrer todas las zonas que tienen tarifas por tipología
    for zid, tipologias in cfg.tarifas_by_tipologia.items():
        # Solo considerar ZER y OffStreet
        for tipologia in ['ZER', 'OffStreet']:
            if tipologia not in tipologias:
                continue
            
            for tipo_veh, franjas in tipologias[tipologia].items():
                for franja, tarifa in franjas.items():
                    # Verificar si existe capacidad para esta combinación
                    tiene_capacidad = (
                        zid in cfg.capacity_by_class_type and
                        tipologia in cfg.capacity_by_class_type[zid] and
                        tipo_veh in cfg.capacity_by_class_type[zid][tipologia]
                    )
                    
                    if tiene_capacidad:
                        capacidad = cfg.capacity_by_class_type[zid][tipologia][tipo_veh]
                        if capacidad > 0:
                            # Hay consistencia: usar ponderado
                            tarifas_por_grupo[(tipo_veh, franja)].append((tarifa, capacidad))
                        else:
                            # Capacidad 0: usar promedio aritmético
                            tarifas_sin_peso[(tipo_veh, franja)].append(tarifa)
                    else:
                        # No hay capacidad: usar promedio aritmético
                        tarifas_sin_peso[(tipo_veh, franja)].append(tarifa)
    
    # Calcular promedios ponderados o aritméticos
    for (tipo_veh, franja), valores in tarifas_por_grupo.items():
        if valores:
            # Promedio ponderado
            total_peso = sum(cap for _, cap in valores)
            if total_peso > 0:
                tarifa_ponderada = sum(tar * cap for tar, cap in valores) / total_peso
                if tipo_veh not in cfg.tarifas_globales_agregadas:
                    cfg.tarifas_globales_agregadas[tipo_veh] = {}
                cfg.tarifas_globales_agregadas[tipo_veh][franja] = tarifa_ponderada
    
    # Para inconsistencias, calcular promedio aritmético
    for (tipo_veh, franja), tarifas in tarifas_sin_peso.items():
        if tarifas:
            tarifa_promedio = sum(tarifas) / len(tarifas)
            if tipo_veh not in cfg.tarifas_globales_agregadas:
                cfg.tarifas_globales_agregadas[tipo_veh] = {}
            # Si ya existe (de ponderado), mantener el ponderado, sino usar promedio
            if franja not in cfg.tarifas_globales_agregadas[tipo_veh]:
                cfg.tarifas_globales_agregadas[tipo_veh][franja] = tarifa_promedio
    
    total_franjas = sum(len(franjas) for franjas in cfg.tarifas_globales_agregadas.values())
    log_process(f"Tarifas globales agregadas calculadas: {len(cfg.tarifas_globales_agregadas)} tipos de vehículo, {total_franjas} franjas totales", cfg)


def load_enforcement_data(cfg: Config) -> None:
    if not cfg.USE_REAL_ENFORCEMENT:
        return

    if cfg.REAL_ENFORCEMENT_PATH and os.path.exists(cfg.REAL_ENFORCEMENT_PATH):
        try:
            df = pd.read_csv(
                cfg.REAL_ENFORCEMENT_PATH,
                dtype={
                    "id_hexagono": "int32",
                    "prob_multa": "float32",
                    "valor_multa": "float64",
                },
            )

            df["tipo_vehiculo"] = df["tipo_vehiculo"].astype(str)
            df["franja"] = df["franja"].astype(str)

            df["tipo_vehiculo"] = df["tipo_vehiculo"].map(VEHICLE_TYPE_MAPPING).fillna(df["tipo_vehiculo"])

            smdlv_cop = float(getattr(cfg, "SMDLV_COP", 0.0) or 0.0)
            if smdlv_cop <= 0:
                raise ValueError("cfg.SMDLV_COP must be > 0")

            for _, row in df.iterrows():
                zid = int(row["id_hexagono"])
                tipo_veh = str(row["tipo_vehiculo"])
                franja = str(row["franja"]).zfill(4)

                prob = float(row["prob_multa"])
                if prob < 0.0:
                    prob = 0.0
                elif prob > 1.0:
                    prob = 1.0

                valor_cop = float(row["valor_multa"])
                valor = valor_cop / 1000.0

                if zid not in cfg.controles_multa:
                    cfg.controles_multa[zid] = {}
                if tipo_veh not in cfg.controles_multa[zid]:
                    cfg.controles_multa[zid][tipo_veh] = {}

                cfg.controles_multa[zid][tipo_veh][franja] = {
                    "prob_multa": prob,
                    "valor_multa": valor,
                }

            log_load(f"Controles de multa cargados desde {cfg.REAL_ENFORCEMENT_PATH}", cfg)
        except Exception as e:
            log_warn(f"Error cargando controles de multa: {e}", cfg)



def load_parking_times_data(cfg: Config) -> None:
    """
    Carga tiempos_parqueo.csv
    Actualiza cfg.tiempos_parqueo
    """
    if not cfg.USE_REAL_PARKING_TIMES:
        return
    
    if cfg.REAL_PARKING_TIMES_PATH and os.path.exists(cfg.REAL_PARKING_TIMES_PATH):
        try:
            df = pd.read_csv(
                cfg.REAL_PARKING_TIMES_PATH,
                dtype={
                    'id_hexagono': 'int16',
                    'valor': 'float32'
                }
            )
            
            # Convertir a string antes de mapear
            df['tipologia_parqueadero'] = df['tipologia_parqueadero'].astype(str)
            df['tipo_vehiculo'] = df['tipo_vehiculo'].astype(str)
            df['franja'] = df['franja'].astype(str)
            
            df['tipo_vehiculo'] = df['tipo_vehiculo'].map(VEHICLE_TYPE_MAPPING).fillna(df['tipo_vehiculo'])
            
            for _, row in df.iterrows():
                zid = int(row['id_hexagono'])
                tipologia = str(row['tipologia_parqueadero'])
                tipo_veh = str(row['tipo_vehiculo'])
                franja = str(row['franja']).zfill(4)
                tiempo = float(row['valor'])
                
                if zid not in cfg.tiempos_parqueo:
                    cfg.tiempos_parqueo[zid] = {}
                if tipologia not in cfg.tiempos_parqueo[zid]:
                    cfg.tiempos_parqueo[zid][tipologia] = {}
                if tipo_veh not in cfg.tiempos_parqueo[zid][tipologia]:
                    cfg.tiempos_parqueo[zid][tipologia][tipo_veh] = {}
                
                cfg.tiempos_parqueo[zid][tipologia][tipo_veh][franja] = tiempo
            
            log_load(f"Tiempos de parqueo cargados desde {cfg.REAL_PARKING_TIMES_PATH}", cfg)
        except Exception as e:
            log_warn(f"Error cargando tiempos de parqueo: {e}", cfg)


def load_demand_with_clusters_data(cfg: Config) -> None:
    """
    Carga demanda_llegadas_con_perfil_conductual.csv
    Actualiza cfg.demanda_by_zone_tick_cluster
    
    Estructura resultante:
    {zona_id: {minuto: {tipo_vehiculo: {cluster_id: cantidad}}}}
    """
    if not cfg.USE_REAL_DEMAND_WITH_CLUSTERS:
        return
    
    if cfg.REAL_DEMAND_CLUSTERS_PATH and os.path.exists(cfg.REAL_DEMAND_CLUSTERS_PATH):
        try:
            df = pd.read_csv(
                cfg.REAL_DEMAND_CLUSTERS_PATH,
                dtype={
                    'id_hexagono': 'int16',
                    'cantidad': 'int16'
                }
            )
            
            # Convertir a string antes de mapear
            df['tipo_vehiculo'] = df['tipo_vehiculo'].astype(str)
            df['franja'] = df['franja'].astype(str)
            df['cluster_id'] = df['cluster_id'].astype(str)
            
            # Mapear tipos de vehículo
            df['tipo_vehiculo'] = df['tipo_vehiculo'].map(VEHICLE_TYPE_MAPPING).fillna(df['tipo_vehiculo'])
            
            # Convertir franja HHMM a minutos desde medianoche
            df['minuto'] = df['franja'].apply(lambda x: hhmm_to_minutes(str(x).zfill(4)))
            
            # Obtener todas las zonas únicas ANTES de filtrar
            zonas_unicas_antes = df['id_hexagono'].nunique()
            
            # Filtrar filas con cantidad > 0 para optimizar memoria
            df = df[df['cantidad'] > 0].copy()
            
            zonas_unicas_despues = df['id_hexagono'].nunique()
            
            if zonas_unicas_antes != zonas_unicas_despues:
                zonas_perdidas = zonas_unicas_antes - zonas_unicas_despues
                log_warn(f"{zonas_perdidas} zona(s) eliminada(s) por tener todas las cantidades en 0", cfg)
            
            # Construir estructura anidada
            for _, row in df.iterrows():
                zid = int(row['id_hexagono'])
                minuto = int(row['minuto'])
                tipo_veh = str(row['tipo_vehiculo'])
                cluster_id = str(row['cluster_id'])
                cantidad = int(row['cantidad'])
                
                if zid not in cfg.demanda_by_zone_tick_cluster:
                    cfg.demanda_by_zone_tick_cluster[zid] = {}
                if minuto not in cfg.demanda_by_zone_tick_cluster[zid]:
                    cfg.demanda_by_zone_tick_cluster[zid][minuto] = {}
                if tipo_veh not in cfg.demanda_by_zone_tick_cluster[zid][minuto]:
                    cfg.demanda_by_zone_tick_cluster[zid][minuto][tipo_veh] = {}
                
                cfg.demanda_by_zone_tick_cluster[zid][minuto][tipo_veh][cluster_id] = cantidad
            
            log_load(f"Demanda con clusters cargada desde {cfg.REAL_DEMAND_CLUSTERS_PATH}", cfg)
        except Exception as e:
            log_warn(f"Error cargando demanda con clusters: {e}", cfg)

