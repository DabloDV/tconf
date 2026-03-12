"""
Carga de tiempos de parqueo desde tiempos_parqueo.csv.

Este módulo carga los tiempos promedio de estacionamiento que dependen de:
- id_hexagono
- franja (tick horario)
- tipo_vehiculo
- tipologia_parqueadero (ZER, Lote, Ilegal)
"""

import csv
import pandas as pd
from typing import Dict, Optional, Tuple
from pathlib import Path
from log.simple_logger import log_load, log_warn

# Importaciones locales para evitar circular
def normalize_vehicle_type(tipo: str) -> str:
    """Normaliza tipo de vehículo."""
    mapping = {
        "Moto": "Moto", "moto": "Moto",
        "Auto": "Auto", "auto": "Auto",
        "Bus": "Bus", "Buses": "Bus", "bus": "Bus", "buses": "Bus",
        "Truck": "Truck", "Camion": "Truck", "Camiones": "Truck",
        "camion": "Truck", "camiones": "Truck", "truck": "Truck",
    }
    return mapping.get(tipo, tipo)

def hhmm_to_minutes(hhmm: str) -> int:
    """Convierte 'HH:MM' a minutos desde medianoche."""
    h, m = map(int, hhmm.split(':'))
    return h * 60 + m

def minutes_to_hhmm(minutes: int) -> str:
    """Convierte minutos a 'HH:MM'."""
    h = (minutes // 60) % 24
    m = minutes % 60
    return f"{h:02d}:{m:02d}"


# ============================================================================
# CLASE: ParkingTimesLoader
# ============================================================================

class ParkingTimesLoader:
    """
    Carga y proporciona acceso a tiempos de parqueo.
    
    Los tiempos se obtienen una vez que se conoce:
    - id_hexagono donde se parquea
    - franja horaria
    - tipo_vehiculo
    - tipologia_parqueadero elegida
    """
    
    def __init__(self, times_path: str):
        """
        Inicializa el cargador.
        
        Args:
            times_path: Ruta a tiempos_parqueo.csv
        """
        self.times_path = Path(times_path)
        self._cache: Optional[pd.DataFrame] = None
        self._lookup_cache: Optional[Dict[Tuple[str, str, str, str], float]] = None
    
    def load(self) -> pd.DataFrame:
        """
        Carga el CSV de tiempos de parqueo.
        
        Returns:
            DataFrame con columnas: id_hexagono, franja, tipo_vehiculo,
            tipologia_parqueadero, tiempo_promedio
        """
        if self._cache is not None:
            return self._cache
        
        log_load(f"Cargando tiempos de parqueo desde {self.times_path}...", None)
        
        rows = []
        with open(self.times_path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.DictReader(f, delimiter=';')
            for row in reader:
                # Buscar id_hexagono (con fallback para mayúsculas)
                hex_id = str(row.get('id_hexagono', row.get('Id_hexagono', ''))).strip()
                franja = row.get('franja', '').strip()
                veh_type = normalize_vehicle_type(row.get('tipo_vehiculo', '').strip())
                tipologia = row.get('tipologia_parqueadero', '').strip()
                tiempo_str = row.get('tiempo_promedio', '').strip()
                
                # Saltar filas vacías o inválidas
                if not hex_id or not franja or not veh_type or not tipologia:
                    continue
                
                # Convertir tiempo (puede usar coma como decimal)
                try:
                    tiempo = float(tiempo_str.replace(',', '.')) if tiempo_str else 0.0
                except ValueError:
                    print(f"Advertencia: Tiempo inválido en fila: {row}")
                    tiempo = 0.0
                
                rows.append({
                    'id_hexagono': hex_id,
                    'franja': franja,
                    'tipo_vehiculo': veh_type,
                    'tipologia_parqueadero': tipologia,
                    'tiempo_promedio': tiempo
                })
        
        df = pd.DataFrame(rows)
        
        # Normalizar tipos
        df['tipo_vehiculo'] = df['tipo_vehiculo'].apply(normalize_vehicle_type)
        df['id_hexagono'] = df['id_hexagono'].astype(str)
        
        # Normalizar tipologías
        tipologia_mapping = {
            'Zer': 'ZER',
            'zer': 'ZER',
            'ZER': 'ZER',
            'Lote': 'Lote',
            'lote': 'Lote',
            'Ilegal': 'Ilegal',
            'ilegal': 'Ilegal',
        }
        df['tipologia_parqueadero'] = df['tipologia_parqueadero'].map(
            lambda x: tipologia_mapping.get(x, x)
        )
        
        self._cache = df
        log_load(f"Tiempos de parqueo cargados: {len(df)} registros", None)
        
        return df
    
    def _build_lookup(self) -> Dict[Tuple[str, str, str, str], float]:
        """
        Construye diccionario de búsqueda rápida.
        
        Returns:
            {(id_hexagono, franja, tipo_vehiculo, tipologia): tiempo_promedio}
        """
        if self._lookup_cache is not None:
            return self._lookup_cache
        
        df = self.load()
        
        lookup = {}
        for _, row in df.iterrows():
            key = (
                str(row['id_hexagono']),
                str(row['franja']),
                str(row['tipo_vehiculo']),
                str(row['tipologia_parqueadero'])
            )
            lookup[key] = float(row['tiempo_promedio'])
        
        self._lookup_cache = lookup
        return lookup
    
    def get_parking_time(self,
                        hex_id: str,
                        tick_minutes: int,
                        vehicle_type: str,
                        tipologia: str,
                        default_time: float = 25.0) -> float:
        """
        Obtiene tiempo de parqueo para un agente.
        
        Args:
            hex_id: ID del hexágono donde se parquea
            tick_minutes: Minuto del tick (se convierte a franja)
            vehicle_type: Tipo de vehículo
            tipologia: Tipología elegida ("ZER", "Lote", "Ilegal")
            default_time: Tiempo por defecto si no se encuentra (minutos)
        
        Returns:
            Tiempo promedio de parqueo en minutos
        """
        lookup = self._build_lookup()
        
        # Convertir tick a franja
        franja = minutes_to_hhmm(tick_minutes)
        
        # Normalizar tipo de vehículo
        veh_type = normalize_vehicle_type(vehicle_type)
        
        # Buscar en lookup
        key = (str(hex_id), franja, veh_type, tipologia)
        tiempo = lookup.get(key)
        
        if tiempo is not None and tiempo > 0:
            return tiempo
        
        # Si no se encuentra, intentar buscar por hexágono y tipología sin franja
        # (usar promedio si hay múltiples franjas)
        df = self.load()
        filtered = df[
            (df['id_hexagono'] == hex_id) &
            (df['tipo_vehiculo'] == veh_type) &
            (df['tipologia_parqueadero'] == tipologia)
        ]
        
        if len(filtered) > 0:
            return float(filtered['tiempo_promedio'].mean())
        
        # Último recurso: tiempo por defecto
        return default_time
    
    def get_parking_time_by_franja(self,
                                  hex_id: str,
                                  franja: str,
                                  vehicle_type: str,
                                  tipologia: str,
                                  default_time: float = 25.0) -> float:
        """
        Obtiene tiempo de parqueo usando franja directamente.
        
        Args:
            hex_id: ID del hexágono
            franja: Franja horaria ("HH:MM")
            vehicle_type: Tipo de vehículo
            tipologia: Tipología elegida
            default_time: Tiempo por defecto
        
        Returns:
            Tiempo promedio de parqueo en minutos
        """
        lookup = self._build_lookup()
        
        veh_type = normalize_vehicle_type(vehicle_type)
        key = (str(hex_id), franja, veh_type, tipologia)
        
        tiempo = lookup.get(key)
        if tiempo is not None and tiempo > 0:
            return tiempo
        
        return default_time

