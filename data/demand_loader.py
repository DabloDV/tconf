"""
Carga y preprocesamiento de demanda con perfiles conductuales.

Este módulo:
1. Preprocesa demanda_llegadas.csv y proporciones_conductuales.csv
2. Asigna cluster_id a cada agente según proporciones
3. Genera demanda_llegadas_con_perfil_conductual.csv
4. Carga la demanda procesada para uso en simulación
"""

import csv
import random
import pandas as pd
from typing import Dict, List, Tuple, Optional
from pathlib import Path
from log.simple_logger import log_load, log_process, log_warn


# ============================================================================
# NORMALIZACIÓN DE TIPOS DE VEHÍCULOS
# ============================================================================

VEHICLE_TYPE_MAPPING = {
    "Moto": "Moto",
    "moto": "Moto",
    "Auto": "Auto",
    "auto": "Auto",
    "Bus": "Bus",
    "Buses": "Bus",
    "bus": "Bus",
    "buses": "Bus",
    "Truck": "Truck",
    "Camion": "Truck",
    "Camiones": "Truck",
    "camion": "Truck",
    "camiones": "Truck",
    "truck": "Truck",
}


def normalize_vehicle_type(tipo: str) -> str:
    """Normaliza tipo de vehículo a formato estándar."""
    return VEHICLE_TYPE_MAPPING.get(tipo, tipo)


def hhmm_to_minutes(hhmm: str) -> int:
    """
    Convierte formato 'HH:MM' a minutos desde medianoche.
    
    Args:
        hhmm: String en formato "HH:MM" o "H:MM"
    
    Returns:
        Minutos desde medianoche
    """
    h, m = map(int, hhmm.split(':'))
    return h * 60 + m


def minutes_to_hhmm(minutes: int) -> str:
    """
    Convierte minutos desde medianoche a formato 'HH:MM'.
    
    Args:
        minutes: Minutos desde medianoche
    
    Returns:
        String en formato "HH:MM"
    """
    h = (minutes // 60) % 24
    m = minutes % 60
    return f"{h:02d}:{m:02d}"


# ============================================================================
# CLASE: DemandPreprocessor
# ============================================================================

class DemandPreprocessor:
    """
    Preprocesa demanda y asigna perfiles conductuales.
    
    Estrategia:
    1. Lee demanda_llegadas.csv y agrega cantidades por (id_hexagono, franja, tipo_vehiculo)
    2. Lee proporciones_conductuales.csv
    3. Para cada (id_hexagono, tipo_vehiculo, franja, cantidad):
       - Genera lista de cluster_ids según proporciones
       - Asigna en orden a cada agente
    4. Expande filas: cada fila con cantidad N se convierte en N filas
    5. Genera demanda_llegadas_con_perfil_conductual.csv
    """
    
    def __init__(self,
                 demand_path: str,
                 proportions_path: str,
                 output_path: str,
                 random_seed: Optional[int] = None):
        """
        Inicializa el preprocesador.
        
        Args:
            demand_path: Ruta a demanda_llegadas.csv
            proportions_path: Ruta a proporciones_conductuales.csv
            output_path: Ruta de salida para demanda procesada
            random_seed: Semilla para reproducibilidad
        """
        self.demand_path = Path(demand_path)
        self.proportions_path = Path(proportions_path)
        self.output_path = Path(output_path)
        self.rng = random.Random(random_seed) if random_seed else random
    
    def load_proportions(self) -> Dict[Tuple[str, str], Dict[str, float]]:
        """
        Carga proporciones_conductuales.csv.
        
        Returns:
            {(id_hexagono, tipo_vehiculo): {cluster_id: proporcion}}
        """
        proportions: Dict[Tuple[str, str], Dict[str, float]] = {}
        
        with open(self.proportions_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter=',')  # Explícito: usar coma
            for row in reader:
                hex_id = str(row['id_hexagono']).strip()
                veh_type = normalize_vehicle_type(row['tipo_vehiculo'].strip())
                cluster_id = row['cluster_id'].strip()
                proporcion = float(row['proporcion'].strip())
                # Nota: columna 'zona' existe pero no se usa
                
                key = (hex_id, veh_type)
                if key not in proportions:
                    proportions[key] = {}
                proportions[key][cluster_id] = proporcion
        
        # Validar que proporciones sumen ~1.0
        for key, props in proportions.items():
            total = sum(props.values())
            if abs(total - 1.0) > 0.01:
                log_warn(f"Proporciones para {key} suman {total:.4f} (esperado ~1.0)", None)
        
        return proportions
    
    def aggregate_demand(self) -> pd.DataFrame:
        """
        Lee y agrega demanda_llegadas.csv.
        
        Returns:
            DataFrame con columnas: id_hexagono, franja, tipo_vehiculo, cantidad
        """
        rows = []
        
        with open(self.demand_path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.DictReader(f, delimiter=';')
            for row in reader:
                # Buscar id_hexagono (con fallback para mayúsculas)
                hex_id = str(row.get('id_hexagono', row.get('Id_hexagono', ''))).strip()
                franja = row.get('franja', '').strip()
                veh_type = normalize_vehicle_type(row.get('tipo_vehiculo', '').strip())
                cantidad = int(float(row.get('cantidad', '0').strip() or '0'))
                
                if not hex_id or not franja or cantidad <= 0:
                    continue
                
                rows.append({
                    'id_hexagono': hex_id,
                    'franja': franja,
                    'tipo_vehiculo': veh_type,
                    'cantidad': cantidad
                })
        
        df = pd.DataFrame(rows)
        
        # Agregar cantidades duplicadas
        df_agg = df.groupby(['id_hexagono', 'franja', 'tipo_vehiculo'], as_index=False)['cantidad'].sum()
        
        return df_agg
    
    def assign_clusters(self,
                       demand_df: pd.DataFrame,
                       proportions: Dict[Tuple[str, str], Dict[str, float]]) -> pd.DataFrame:
        """
        Asigna cluster_id a cada agente según proporciones.
        
        Args:
            demand_df: DataFrame con demanda agregada
            proportions: Diccionario de proporciones
        
        Returns:
            DataFrame expandido con una fila por agente y su cluster_id
        """
        expanded_rows = []
        
        for _, row in demand_df.iterrows():
            hex_id = str(row['id_hexagono'])
            franja = row['franja']
            veh_type = row['tipo_vehiculo']
            cantidad = int(row['cantidad'])
            
            # Obtener proporciones para este (hex_id, veh_type)
            key = (hex_id, veh_type)
            props = proportions.get(key, {})
            
            if not props:
                log_warn(f"No hay proporciones para {key}, usando distribución uniforme", None)
                # Fallback: distribución uniforme entre clusters disponibles
                clusters = list(proportions.get((hex_id, "Auto"), {}).keys()) or \
                          list(proportions.get((hex_id, "Moto"), {}).keys()) or \
                          ["CLUSTER_0", "CLUSTER_1", "CLUSTER_2", "CLUSTER_3"]
                props = {c: 1.0 / len(clusters) for c in clusters}
            
            # Generar lista de cluster_ids según proporciones
            cluster_list = []
            for cluster_id, prop in props.items():
                count = int(round(cantidad * prop))
                cluster_list.extend([cluster_id] * count)
            
            # Ajustar si hay diferencia por redondeo
            while len(cluster_list) < cantidad:
                cluster_list.append(self.rng.choice(list(props.keys())))
            while len(cluster_list) > cantidad:
                cluster_list.pop()
            
            # Mezclar para evitar sesgos
            self.rng.shuffle(cluster_list)
            
            # Expandir: una fila por agente
            for cluster_id in cluster_list:
                expanded_rows.append({
                    'id_hexagono': hex_id,
                    'franja': franja,
                    'tipo_vehiculo': veh_type,
                    'cluster_id': cluster_id,
                    'cantidad': 1  # Ahora cada fila es un agente
                })
        
        return pd.DataFrame(expanded_rows)
    
    def process(self) -> pd.DataFrame:
        """
        Pipeline completo de preprocesamiento.
        
        Returns:
            DataFrame con demanda procesada y cluster_id asignado
        """
        print("Cargando proporciones conductuales...")
        proportions = self.load_proportions()
        
        print("Cargando y agregando demanda...")
        demand_df = self.aggregate_demand()
        
        print(f"Total de agentes antes de asignar clusters: {demand_df['cantidad'].sum()}")
        
        print("Asignando clusters a agentes...")
        result_df = self.assign_clusters(demand_df, proportions)
        
        print(f"Total de agentes después de asignar clusters: {len(result_df)}")
        print(f"Hexágonos únicos: {result_df['id_hexagono'].nunique()}")
        print(f"Franjas únicas: {result_df['franja'].nunique()}")
        
        # Guardar resultado
        result_df.to_csv(
            self.output_path,
            sep=';',
            index=False,
            encoding='utf-8'
        )
        print(f"Archivo guardado: {self.output_path}")
        
        return result_df


# ============================================================================
# CLASE: DemandLoader
# ============================================================================

class DemandLoader:
    """
    Carga demanda procesada con perfiles conductuales.
    
    Proporciona acceso eficiente a la demanda por tick y por zona.
    """
    
    def __init__(self, demand_path: str):
        """
        Inicializa el cargador.
        
        Args:
            demand_path: Ruta a demanda_llegadas_con_perfil_conductual.csv
        """
        self.demand_path = Path(demand_path)
        self._cache: Optional[pd.DataFrame] = None
        self._schedule_cache: Optional[Dict[int, Dict[Tuple[str, str, str], int]]] = None
    
    def load(self) -> pd.DataFrame:
        """
        Carga el CSV de demanda procesada.
        
        Returns:
            DataFrame con columnas: id_hexagono, franja, tipo_vehiculo, cluster_id, cantidad
        """
        if self._cache is not None:
            return self._cache
        
        log_load(f"Cargando demanda desde {self.demand_path}...", None)
        df = pd.read_csv(self.demand_path, sep=';', encoding='utf-8')
        
        # Validar estructura
        required_cols = ['id_hexagono', 'franja', 'tipo_vehiculo', 'cluster_id', 'cantidad']
        missing = [c for c in required_cols if c not in df.columns]
        if missing:
            raise ValueError(f"Faltan columnas en demanda: {missing}")
        
        # Normalizar tipos
        df['tipo_vehiculo'] = df['tipo_vehiculo'].apply(normalize_vehicle_type)
        df['id_hexagono'] = df['id_hexagono'].astype(str)
        
        self._cache = df
        log_load(f"Demanda cargada: {len(df)} agentes", None)
        
        return df
    
    def get_demand_by_tick(self, tick_minutes: int) -> Dict[Tuple[str, str, str], int]:
        """
        Obtiene demanda para un tick específico.
        
        Args:
            tick_minutes: Minuto del tick (desde medianoche)
        
        Returns:
            {(id_hexagono, tipo_vehiculo, cluster_id): cantidad}
        """
        df = self.load()
        
        # Convertir tick a franja
        franja = minutes_to_hhmm(tick_minutes)
        
        # Filtrar por franja
        tick_df = df[df['franja'] == franja].copy()
        
        # Agregar por (id_hexagono, tipo_vehiculo, cluster_id)
        result = {}
        for _, row in tick_df.iterrows():
            key = (
                str(row['id_hexagono']),
                str(row['tipo_vehiculo']),
                str(row['cluster_id'])
            )
            result[key] = result.get(key, 0) + int(row['cantidad'])
        
        return result
    
    def get_demand_schedule(self) -> Dict[int, Dict[Tuple[str, str, str], int]]:
        """
        Obtiene calendario completo de demanda.
        
        Returns:
            {tick_minutes: {(id_hexagono, tipo_vehiculo, cluster_id): cantidad}}
        """
        if self._schedule_cache is not None:
            return self._schedule_cache
        
        df = self.load()
        
        schedule = {}
        for _, row in df.iterrows():
            tick_min = hhmm_to_minutes(row['franja'])
            key = (
                str(row['id_hexagono']),
                str(row['tipo_vehiculo']),
                str(row['cluster_id'])
            )
            
            if tick_min not in schedule:
                schedule[tick_min] = {}
            
            schedule[tick_min][key] = schedule[tick_min].get(key, 0) + int(row['cantidad'])
        
        self._schedule_cache = schedule
        return schedule

