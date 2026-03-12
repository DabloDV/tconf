"""
Loader de probabilidades de control y multas desde palanca_controles.csv.

Este módulo carga las probabilidades de ser multado y los valores de multa
por hexágono, franja horaria y tipo de vehículo.
"""

import sys
from pathlib import Path
from typing import Dict, Tuple, Optional
from collections import defaultdict
import re

# Agregar raíz al path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config import VEH_TYPES
from utils.scale_converter import convert_fine_to_scale
from log.simple_logger import log_warn


# ============================================================================
# CLASE: EnforcementLoader
# ============================================================================

class EnforcementLoader:
    """
    Carga probabilidades de control y multas desde palanca_controles.csv.
    
    Los datos se organizan por hexágono, franja horaria y tipo de vehículo.
    """
    
    def __init__(self,
                 controls_path: Path,
                 monetary_scale: str = "miles",
                 smdlv_base: float = 1.0):
        """
        Inicializa el loader de controles.
        
        Args:
            controls_path: Ruta a palanca_controles.csv
            monetary_scale: Escala monetaria ("miles" o "smdlv")
            smdlv_base: Valor base SMDLV para conversión (si scale="smdlv")
        """
        self.controls_path = controls_path
        self.monetary_scale = monetary_scale
        self.smdlv_base = smdlv_base
    
    def load(self) -> Dict[str, Dict[Tuple[str, str], Dict[str, float]]]:
        """
        Carga probabilidades y multas desde CSV.
        
        Returns:
            {
                hex_id: {
                    (franja, tipo_vehiculo): {
                        'probabilidad': float,
                        'multa': float  # En moneda local
                    }
                }
            }
        """
        import csv
        
        data = defaultdict(lambda: defaultdict(dict))
        
        if not self.controls_path.exists():
            log_warn(f"No se encuentra {self.controls_path}, usando valores por defecto", None)
            return {}
        
        with open(self.controls_path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.DictReader(f, delimiter=';')
            
            for row in reader:
                hex_id = str(row['id_hexagono']).strip()
                franja = str(row['franja']).strip()
                probabilidad_str = str(row['probabilidad']).strip()
                tipo_veh = self._normalize_vehicle_type(str(row['tipo_vehiculo']).strip())
                multa_str = str(row['multa']).strip()
                
                # Parsear probabilidad (puede usar coma como decimal)
                try:
                    probabilidad = float(probabilidad_str.replace(',', '.'))
                    # Asegurar que esté en rango [0, 1]
                    probabilidad = max(0.0, min(1.0, probabilidad))
                except (ValueError, AttributeError):
                    log_warn(f"Probabilidad inválida en fila: {row}", None)
                    continue
                
                # Parsear multa (en moneda local)
                multa_local = self._parse_fine(multa_str)
                if multa_local is None:
                    continue
                
                # Convertir multa a escala seleccionada
                multa = convert_fine_to_scale(
                    fine_local=multa_local,
                    scale=self.monetary_scale,
                    smdlv_base=self.smdlv_base
                )
                
                # Almacenar por hexágono, franja y tipo de vehículo
                key = (franja, tipo_veh)
                data[hex_id][key] = {
                    'probabilidad': probabilidad,
                    'multa': multa
                }
        
        return dict(data)
    
    def _parse_fine(self, multa_str: str) -> Optional[float]:
        """
        Parsea string de multa a float.
        
        Maneja formatos como:
        - "$ 700.000"
        - "700000"
        - "$ -" (retorna None)
        
        Args:
            multa_str: String con multa
        
        Returns:
            Multa como float o None si no es válida
        """
        # Limpiar espacios
        multa_str = multa_str.strip()
        
        # Si contiene "$ -" o está vacío, retornar None
        if not multa_str or multa_str == "$ -" or multa_str == "-":
            return None
        
        # Remover símbolos de moneda y espacios
        multa_str = multa_str.replace('$', '').replace(' ', '').strip()
        
        # Remover puntos (separadores de miles) y reemplazar coma por punto
        multa_str = multa_str.replace('.', '').replace(',', '.')
        
        try:
            multa = float(multa_str)
            return multa if multa >= 0 else None
        except (ValueError, AttributeError):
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
            'carro': 'Auto',
            'bus': 'Bus',
            'truck': 'Truck',
            'camion': 'Truck',
            'camión': 'Truck'
        }
        
        return mapping.get(tipo_veh.lower(), tipo_veh)


# ============================================================================
# FUNCIONES AUXILIARES
# ============================================================================

def get_enforcement_for_zone(
    enforcement_data: Dict[str, Dict[Tuple[str, str], Dict[str, float]]],
    hex_id: str,
    franja: str,
    vehicle_type: str
) -> Tuple[float, float]:
    """
    Obtiene probabilidad y multa para una zona, franja y tipo de vehículo.
    
    Args:
        enforcement_data: Datos cargados desde EnforcementLoader
        hex_id: ID del hexágono
        franja: Franja horaria "HH:MM"
        vehicle_type: Tipo de vehículo
    
    Returns:
        (probabilidad, multa) o (0.0, 0.0) si no se encuentra
    """
    if hex_id not in enforcement_data:
        return 0.0, 0.0
    
    key = (franja, vehicle_type)
    if key not in enforcement_data[hex_id]:
        # Intentar buscar sin tipo de vehículo específico (fallback)
        # O buscar la franja más cercana
        return 0.0, 0.0
    
    entry = enforcement_data[hex_id][key]
    return entry.get('probabilidad', 0.0), entry.get('multa', 0.0)

