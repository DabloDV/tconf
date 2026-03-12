#!/usr/bin/env python3
"""
Generador de escenarios de prueba para el simulador de estacionamiento.
Crea sets de archivos CSV sintéticos para probar diferentes casos extremos del flujo estructurado de colas.

Cada escenario se genera en un directorio separado con nombres nemotécnicos.
Los archivos generados tienen los mismos nombres que los originales para sustitución directa.
"""

import os
import csv
from pathlib import Path
from typing import Dict, List, Tuple

# Configuración base
BASE_DIR = Path("test_scenarios")
SCENARIOS_DIR = BASE_DIR / "scenarios"

# IDs de zonas para cada caso (evitar colisiones entre escenarios)
ZONA_BASE = {
    "caso1_migracion_inmediata": {"sin_capacidad": 9999, "vecino": 9994},
    "caso2_salida_sistema": {"aislada": 9998},
    "caso3_parqueo_directo": {"con_capacidad": 9997},
    "caso4_entrada_cola": {"limitada": 9996},
    "caso5_migracion_desde_cola": {"sin_cupos": 9995, "vecina": 9994},
    "caso6_cambio_ilegal": {"sin_legal": 9993},
    "caso7_cambio_tipologia": {"ambas_tipologias": 9992},
    "caso8_zona_saturada": {"saturada": 9991},
    "caso9_solo_ilegal": {"solo_ilegal": 9990},
    "caso10_solo_una_tipologia": {"solo_zer": 9989},
}

# Tipos de vehículo y clusters
VEHICLE_TYPES = ["Auto", "Moto"]
CLUSTERS = ["CLUSTER_0", "CLUSTER_1", "CLUSTER_2", "CLUSTER_3"]
TIPOLOGIAS = ["ZER", "OffStreet", "Unregulated"]

# Franjas horarias de prueba (solo las necesarias para pruebas)
FRANJAS_TEST = ["0800", "0805", "0810", "0815", "0820"]

def ensure_dir(path: Path):
    """Crea directorio si no existe"""
    path.mkdir(parents=True, exist_ok=True)

def write_csv(filepath: Path, headers: List[str], rows: List[List]):
    """Escribe archivo CSV"""
    with open(filepath, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)

print("Iniciando generación de escenarios de prueba...")
print(f"Directorio base: {BASE_DIR.absolute()}")

# ============================================================================
# FUNCIONES HELPER PARA GENERAR ARCHIVOS
# ============================================================================

def generate_od_matrix(origin_zones: List[int], dest_zones: List[int], 
                       base_distance: float = 500.0) -> List[List]:
    """Genera matriz OD mínima entre zonas origen y destino"""
    rows = []
    for orig in origin_zones:
        for dest in dest_zones:
            if orig == dest:
                continue
            # Distancia base + variación pequeña
            distance = base_distance + abs(orig - dest) * 10.0
            rows.append([orig, dest, 0, distance, 0, distance])
    return rows

def generate_demanda_clusters(zona_id: int, franja: str, cantidad: int = 1, 
                              cluster: str = "CLUSTER_0", tipo_veh: str = "Auto") -> List[List]:
    """Genera filas de demanda con clusters"""
    return [[zona_id, tipo_veh, franja, cluster, cantidad]]

def generate_capacidades_zer_lote(zona_id: int, tipologia: str, tipo_veh: str, 
                                  cupos: float) -> List[List]:
    """Genera fila de capacidad ZER/Lote"""
    return [[zona_id, tipologia, tipo_veh, cupos]]

def generate_capacidad_via_nr(zona_id: int, equivalentes: float) -> List[List]:
    """Genera fila de capacidad vía no regulada"""
    return [[zona_id, equivalentes]]

def generate_tarifas_tipologias(zona_id: int, tipologia: str, tipo_veh: str, 
                                franja: str, tarifa: float) -> List[List]:
    """Genera fila de tarifa por tipología"""
    return [[zona_id, tipologia, tipo_veh, franja, tarifa]]

def generate_tarifas_hexagonos(zona_id: int, tipo_veh: str, franja: str, 
                               tarifa: float) -> List[List]:
    """Genera fila de tarifa agregada por hexágono"""
    return [[zona_id, tipo_veh, franja, tarifa]]

def generate_controles(zona_id: int, tipo_veh: str, franja: str, 
                      prob_control: float, valor_multa: float) -> List[List]:
    """Genera fila de control de multa"""
    return [[zona_id, tipo_veh, franja, prob_control, valor_multa]]

def generate_tiempos_parqueo(zona_id: int, tipologia: str, tipo_veh: str, 
                            franja: str, tiempo: float) -> List[List]:
    """Genera fila de tiempo de parqueo"""
    return [[zona_id, tipologia, tipo_veh, franja, tiempo]]

print("[OK] Funciones helper definidas")

# ============================================================================
# GENERADORES DE CASOS ESPECÍFICOS
# ============================================================================

def generate_caso1_migracion_inmediata(scenario_dir: Path):
    """
    Caso 1: Agente llega a zona sin capacidad → migración inmediata
    - Zona 9999: sin capacidad (ZER, OffStreet, Unregulated = 0)
    - Zona 9994: vecino con capacidad
    - Demanda: 1 agente Auto en zona 9999, franja 0800
    """
    print("  Generando Caso 1: Migración inmediata...")
    zonas = [9999, 9994]
    
    # oferta_zer_lote.csv
    rows_zer = []
    # Zona 9999: sin capacidad
    rows_zer.extend(generate_capacidades_zer_lote(9999, "ZER", "Auto", 0.0))
    rows_zer.extend(generate_capacidades_zer_lote(9999, "OffStreet", "Auto", 0.0))
    # Zona 9994: con capacidad (vecino)
    rows_zer.extend(generate_capacidades_zer_lote(9994, "ZER", "Auto", 10.0))
    rows_zer.extend(generate_capacidades_zer_lote(9994, "OffStreet", "Auto", 10.0))
    write_csv(scenario_dir / "oferta_zer_lote.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"],
              rows_zer)
    
    # oferta_via_nr.csv
    rows_via = []
    rows_via.extend(generate_capacidad_via_nr(9999, 0.0))  # Sin capacidad ilegal
    rows_via.extend(generate_capacidad_via_nr(9994, 20.0))  # Con capacidad ilegal
    write_csv(scenario_dir / "oferta_via_nr.csv",
              ["id_hexagono", "vehiculos_equivalentes"],
              rows_via)
    
    # demanda_llegadas_con_perfil_conductual.csv
    rows_demanda = []
    rows_demanda.extend(generate_demanda_clusters(9999, "0800", 1, "CLUSTER_0", "Auto"))
    write_csv(scenario_dir / "demanda_llegadas_con_perfil_conductual.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "cluster_id", "cantidad"],
              rows_demanda)
    
    # oferta_tarifas_hexagonos_tipologias.csv
    rows_tar_tip = []
    for franja in FRANJAS_TEST:
        # Zona 9999: tarifas (aunque no tenga capacidad, para consistencia)
        rows_tar_tip.extend(generate_tarifas_tipologias(9999, "ZER", "Auto", franja, 5000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9999, "OffStreet", "Auto", franja, 5000.0))
        # Zona 9994: tarifas más bajas (atractiva para migración)
        rows_tar_tip.extend(generate_tarifas_tipologias(9994, "ZER", "Auto", franja, 2000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9994, "OffStreet", "Auto", franja, 2000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos_tipologias.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_tip)
    
    # oferta_tarifas_hexagonos.csv
    rows_tar_hex = []
    for franja in FRANJAS_TEST:
        rows_tar_hex.extend(generate_tarifas_hexagonos(9999, "Auto", franja, 5000.0))
        rows_tar_hex.extend(generate_tarifas_hexagonos(9994, "Auto", franja, 2000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_hex)
    
    # palanca_controles.csv
    rows_controles = []
    for franja in FRANJAS_TEST:
        rows_controles.extend(generate_controles(9999, "Auto", franja, 0.05, 700000.0))
        rows_controles.extend(generate_controles(9994, "Auto", franja, 0.05, 700000.0))
    write_csv(scenario_dir / "palanca_controles.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "prob_multa", "valor_multa"],
              rows_controles)
    
    # tiempos_parqueo.csv
    rows_tiempos = []
    for franja in FRANJAS_TEST:
        for tipologia in ["ZER", "OffStreet", "Unregulated"]:
            rows_tiempos.extend(generate_tiempos_parqueo(9999, tipologia, "Auto", franja, 120.0))
            rows_tiempos.extend(generate_tiempos_parqueo(9994, tipologia, "Auto", franja, 120.0))
    write_csv(scenario_dir / "tiempos_parqueo.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "valor"],
              rows_tiempos)
    
    # Output OD Matrix 5 Pie.csv (matriz OD entre zonas)
    rows_od = generate_od_matrix([9999], [9994], base_distance=400.0)
    # Agregar conexión bidireccional
    rows_od.extend(generate_od_matrix([9994], [9999], base_distance=400.0))
    write_csv(scenario_dir / "Output OD Matrix 5 Pie.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    # Output OD Matrix 5 Carro.csv (mismo formato)
    write_csv(scenario_dir / "Output OD Matrix 5 Carro.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    print("    [OK] Caso 1 completado")

print("[OK] Generadores de casos definidos (parcial)")

def generate_caso2_salida_sistema(scenario_dir: Path):
    """
    Caso 2: Agente llega a zona sin capacidad y sin vecinos válidos → salida del sistema
    - Zona 9998: sin capacidad, aislada (sin vecinos con capacidad)
    - Demanda: 1 agente Auto en zona 9998, franja 0800
    """
    print("  Generando Caso 2: Salida del sistema...")
    
    # oferta_zer_lote.csv
    rows_zer = []
    rows_zer.extend(generate_capacidades_zer_lote(9998, "ZER", "Auto", 0.0))
    rows_zer.extend(generate_capacidades_zer_lote(9998, "OffStreet", "Auto", 0.0))
    write_csv(scenario_dir / "oferta_zer_lote.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"],
              rows_zer)
    
    # oferta_via_nr.csv
    rows_via = []
    rows_via.extend(generate_capacidad_via_nr(9998, 0.0))  # Sin capacidad ilegal
    write_csv(scenario_dir / "oferta_via_nr.csv",
              ["id_hexagono", "vehiculos_equivalentes"],
              rows_via)
    
    # demanda_llegadas_con_perfil_conductual.csv
    rows_demanda = []
    rows_demanda.extend(generate_demanda_clusters(9998, "0800", 1, "CLUSTER_0", "Auto"))
    write_csv(scenario_dir / "demanda_llegadas_con_perfil_conductual.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "cluster_id", "cantidad"],
              rows_demanda)
    
    # oferta_tarifas_hexagonos_tipologias.csv
    rows_tar_tip = []
    for franja in FRANJAS_TEST:
        rows_tar_tip.extend(generate_tarifas_tipologias(9998, "ZER", "Auto", franja, 5000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9998, "OffStreet", "Auto", franja, 5000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos_tipologias.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_tip)
    
    # oferta_tarifas_hexagonos.csv
    rows_tar_hex = []
    for franja in FRANJAS_TEST:
        rows_tar_hex.extend(generate_tarifas_hexagonos(9998, "Auto", franja, 5000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_hex)
    
    # palanca_controles.csv
    rows_controles = []
    for franja in FRANJAS_TEST:
        rows_controles.extend(generate_controles(9998, "Auto", franja, 0.05, 700000.0))
    write_csv(scenario_dir / "palanca_controles.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "prob_multa", "valor_multa"],
              rows_controles)
    
    # tiempos_parqueo.csv
    rows_tiempos = []
    for franja in FRANJAS_TEST:
        for tipologia in ["ZER", "OffStreet", "Unregulated"]:
            rows_tiempos.extend(generate_tiempos_parqueo(9998, tipologia, "Auto", franja, 120.0))
    write_csv(scenario_dir / "tiempos_parqueo.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "valor"],
              rows_tiempos)
    
    # Output OD Matrix 5 Pie.csv (zona aislada, sin vecinos con capacidad)
    # Generar matriz OD mínima: zona 9998 conectada a zonas ficticias sin capacidad
    # Esto permite que el sistema inicialice, pero el agente no puede migrar porque
    # esas zonas no tienen capacidad (no están en oferta_zer_lote.csv ni oferta_via_nr.csv)
    zonas_vecinas_sin_capacidad = [9000, 9001]  # Zonas ficticias sin capacidad (no usadas en otros casos)
    rows_od = []
    # Conexiones desde 9998 hacia zonas vecinas (sin capacidad)
    for dest in zonas_vecinas_sin_capacidad:
        distance = 500.0  # Distancia base
        rows_od.append([9998, dest, 0, distance, 0, distance])
        # Conexión bidireccional
        rows_od.append([dest, 9998, 0, distance, 0, distance])
    write_csv(scenario_dir / "Output OD Matrix 5 Pie.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    write_csv(scenario_dir / "Output OD Matrix 5 Carro.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    print("    [OK] Caso 2 completado")

def generate_caso3_parqueo_directo(scenario_dir: Path):
    """
    Caso 3: Agente llega a zona con capacidad disponible → parqueo directo
    - Zona 9997: con capacidad suficiente
    - Demanda: 1-2 agentes Auto en zona 9997, franja 0800
    """
    print("  Generando Caso 3: Parqueo directo...")
    
    # oferta_zer_lote.csv
    rows_zer = []
    rows_zer.extend(generate_capacidades_zer_lote(9997, "ZER", "Auto", 10.0))
    rows_zer.extend(generate_capacidades_zer_lote(9997, "OffStreet", "Auto", 10.0))
    write_csv(scenario_dir / "oferta_zer_lote.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"],
              rows_zer)
    
    # oferta_via_nr.csv
    rows_via = []
    rows_via.extend(generate_capacidad_via_nr(9997, 50.0))  # Con capacidad ilegal
    write_csv(scenario_dir / "oferta_via_nr.csv",
              ["id_hexagono", "vehiculos_equivalentes"],
              rows_via)
    
    # demanda_llegadas_con_perfil_conductual.csv (demanda pequeña)
    rows_demanda = []
    rows_demanda.extend(generate_demanda_clusters(9997, "0800", 1, "CLUSTER_0", "Auto"))
    write_csv(scenario_dir / "demanda_llegadas_con_perfil_conductual.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "cluster_id", "cantidad"],
              rows_demanda)
    
    # oferta_tarifas_hexagonos_tipologias.csv
    rows_tar_tip = []
    for franja in FRANJAS_TEST:
        rows_tar_tip.extend(generate_tarifas_tipologias(9997, "ZER", "Auto", franja, 3000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9997, "OffStreet", "Auto", franja, 3000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos_tipologias.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_tip)
    
    # oferta_tarifas_hexagonos.csv
    rows_tar_hex = []
    for franja in FRANJAS_TEST:
        rows_tar_hex.extend(generate_tarifas_hexagonos(9997, "Auto", franja, 3000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_hex)
    
    # palanca_controles.csv
    rows_controles = []
    for franja in FRANJAS_TEST:
        rows_controles.extend(generate_controles(9997, "Auto", franja, 0.05, 700000.0))
    write_csv(scenario_dir / "palanca_controles.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "prob_multa", "valor_multa"],
              rows_controles)
    
    # tiempos_parqueo.csv
    rows_tiempos = []
    for franja in FRANJAS_TEST:
        for tipologia in ["ZER", "OffStreet", "Unregulated"]:
            rows_tiempos.extend(generate_tiempos_parqueo(9997, tipologia, "Auto", franja, 120.0))
    write_csv(scenario_dir / "tiempos_parqueo.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "valor"],
              rows_tiempos)
    
    # Output OD Matrix 5 Pie.csv
    # Matriz OD mínima: zona 9997 conectada a zonas ficticias sin capacidad (necesaria para inicialización)
    # Estas zonas no tienen capacidad definida, por lo que no afectan la lógica del caso
    zonas_ficticias = [9002, 9003]  # Zonas ficticias sin capacidad
    rows_od = []
    for dest in zonas_ficticias:
        distance = 500.0
        rows_od.append([9997, dest, 0, distance, 0, distance])
        rows_od.append([dest, 9997, 0, distance, 0, distance])
    write_csv(scenario_dir / "Output OD Matrix 5 Pie.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    write_csv(scenario_dir / "Output OD Matrix 5 Carro.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    print("    [OK] Caso 3 completado")

def generate_caso4_entrada_cola(scenario_dir: Path):
    """
    Caso 4: Agente llega a zona con capacidad parcial → entra en cola
    - Zona 9996: capacidad limitada (2 cupos)
    - Demanda: 5 agentes Auto en zona 9996, franja 0800
    """
    print("  Generando Caso 4: Entrada en cola...")
    
    # oferta_zer_lote.csv
    rows_zer = []
    rows_zer.extend(generate_capacidades_zer_lote(9996, "ZER", "Auto", 2.0))  # Solo 2 cupos
    rows_zer.extend(generate_capacidades_zer_lote(9996, "OffStreet", "Auto", 0.0))
    write_csv(scenario_dir / "oferta_zer_lote.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"],
              rows_zer)
    
    # oferta_via_nr.csv
    rows_via = []
    rows_via.extend(generate_capacidad_via_nr(9996, 0.0))  # Sin capacidad ilegal
    write_csv(scenario_dir / "oferta_via_nr.csv",
              ["id_hexagono", "vehiculos_equivalentes"],
              rows_via)
    
    # demanda_llegadas_con_perfil_conductual.csv (demanda mayor a capacidad)
    rows_demanda = []
    rows_demanda.extend(generate_demanda_clusters(9996, "0800", 3, "CLUSTER_0", "Auto"))
    rows_demanda.extend(generate_demanda_clusters(9996, "0800", 2, "CLUSTER_1", "Auto"))
    write_csv(scenario_dir / "demanda_llegadas_con_perfil_conductual.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "cluster_id", "cantidad"],
              rows_demanda)
    
    # oferta_tarifas_hexagonos_tipologias.csv
    rows_tar_tip = []
    for franja in FRANJAS_TEST:
        rows_tar_tip.extend(generate_tarifas_tipologias(9996, "ZER", "Auto", franja, 4000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9996, "OffStreet", "Auto", franja, 4000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos_tipologias.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_tip)
    
    # oferta_tarifas_hexagonos.csv
    rows_tar_hex = []
    for franja in FRANJAS_TEST:
        rows_tar_hex.extend(generate_tarifas_hexagonos(9996, "Auto", franja, 4000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_hex)
    
    # palanca_controles.csv
    rows_controles = []
    for franja in FRANJAS_TEST:
        rows_controles.extend(generate_controles(9996, "Auto", franja, 0.05, 700000.0))
    write_csv(scenario_dir / "palanca_controles.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "prob_multa", "valor_multa"],
              rows_controles)
    
    # tiempos_parqueo.csv
    rows_tiempos = []
    for franja in FRANJAS_TEST:
        for tipologia in ["ZER", "OffStreet", "Unregulated"]:
            rows_tiempos.extend(generate_tiempos_parqueo(9996, tipologia, "Auto", franja, 120.0))
    write_csv(scenario_dir / "tiempos_parqueo.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "valor"],
              rows_tiempos)
    
    # Output OD Matrix 5 Pie.csv
    # Matriz OD mínima: zona 9996 conectada a zonas ficticias sin capacidad (necesaria para inicialización)
    zonas_ficticias = [9004, 9005]  # Zonas ficticias sin capacidad
    rows_od = []
    for dest in zonas_ficticias:
        distance = 500.0
        rows_od.append([9996, dest, 0, distance, 0, distance])
        rows_od.append([dest, 9996, 0, distance, 0, distance])
    write_csv(scenario_dir / "Output OD Matrix 5 Pie.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    write_csv(scenario_dir / "Output OD Matrix 5 Carro.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    print("    [OK] Caso 4 completado")

print("[OK] Casos 2-4 agregados")

def generate_caso5_migracion_desde_cola(scenario_dir: Path):
    """
    Caso 5: Agente en cola re-evalúa y migra (Fase 2)
    - Zona 9995: sin cupos, tarifas altas
    - Zona 9994: vecina con cupos, tarifas bajas
    - Demanda: 1 agente Auto en zona 9995, franja 0800
    """
    print("  Generando Caso 5: Migración desde cola...")
    
    # oferta_zer_lote.csv
    rows_zer = []
    rows_zer.extend(generate_capacidades_zer_lote(9995, "ZER", "Auto", 0.0))
    rows_zer.extend(generate_capacidades_zer_lote(9995, "OffStreet", "Auto", 0.0))
    rows_zer.extend(generate_capacidades_zer_lote(9994, "ZER", "Auto", 10.0))
    rows_zer.extend(generate_capacidades_zer_lote(9994, "OffStreet", "Auto", 10.0))
    write_csv(scenario_dir / "oferta_zer_lote.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"],
              rows_zer)
    
    # oferta_via_nr.csv
    rows_via = []
    rows_via.extend(generate_capacidad_via_nr(9995, 0.0))
    rows_via.extend(generate_capacidad_via_nr(9994, 20.0))
    write_csv(scenario_dir / "oferta_via_nr.csv",
              ["id_hexagono", "vehiculos_equivalentes"],
              rows_via)
    
    # demanda_llegadas_con_perfil_conductual.csv
    rows_demanda = []
    rows_demanda.extend(generate_demanda_clusters(9995, "0800", 1, "CLUSTER_0", "Auto"))
    write_csv(scenario_dir / "demanda_llegadas_con_perfil_conductual.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "cluster_id", "cantidad"],
              rows_demanda)
    
    # oferta_tarifas_hexagonos_tipologias.csv (9995 alta, 9994 baja)
    rows_tar_tip = []
    for franja in FRANJAS_TEST:
        rows_tar_tip.extend(generate_tarifas_tipologias(9995, "ZER", "Auto", franja, 8000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9995, "OffStreet", "Auto", franja, 8000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9994, "ZER", "Auto", franja, 2000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9994, "OffStreet", "Auto", franja, 2000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos_tipologias.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_tip)
    
    # oferta_tarifas_hexagonos.csv
    rows_tar_hex = []
    for franja in FRANJAS_TEST:
        rows_tar_hex.extend(generate_tarifas_hexagonos(9995, "Auto", franja, 8000.0))
        rows_tar_hex.extend(generate_tarifas_hexagonos(9994, "Auto", franja, 2000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_hex)
    
    # palanca_controles.csv
    rows_controles = []
    for franja in FRANJAS_TEST:
        rows_controles.extend(generate_controles(9995, "Auto", franja, 0.05, 700000.0))
        rows_controles.extend(generate_controles(9994, "Auto", franja, 0.05, 700000.0))
    write_csv(scenario_dir / "palanca_controles.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "prob_multa", "valor_multa"],
              rows_controles)
    
    # tiempos_parqueo.csv
    rows_tiempos = []
    for franja in FRANJAS_TEST:
        for tipologia in ["ZER", "OffStreet", "Unregulated"]:
            rows_tiempos.extend(generate_tiempos_parqueo(9995, tipologia, "Auto", franja, 120.0))
            rows_tiempos.extend(generate_tiempos_parqueo(9994, tipologia, "Auto", franja, 120.0))
    write_csv(scenario_dir / "tiempos_parqueo.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "valor"],
              rows_tiempos)
    
    # Output OD Matrix 5 Pie.csv
    rows_od = generate_od_matrix([9995], [9994], base_distance=400.0)
    rows_od.extend(generate_od_matrix([9994], [9995], base_distance=400.0))
    write_csv(scenario_dir / "Output OD Matrix 5 Pie.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    write_csv(scenario_dir / "Output OD Matrix 5 Carro.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    print("    [OK] Caso 5 completado")

def generate_caso6_cambio_ilegal(scenario_dir: Path):
    """
    Caso 6: Agente en cola re-evalúa y cambia a ilegal (Fase 3 Etapa 1)
    - Zona 9993: sin cupos legales, con capacidad ilegal
    - Control bajo y multa baja
    - Tarifas muy altas (hipotéticas)
    """
    print("  Generando Caso 6: Cambio a ilegal...")
    
    # oferta_zer_lote.csv
    rows_zer = []
    rows_zer.extend(generate_capacidades_zer_lote(9993, "ZER", "Auto", 0.0))
    rows_zer.extend(generate_capacidades_zer_lote(9993, "OffStreet", "Auto", 0.0))
    write_csv(scenario_dir / "oferta_zer_lote.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"],
              rows_zer)
    
    # oferta_via_nr.csv (con capacidad ilegal)
    rows_via = []
    rows_via.extend(generate_capacidad_via_nr(9993, 20.0))
    write_csv(scenario_dir / "oferta_via_nr.csv",
              ["id_hexagono", "vehiculos_equivalentes"],
              rows_via)
    
    # demanda_llegadas_con_perfil_conductual.csv
    rows_demanda = []
    rows_demanda.extend(generate_demanda_clusters(9993, "0800", 1, "CLUSTER_0", "Auto"))
    write_csv(scenario_dir / "demanda_llegadas_con_perfil_conductual.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "cluster_id", "cantidad"],
              rows_demanda)
    
    # oferta_tarifas_hexagonos_tipologias.csv (tarifas muy altas)
    rows_tar_tip = []
    for franja in FRANJAS_TEST:
        rows_tar_tip.extend(generate_tarifas_tipologias(9993, "ZER", "Auto", franja, 10000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9993, "OffStreet", "Auto", franja, 10000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos_tipologias.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_tip)
    
    # oferta_tarifas_hexagonos.csv
    rows_tar_hex = []
    for franja in FRANJAS_TEST:
        rows_tar_hex.extend(generate_tarifas_hexagonos(9993, "Auto", franja, 10000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_hex)
    
    # palanca_controles.csv (control bajo y multa baja)
    rows_controles = []
    for franja in FRANJAS_TEST:
        rows_controles.extend(generate_controles(9993, "Auto", franja, 0.01, 5000.0))
    write_csv(scenario_dir / "palanca_controles.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "prob_multa", "valor_multa"],
              rows_controles)
    
    # tiempos_parqueo.csv
    rows_tiempos = []
    for franja in FRANJAS_TEST:
        for tipologia in ["ZER", "OffStreet", "Unregulated"]:
            rows_tiempos.extend(generate_tiempos_parqueo(9993, tipologia, "Auto", franja, 120.0))
    write_csv(scenario_dir / "tiempos_parqueo.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "valor"],
              rows_tiempos)
    
    # Output OD Matrix 5 Pie.csv
    # Matriz OD mínima: zona 9993 conectada a zonas ficticias sin capacidad (necesaria para inicialización)
    zonas_ficticias = [9006, 9007]  # Zonas ficticias sin capacidad
    rows_od = []
    for dest in zonas_ficticias:
        distance = 500.0
        rows_od.append([9993, dest, 0, distance, 0, distance])
        rows_od.append([dest, 9993, 0, distance, 0, distance])
    write_csv(scenario_dir / "Output OD Matrix 5 Pie.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    write_csv(scenario_dir / "Output OD Matrix 5 Carro.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    print("    [OK] Caso 6 completado")

def generate_caso7_cambio_tipologia(scenario_dir: Path):
    """
    Caso 7: Agente en cola re-evalúa y cambia de tipología legal (Fase 3 Etapa 2)
    - Zona 9992: con cupos en ambas tipologías, diferentes tarifas
    - ZER caro, OffStreet barato
    """
    print("  Generando Caso 7: Cambio de tipología...")
    
    # oferta_zer_lote.csv
    rows_zer = []
    rows_zer.extend(generate_capacidades_zer_lote(9992, "ZER", "Auto", 5.0))
    rows_zer.extend(generate_capacidades_zer_lote(9992, "OffStreet", "Auto", 5.0))
    write_csv(scenario_dir / "oferta_zer_lote.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"],
              rows_zer)
    
    # oferta_via_nr.csv
    rows_via = []
    rows_via.extend(generate_capacidad_via_nr(9992, 10.0))
    write_csv(scenario_dir / "oferta_via_nr.csv",
              ["id_hexagono", "vehiculos_equivalentes"],
              rows_via)
    
    # demanda_llegadas_con_perfil_conductual.csv
    rows_demanda = []
    rows_demanda.extend(generate_demanda_clusters(9992, "0800", 1, "CLUSTER_0", "Auto"))
    write_csv(scenario_dir / "demanda_llegadas_con_perfil_conductual.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "cluster_id", "cantidad"],
              rows_demanda)
    
    # oferta_tarifas_hexagonos_tipologias.csv (ZER caro, OffStreet barato)
    rows_tar_tip = []
    for franja in FRANJAS_TEST:
        rows_tar_tip.extend(generate_tarifas_tipologias(9992, "ZER", "Auto", franja, 8000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9992, "OffStreet", "Auto", franja, 2000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos_tipologias.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_tip)
    
    # oferta_tarifas_hexagonos.csv
    rows_tar_hex = []
    for franja in FRANJAS_TEST:
        rows_tar_hex.extend(generate_tarifas_hexagonos(9992, "Auto", franja, 5000.0))  # Promedio
    write_csv(scenario_dir / "oferta_tarifas_hexagonos.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_hex)
    
    # palanca_controles.csv
    rows_controles = []
    for franja in FRANJAS_TEST:
        rows_controles.extend(generate_controles(9992, "Auto", franja, 0.05, 700000.0))
    write_csv(scenario_dir / "palanca_controles.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "prob_multa", "valor_multa"],
              rows_controles)
    
    # tiempos_parqueo.csv
    rows_tiempos = []
    for franja in FRANJAS_TEST:
        for tipologia in ["ZER", "OffStreet", "Unregulated"]:
            rows_tiempos.extend(generate_tiempos_parqueo(9992, tipologia, "Auto", franja, 120.0))
    write_csv(scenario_dir / "tiempos_parqueo.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "valor"],
              rows_tiempos)
    
    # Output OD Matrix 5 Pie.csv
    # Matriz OD mínima: zona 9992 conectada a zonas ficticias sin capacidad (necesaria para inicialización)
    zonas_ficticias = [9008, 9009]  # Zonas ficticias sin capacidad
    rows_od = []
    for dest in zonas_ficticias:
        distance = 500.0
        rows_od.append([9992, dest, 0, distance, 0, distance])
        rows_od.append([dest, 9992, 0, distance, 0, distance])
    write_csv(scenario_dir / "Output OD Matrix 5 Pie.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    write_csv(scenario_dir / "Output OD Matrix 5 Carro.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    print("    [OK] Caso 7 completado")

print("[OK] Casos 5-7 agregados")

def generate_caso8_zona_saturada(scenario_dir: Path):
    """
    Caso 8: Zona completamente saturada (ocupación 100%)
    - Zona 9991: capacidad muy pequeña (1 cupo)
    - Demanda: 1 agente en 0800 (satura), 1 agente en 0805 (entra en cola)
    """
    print("  Generando Caso 8: Zona saturada...")
    
    # oferta_zer_lote.csv
    rows_zer = []
    rows_zer.extend(generate_capacidades_zer_lote(9991, "ZER", "Auto", 1.0))  # Solo 1 cupo
    rows_zer.extend(generate_capacidades_zer_lote(9991, "OffStreet", "Auto", 0.0))
    write_csv(scenario_dir / "oferta_zer_lote.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"],
              rows_zer)
    
    # oferta_via_nr.csv
    rows_via = []
    rows_via.extend(generate_capacidad_via_nr(9991, 0.0))
    write_csv(scenario_dir / "oferta_via_nr.csv",
              ["id_hexagono", "vehiculos_equivalentes"],
              rows_via)
    
    # demanda_llegadas_con_perfil_conductual.csv
    rows_demanda = []
    rows_demanda.extend(generate_demanda_clusters(9991, "0800", 1, "CLUSTER_0", "Auto"))
    rows_demanda.extend(generate_demanda_clusters(9991, "0805", 1, "CLUSTER_1", "Auto"))
    write_csv(scenario_dir / "demanda_llegadas_con_perfil_conductual.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "cluster_id", "cantidad"],
              rows_demanda)
    
    # oferta_tarifas_hexagonos_tipologias.csv
    rows_tar_tip = []
    for franja in FRANJAS_TEST:
        rows_tar_tip.extend(generate_tarifas_tipologias(9991, "ZER", "Auto", franja, 4000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9991, "OffStreet", "Auto", franja, 4000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos_tipologias.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_tip)
    
    # oferta_tarifas_hexagonos.csv
    rows_tar_hex = []
    for franja in FRANJAS_TEST:
        rows_tar_hex.extend(generate_tarifas_hexagonos(9991, "Auto", franja, 4000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_hex)
    
    # palanca_controles.csv
    rows_controles = []
    for franja in FRANJAS_TEST:
        rows_controles.extend(generate_controles(9991, "Auto", franja, 0.05, 700000.0))
    write_csv(scenario_dir / "palanca_controles.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "prob_multa", "valor_multa"],
              rows_controles)
    
    # tiempos_parqueo.csv
    rows_tiempos = []
    for franja in FRANJAS_TEST:
        for tipologia in ["ZER", "OffStreet", "Unregulated"]:
            rows_tiempos.extend(generate_tiempos_parqueo(9991, tipologia, "Auto", franja, 120.0))
    write_csv(scenario_dir / "tiempos_parqueo.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "valor"],
              rows_tiempos)
    
    # Output OD Matrix 5 Pie.csv
    # Matriz OD mínima: zona 9991 conectada a zonas ficticias sin capacidad (necesaria para inicialización)
    zonas_ficticias = [9010, 9011]  # Zonas ficticias sin capacidad
    rows_od = []
    for dest in zonas_ficticias:
        distance = 500.0
        rows_od.append([9991, dest, 0, distance, 0, distance])
        rows_od.append([dest, 9991, 0, distance, 0, distance])
    write_csv(scenario_dir / "Output OD Matrix 5 Pie.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    write_csv(scenario_dir / "Output OD Matrix 5 Carro.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    print("    [OK] Caso 8 completado")

def generate_caso9_solo_ilegal(scenario_dir: Path):
    """
    Caso 9: Zona con solo capacidad ilegal disponible
    - Zona 9990: sin cupos legales, con capacidad ilegal
    """
    print("  Generando Caso 9: Solo capacidad ilegal...")
    
    # oferta_zer_lote.csv
    rows_zer = []
    rows_zer.extend(generate_capacidades_zer_lote(9990, "ZER", "Auto", 0.0))
    rows_zer.extend(generate_capacidades_zer_lote(9990, "OffStreet", "Auto", 0.0))
    write_csv(scenario_dir / "oferta_zer_lote.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"],
              rows_zer)
    
    # oferta_via_nr.csv (con capacidad ilegal)
    rows_via = []
    rows_via.extend(generate_capacidad_via_nr(9990, 15.0))
    write_csv(scenario_dir / "oferta_via_nr.csv",
              ["id_hexagono", "vehiculos_equivalentes"],
              rows_via)
    
    # demanda_llegadas_con_perfil_conductual.csv
    rows_demanda = []
    rows_demanda.extend(generate_demanda_clusters(9990, "0800", 1, "CLUSTER_0", "Auto"))
    write_csv(scenario_dir / "demanda_llegadas_con_perfil_conductual.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "cluster_id", "cantidad"],
              rows_demanda)
    
    # oferta_tarifas_hexagonos_tipologias.csv
    rows_tar_tip = []
    for franja in FRANJAS_TEST:
        rows_tar_tip.extend(generate_tarifas_tipologias(9990, "ZER", "Auto", franja, 5000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9990, "OffStreet", "Auto", franja, 5000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos_tipologias.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_tip)
    
    # oferta_tarifas_hexagonos.csv
    rows_tar_hex = []
    for franja in FRANJAS_TEST:
        rows_tar_hex.extend(generate_tarifas_hexagonos(9990, "Auto", franja, 5000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_hex)
    
    # palanca_controles.csv
    rows_controles = []
    for franja in FRANJAS_TEST:
        rows_controles.extend(generate_controles(9990, "Auto", franja, 0.05, 700000.0))
    write_csv(scenario_dir / "palanca_controles.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "prob_multa", "valor_multa"],
              rows_controles)
    
    # tiempos_parqueo.csv
    rows_tiempos = []
    for franja in FRANJAS_TEST:
        for tipologia in ["ZER", "OffStreet", "Unregulated"]:
            rows_tiempos.extend(generate_tiempos_parqueo(9990, tipologia, "Auto", franja, 120.0))
    write_csv(scenario_dir / "tiempos_parqueo.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "valor"],
              rows_tiempos)
    
    # Output OD Matrix 5 Pie.csv
    # Matriz OD mínima: zona 9990 conectada a zonas ficticias sin capacidad (necesaria para inicialización)
    zonas_ficticias = [9012, 9013]  # Zonas ficticias sin capacidad
    rows_od = []
    for dest in zonas_ficticias:
        distance = 500.0
        rows_od.append([9990, dest, 0, distance, 0, distance])
        rows_od.append([dest, 9990, 0, distance, 0, distance])
    write_csv(scenario_dir / "Output OD Matrix 5 Pie.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    write_csv(scenario_dir / "Output OD Matrix 5 Carro.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    print("    [OK] Caso 9 completado")

def generate_caso10_solo_una_tipologia(scenario_dir: Path):
    """
    Caso 10: Zona con solo una tipología legal (ZER o OffStreet)
    - Zona 9989: solo con ZER (sin OffStreet)
    """
    print("  Generando Caso 10: Solo una tipología...")
    
    # oferta_zer_lote.csv
    rows_zer = []
    rows_zer.extend(generate_capacidades_zer_lote(9989, "ZER", "Auto", 5.0))
    rows_zer.extend(generate_capacidades_zer_lote(9989, "OffStreet", "Auto", 0.0))  # Sin OffStreet
    write_csv(scenario_dir / "oferta_zer_lote.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"],
              rows_zer)
    
    # oferta_via_nr.csv
    rows_via = []
    rows_via.extend(generate_capacidad_via_nr(9989, 10.0))
    write_csv(scenario_dir / "oferta_via_nr.csv",
              ["id_hexagono", "vehiculos_equivalentes"],
              rows_via)
    
    # demanda_llegadas_con_perfil_conductual.csv
    rows_demanda = []
    rows_demanda.extend(generate_demanda_clusters(9989, "0800", 1, "CLUSTER_0", "Auto"))
    write_csv(scenario_dir / "demanda_llegadas_con_perfil_conductual.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "cluster_id", "cantidad"],
              rows_demanda)
    
    # oferta_tarifas_hexagonos_tipologias.csv
    rows_tar_tip = []
    for franja in FRANJAS_TEST:
        rows_tar_tip.extend(generate_tarifas_tipologias(9989, "ZER", "Auto", franja, 4000.0))
        rows_tar_tip.extend(generate_tarifas_tipologias(9989, "OffStreet", "Auto", franja, 4000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos_tipologias.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_tip)
    
    # oferta_tarifas_hexagonos.csv
    rows_tar_hex = []
    for franja in FRANJAS_TEST:
        rows_tar_hex.extend(generate_tarifas_hexagonos(9989, "Auto", franja, 4000.0))
    write_csv(scenario_dir / "oferta_tarifas_hexagonos.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "tarifa_hr"],
              rows_tar_hex)
    
    # palanca_controles.csv
    rows_controles = []
    for franja in FRANJAS_TEST:
        rows_controles.extend(generate_controles(9989, "Auto", franja, 0.05, 700000.0))
    write_csv(scenario_dir / "palanca_controles.csv",
              ["id_hexagono", "tipo_vehiculo", "franja", "prob_multa", "valor_multa"],
              rows_controles)
    
    # tiempos_parqueo.csv
    rows_tiempos = []
    for franja in FRANJAS_TEST:
        for tipologia in ["ZER", "OffStreet", "Unregulated"]:
            rows_tiempos.extend(generate_tiempos_parqueo(9989, tipologia, "Auto", franja, 120.0))
    write_csv(scenario_dir / "tiempos_parqueo.csv",
              ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "valor"],
              rows_tiempos)
    
    # Output OD Matrix 5 Pie.csv
    # Matriz OD mínima: zona 9989 conectada a zonas ficticias sin capacidad (necesaria para inicialización)
    zonas_ficticias = [9014, 9015]  # Zonas ficticias sin capacidad
    rows_od = []
    for dest in zonas_ficticias:
        distance = 500.0
        rows_od.append([9989, dest, 0, distance, 0, distance])
        rows_od.append([dest, 9989, 0, distance, 0, distance])
    write_csv(scenario_dir / "Output OD Matrix 5 Pie.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    write_csv(scenario_dir / "Output OD Matrix 5 Carro.csv",
              ["origin_id", "destination_id", "entry_cost", "network_cost", "exit_cost", "total_cost"],
              rows_od)
    
    print("    [OK] Caso 10 completado")

print("[OK] Casos 8-10 agregados")

# ============================================================================
# FUNCIÓN PRINCIPAL
# ============================================================================

def main():
    """Genera todos los escenarios de prueba"""
    print("\n" + "="*70)
    print("GENERADOR DE ESCENARIOS DE PRUEBA")
    print("="*70 + "\n")
    
    # Crear directorio base
    ensure_dir(BASE_DIR)
    ensure_dir(SCENARIOS_DIR)
    
    # Mapeo de casos
    casos = {
        "caso1_migracion_inmediata": generate_caso1_migracion_inmediata,
        "caso2_salida_sistema": generate_caso2_salida_sistema,
        "caso3_parqueo_directo": generate_caso3_parqueo_directo,
        "caso4_entrada_cola": generate_caso4_entrada_cola,
        "caso5_migracion_desde_cola": generate_caso5_migracion_desde_cola,
        "caso6_cambio_ilegal": generate_caso6_cambio_ilegal,
        "caso7_cambio_tipologia": generate_caso7_cambio_tipologia,
        "caso8_zona_saturada": generate_caso8_zona_saturada,
        "caso9_solo_ilegal": generate_caso9_solo_ilegal,
        "caso10_solo_una_tipologia": generate_caso10_solo_una_tipologia,
    }
    
    print(f"Generando {len(casos)} escenarios de prueba...\n")
    
    for nombre_caso, generador in casos.items():
        scenario_dir = SCENARIOS_DIR / nombre_caso
        ensure_dir(scenario_dir)
        print(f"[{nombre_caso}]")
        try:
            generador(scenario_dir)
            print(f"  [OK] Directorio: {scenario_dir.absolute()}\n")
        except Exception as e:
            print(f"  [ERROR] ERROR: {e}\n")
            import traceback
            traceback.print_exc()
    
    print("="*70)
    print("GENERACIÓN COMPLETADA")
    print("="*70)
    print(f"\nEscenarios generados en: {SCENARIOS_DIR.absolute()}")
    print("\nPara usar un escenario:")
    print("  1. Copia los archivos del directorio del caso a src/")
    print("  2. Ejecuta la simulación")
    print("  3. Restaura los archivos originales cuando termines\n")

if __name__ == "__main__":
    main()

