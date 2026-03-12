"""
Loader de oferta de parqueo.

Este módulo carga y procesa:
1. Oferta ZER/Lote (cupos por tipo de vehículo)
2. Oferta vía no regulada (longitud de segmentos, capacidad para vehículos grandes)
3. Tarifas por tipología y franja horaria

Calcula capacidades en vehículos equivalentes para vía no regulada.
"""

import sys
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from collections import defaultdict
from math import floor

# Agregar raíz al path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config import VEH_TYPES, PARKING_CLASSES
from utils.scale_converter import convert_tariff_to_scale


# ============================================================================
# DICCIONARIO DE LONGITUDES Y FACTORES DE OCUPACIÓN
# ============================================================================

# Longitud en metros que consume cada tipo de vehículo al parquear
VEHICLE_LENGTH_M: Dict[str, float] = {
    "Auto": 4.5,
    "Moto": 2.0,
    "Truck": 10.0,
    "Bus": 12.0
}

# Factor de ocupación (fracción de espacio que realmente ocupa)
VEHICLE_OCCUPANCY_FACTOR: Dict[str, float] = {
    "Auto": 0.30,
    "Moto": 0.50,
    "Truck": 0.25,
    "Bus": 0.20
}

# Tipos de vehículos grandes (requieren segmento_ancho=1)
LARGE_VEHICLES = ("Bus", "Truck")


# ============================================================================
# CLASE: OfferLoader
# ============================================================================

class OfferLoader:
    """
    Carga y procesa datos de oferta de parqueo.
    
    Procesa:
    - Cupos ZER/Lote por tipo de vehículo
    - Longitud de segmentos viales para vía no regulada
    - Tarifas por tipología y franja horaria (convierte según escala monetaria)
    """
    
    def __init__(self,
                 zer_lote_path: Path,
                 via_nr_path: Path,
                 tarifas_path: Path,
                 monetary_scale: str = "miles",
                 smdlv_base: float = 1.0):
        """
        Inicializa el loader de oferta.
        
        Args:
            zer_lote_path: Ruta a oferta_zer_lote.csv
            via_nr_path: Ruta a oferta_via_nr.csv
            tarifas_path: Ruta a oferta_tarifas.csv
            monetary_scale: Escala monetaria ("miles" o "smdlv")
            smdlv_base: Valor base SMDLV para conversión (si scale="smdlv")
        """
        self.zer_lote_path = zer_lote_path
        self.via_nr_path = via_nr_path
        self.tarifas_path = tarifas_path
        self.monetary_scale = monetary_scale
        self.smdlv_base = smdlv_base
    
    def load(self) -> Dict:
        """
        Carga todos los datos de oferta.
        
        Returns:
            Dict con:
            - 'zer_lote_capacity': {hex_id: {vehicle_type: capacity}}
            - 'unregulated_capacity_equiv': {hex_id: equiv_vehicles}
            - 'unregulated_max_large': {hex_id: max_large_vehicles}
            - 'tarifas': {hex_id: {tipologia: {franja: tarifa}}}
            - 'tarifas_promedio': {hex_id: {tipologia: promedio}}
        """
        zer_lote = self._load_zer_lote()
        unregulated = self._load_unregulated()
        tarifas = self._load_tarifas()
        
        return {
            'zer_lote_capacity': zer_lote,
            'unregulated_capacity_equiv': unregulated['capacity_equiv'],
            'unregulated_max_large': unregulated['max_large'],
            'tarifas': tarifas['by_franja'],
            'tarifas_promedio': tarifas['promedio']
        }
    
    def _load_zer_lote(self) -> Dict[str, Dict[str, int]]:
        """
        Carga cupos ZER/Lote por hexágono y tipo de vehículo.
        
        Subtotiza cupos por tipo de vehículo en cada hexágono.
        
        Returns:
            {hex_id: {vehicle_type: total_cupos}}
        """
        import csv
        
        capacity = defaultdict(lambda: defaultdict(int))
        
        with open(self.zer_lote_path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.DictReader(f, delimiter=';')
            
            for row in reader:
                hex_id = str(row['id_hexagono']).strip()
                tipologia = str(row['tipologia_parqueadero']).strip()
                tipo_veh = str(row['tipo_vehiculo']).strip()
                cupos = int(row['cupos'].strip())
                
                # Normalizar tipo de vehículo
                tipo_veh = self._normalize_vehicle_type(tipo_veh)
                
                # Normalizar tipología
                if tipologia.lower() in ('zer', 'zona de estacionamiento restringido'):
                    tipologia = 'ZER'
                elif tipologia.lower() in ('lote gratuito', 'lote con cobro', 'lote'):
                    tipologia = 'Lote'
                else:
                    continue  # Ignorar tipologías desconocidas
                
                # Acumular cupos por hexágono y tipo de vehículo
                # (subtotalizar por tipo de vehículo)
                capacity[hex_id][tipo_veh] += cupos
        
        # Convertir defaultdict a dict normal
        return {hex_id: dict(caps) for hex_id, caps in capacity.items()}
    
    def _load_unregulated(self) -> Dict:
        """
        Carga longitud de segmentos viales para vía no regulada.
        
        Calcula:
        - Capacidad en vehículos equivalentes por hexágono
        - Máximo de vehículos grandes que pueden parquear
        
        Returns:
            {
                'capacity_equiv': {hex_id: equiv_vehicles},
                'max_large': {hex_id: max_large_vehicles}
            }
        """
        import csv
        
        capacity_equiv = defaultdict(float)
        max_large = defaultdict(int)
        
        with open(self.via_nr_path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.DictReader(f, delimiter=';')
            
            for row in reader:
                hex_id = str(row['id_hexagono']).strip()
                longitud = float(row['longitud'].strip())
                segmento_ancho = int(row['segmento_ancho'].strip())
                
                # Calcular vehículos equivalentes que caben en este segmento
                # Usar Auto como vehículo equivalente base
                base_length = VEHICLE_LENGTH_M['Auto']
                base_factor = VEHICLE_OCCUPANCY_FACTOR['Auto']
                
                # Capacidad en vehículos equivalentes
                equiv_capacity = (longitud * base_factor) / base_length
                capacity_equiv[hex_id] += equiv_capacity
                
                # Si el segmento admite vehículos grandes, calcular máximo
                if segmento_ancho == 1:
                    # Calcular cuántos vehículos grandes caben
                    # Usar el vehículo grande más pequeño (Truck = 10m)
                    min_large_length = min(
                        VEHICLE_LENGTH_M[vt] for vt in LARGE_VEHICLES
                    )
                    min_large_factor = min(
                        VEHICLE_OCCUPANCY_FACTOR[vt] for vt in LARGE_VEHICLES
                    )
                    
                    large_capacity = int(floor(
                        (longitud * min_large_factor) / min_large_length
                    ))
                    max_large[hex_id] += large_capacity
        
        return {
            'capacity_equiv': dict(capacity_equiv),
            'max_large': dict(max_large)
        }
    
    def _load_tarifas(self) -> Dict:
        """
        Carga tarifas por tipología y franja horaria.
        
        Calcula promedios por hexágono y tipología.
        
        Returns:
            {
                'by_franja': {hex_id: {tipologia: {franja: tarifa}}},
                'promedio': {hex_id: {tipologia: promedio}}
            }
        """
        import csv
        import re
        
        tarifas_by_franja = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
        tarifas_count = defaultdict(lambda: defaultdict(int))
        tarifas_sum = defaultdict(lambda: defaultdict(float))
        
        with open(self.tarifas_path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.DictReader(f, delimiter=';')
            
            for row in reader:
                hex_id = str(row['id_hexagono']).strip()
                tipologia = str(row['tipologia_parqueadero']).strip()
                franja = str(row['franja']).strip()
                tarifa_str = str(row['tarifa_hr']).strip()
                
                # Normalizar tipología y detectar si es gratuito
                es_lote_gratuito = False
                if tipologia.lower() in ('zer', 'zona de estacionamiento restringido'):
                    tipologia = 'ZER'
                elif tipologia.lower() in ('lote con cobro', 'lote'):
                    tipologia = 'Lote'
                elif tipologia.lower() in ('lote gratuito'):
                    tipologia = 'Lote'
                    es_lote_gratuito = True
                else:
                    continue
                
                # Parsear tarifa (puede tener formato "$ 2000" o "2000" o "$ -")
                tarifa_local = self._parse_tariff(tarifa_str)
                
                # Si tarifa es None (ej: "$ -"), tratar como 0.0 para Lote gratuito
                if tarifa_local is None:
                    if es_lote_gratuito or tipologia == 'Lote':
                        # Lote gratuito: tarifa 0.0
                        tarifa_local = 0.0
                    else:
                        # Para otras tipologías (ZER), ignorar si no hay tarifa
                        continue
                
                # Convertir tarifa a escala seleccionada
                tarifa = convert_tariff_to_scale(
                    tariff_local=tarifa_local,
                    scale=self.monetary_scale,
                    smdlv_base=self.smdlv_base
                )
                
                # Almacenar por franja
                tarifas_by_franja[hex_id][tipologia][franja] = tarifa
                
                # Acumular para promedio (incluye Lote gratuito con tarifa 0.0)
                tarifas_count[hex_id][tipologia] += 1
                tarifas_sum[hex_id][tipologia] += tarifa
        
        # Calcular promedios
        tarifas_promedio = {}
        for hex_id in tarifas_sum:
            tarifas_promedio[hex_id] = {}
            for tipologia in tarifas_sum[hex_id]:
                count = tarifas_count[hex_id][tipologia]
                if count > 0:
                    promedio = tarifas_sum[hex_id][tipologia] / count
                    tarifas_promedio[hex_id][tipologia] = promedio
        
        return {
            'by_franja': dict(tarifas_by_franja),
            'promedio': dict(tarifas_promedio)
        }
    
    def _parse_tariff(self, tarifa_str: str) -> Optional[float]:
        """
        Parsea string de tarifa a float.
        
        Maneja formatos como:
        - "$ 2000"
        - "2000"
        - "$ -" (retorna None)
        - " $ -   " (retorna None)
        
        Args:
            tarifa_str: String con tarifa
        
        Returns:
            Tarifa como float o None si no es válida
        """
        import re
        
        # Limpiar espacios
        tarifa_str = tarifa_str.strip()
        
        # Si contiene "$ -" o está vacío, retornar None
        if not tarifa_str or tarifa_str == "$ -" or tarifa_str == "-":
            return None
        
        # Extraer números (puede tener formato "$ 2000" o "2000")
        numbers = re.findall(r'\d+[.,]?\d*', tarifa_str.replace(',', '.'))
        
        if not numbers:
            return None
        
        try:
            # Tomar el primer número encontrado
            tarifa = float(numbers[0])
            return tarifa if tarifa >= 0 else None
        except (ValueError, IndexError):
            return None
    
    def _normalize_vehicle_type(self, tipo_veh: str) -> str:
        """
        Normaliza tipo de vehículo a valores estándar.
        
        Args:
            tipo_veh: Tipo de vehículo del CSV
        
        Returns:
            Tipo normalizado ("Auto", "Moto", "Bus", "Truck")
        """
        tipo_veh = tipo_veh.strip()
        
        mapping = {
            'moto': 'Moto',
            'motorbike': 'Moto',
            'auto': 'Auto',
            'car': 'Auto',
            'bus': 'Bus',
            'truck': 'Truck',
            'camion': 'Truck',
            'camión': 'Truck'
        }
        
        return mapping.get(tipo_veh.lower(), tipo_veh)


# ============================================================================
# FUNCIONES AUXILIARES
# ============================================================================

def compute_equiv_vehicles_for_type(
    base_meters: float,
    vehicle_type: str
) -> float:
    """
    Calcula cuántos vehículos equivalentes representa un vehículo de tipo dado.
    
    Args:
        base_meters: Metros lineales disponibles
        vehicle_type: Tipo de vehículo
    
    Returns:
        Número de vehículos equivalentes
    """
    length = VEHICLE_LENGTH_M.get(vehicle_type, 0.0)
    factor = VEHICLE_OCCUPANCY_FACTOR.get(vehicle_type, 0.0)
    
    if length <= 0 or factor <= 0:
        return 0.0
    
    # Vehículos equivalentes = (metros * factor) / longitud_base_auto
    base_length = VEHICLE_LENGTH_M['Auto']
    base_factor = VEHICLE_OCCUPANCY_FACTOR['Auto']
    
    equiv = (base_meters * factor) / length
    return equiv


def can_park_unregulated(
    zone_equiv_capacity: float,
    zone_equiv_occupied: float,
    zone_large_occupied: int,
    zone_max_large: int,
    vehicle_type: str
) -> bool:
    """
    Evalúa si un vehículo puede estacionarse en vía no regulada.
    
    Args:
        zone_equiv_capacity: Capacidad en vehículos equivalentes
        zone_equiv_occupied: Ocupación actual en vehículos equivalentes
        zone_large_occupied: Cantidad de vehículos grandes parqueados
        zone_max_large: Máximo de vehículos grandes permitidos
        vehicle_type: Tipo de vehículo que intenta estacionar
    
    Returns:
        True si puede estacionar, False si no
    """
    # Calcular cuántos vehículos equivalentes representa este vehículo
    # Usar 1 vehículo como base (ocupará su longitud)
    length = VEHICLE_LENGTH_M.get(vehicle_type, 0.0)
    factor = VEHICLE_OCCUPANCY_FACTOR.get(vehicle_type, 0.0)
    
    if length <= 0 or factor <= 0:
        return False
    
    base_length = VEHICLE_LENGTH_M['Auto']
    base_factor = VEHICLE_OCCUPANCY_FACTOR['Auto']
    
    # Vehículos equivalentes que consume este vehículo
    equiv_needed = (length * factor) / (base_length * base_factor)
    
    # Verificar capacidad en vehículos equivalentes
    equiv_available = zone_equiv_capacity - zone_equiv_occupied
    if equiv_available < equiv_needed:
        return False
    
    # Si es vehículo grande, verificar límite de vehículos grandes
    if vehicle_type in LARGE_VEHICLES:
        if zone_large_occupied >= zone_max_large:
            return False
    
    return True


def get_equiv_consumption(vehicle_type: str) -> float:
    """
    Obtiene consumo en vehículos equivalentes para un tipo de vehículo.
    
    Args:
        vehicle_type: Tipo de vehículo
    
    Returns:
        Vehículos equivalentes que consume
    """
    length = VEHICLE_LENGTH_M.get(vehicle_type, 0.0)
    factor = VEHICLE_OCCUPANCY_FACTOR.get(vehicle_type, 0.0)
    
    if length <= 0 or factor <= 0:
        return 0.0
    
    base_length = VEHICLE_LENGTH_M['Auto']
    base_factor = VEHICLE_OCCUPANCY_FACTOR['Auto']
    
    return (length * factor) / (base_length * base_factor)

