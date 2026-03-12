"""
Carga y validación de parámetros del modelo desde parametros_modelo.json.

Este módulo carga los parámetros calibrados del modelo formal y los estructura
para acceso eficiente por tipo de vehículo y cluster.
"""

import json
from typing import Dict, Optional
from pathlib import Path
from dataclasses import dataclass
from log.simple_logger import log_load, log_validate


# ============================================================================
# CLASE: ModelParameters
# ============================================================================

@dataclass
class ModelParameters:
    """
    Contenedor de parámetros del modelo formal.
    
    Almacena todos los parámetros necesarios para las Fases 2 y 3 del modelo
    de decisión, organizados por tipo de vehículo y cluster.
    """
    params_dict: Dict
    monetary_scale: str = "miles"  # "miles" o "smdlv"
    
    def get_migration_params(self, vehicle_type: str, cluster_id: str) -> Dict[str, float]:
        """
        Obtiene parámetros de migración (Fase 2) para un tipo y cluster.
        
        Args:
            vehicle_type: "Auto" o "Moto"
            cluster_id: "CLUSTER_0", ..., "CLUSTER_3"
        
        Returns:
            {
                'a_0': float,
                'a_1': float,
                'a_2': float,
                'alpha': float,
                'beta': float,  # beta específico del cluster
                'gamma': float,
                'WTP_k': float
            }
        """
        if vehicle_type not in self.params_dict:
            raise ValueError(f"Tipo de vehículo no encontrado: {vehicle_type}")
        
        veh_params = self.params_dict[vehicle_type]
        
        # Parámetros comunes
        a_0 = float(veh_params['a_0'])
        a_1 = float(veh_params['a_1'])
        a_2 = float(veh_params['a_2'])
        alpha = float(veh_params['alpha'])
        gamma = float(veh_params['gamma'])
        
        # Parámetros específicos del cluster
        wtp_k = float(veh_params['WTP_k'][cluster_id])
        beta = float(veh_params['beta'][cluster_id])
        
        return {
            'a_0': a_0,
            'a_1': a_1,
            'a_2': a_2,
            'alpha': alpha,
            'beta': beta,
            'gamma': gamma,
            'WTP_k': wtp_k
        }
    
    def get_illegal_choice_params(self, vehicle_type: str, cluster_id: str) -> Dict[str, float]:
        """
        Obtiene parámetros de elección ilegal (Fase 3 Etapa 1).
        
        Usa la escala monetaria configurada para theta_1 y theta_2.
        
        Args:
            vehicle_type: "Auto" o "Moto"
            cluster_id: "CLUSTER_0", ..., "CLUSTER_3"
        
        Returns:
            {
                'theta_0': float,
                'theta_1': float,  # Depende de escala monetaria
                'theta_2': float  # Depende de escala monetaria
            }
        """
        if vehicle_type not in self.params_dict:
            raise ValueError(f"Tipo de vehículo no encontrado: {vehicle_type}")
        
        veh_params = self.params_dict[vehicle_type]
        
        # theta_0 no depende de escala
        theta_0 = float(veh_params['theta_0'][cluster_id])
        
        # theta_1 y theta_2 dependen de escala monetaria
        theta_1 = float(veh_params['theta_1'][self.monetary_scale][cluster_id])
        theta_2 = float(veh_params['theta_2'][self.monetary_scale][cluster_id])
        
        return {
            'theta_0': theta_0,
            'theta_1': theta_1,
            'theta_2': theta_2
        }
    
    def get_legal_choice_params(self, vehicle_type: str, cluster_id: str) -> Dict[str, float]:
        """
        Obtiene parámetros de elección legal (Fase 3 Etapa 2).
        
        Usa la escala monetaria configurada para beta_tar y beta_occ.
        
        Args:
            vehicle_type: "Auto" o "Moto"
            cluster_id: "CLUSTER_0", ..., "CLUSTER_3"
        
        Returns:
            {
                'tau_zer': float,
                'tau_lote': float,
                'beta_tar': float,  # Depende de escala monetaria
                'beta_occ': float   # Depende de escala monetaria
            }
        """
        if vehicle_type not in self.params_dict:
            raise ValueError(f"Tipo de vehículo no encontrado: {vehicle_type}")
        
        veh_params = self.params_dict[vehicle_type]
        
        # tau no depende de escala
        tau_zer = float(veh_params['tau']['zer'][cluster_id])
        tau_lote = float(veh_params['tau']['lote'][cluster_id])
        
        # beta_tar y beta_occ dependen de escala monetaria
        beta_tar = float(veh_params['beta_tar'][self.monetary_scale])
        beta_occ = float(veh_params['beta_occ'][self.monetary_scale])
        
        return {
            'tau_zer': tau_zer,
            'tau_lote': tau_lote,
            'beta_tar': beta_tar,
            'beta_occ': beta_occ
        }


# ============================================================================
# CLASE: ParametersLoader
# ============================================================================

class ParametersLoader:
    """
    Carga y valida parámetros del modelo desde JSON.
    """
    
    def __init__(self, params_path: str):
        """
        Inicializa el cargador.
        
        Args:
            params_path: Ruta a parametros_modelo.json
        """
        self.params_path = Path(params_path)
    
    def load(self, monetary_scale: str = "miles") -> ModelParameters:
        """
        Carga y valida parámetros del modelo.
        
        Args:
            monetary_scale: Escala monetaria a usar ("miles" o "smdlv")
        
        Returns:
            ModelParameters con parámetros validados
        
        Raises:
            FileNotFoundError: Si el archivo no existe
            ValueError: Si la estructura es inválida
        """
        if not self.params_path.exists():
            raise FileNotFoundError(f"Archivo de parámetros no encontrado: {self.params_path}")
        
        # Validar escala
        if monetary_scale not in ("miles", "smdlv"):
            raise ValueError(f"Escala monetaria inválida: {monetary_scale}. Use 'miles' o 'smdlv'")
        
        log_load(f"Cargando parámetros desde {self.params_path}...", None)
        log_load(f"  Escala monetaria: {monetary_scale}", None)
        
        with open(self.params_path, 'r', encoding='utf-8') as f:
            params_dict = json.load(f)
        
        # Validar estructura básica
        required_types = ['Auto', 'Moto']
        for veh_type in required_types:
            if veh_type not in params_dict:
                raise ValueError(f"Falta tipo de vehículo en parámetros: {veh_type}")
            
            veh_params = params_dict[veh_type]
            required_keys = ['a_0', 'a_1', 'a_2', 'alpha', 'beta', 'gamma', 'WTP_k',
                           'theta_0', 'theta_1', 'theta_2', 'tau', 'beta_tar', 'beta_occ']
            
            for key in required_keys:
                if key not in veh_params:
                    raise ValueError(f"Falta parámetro {key} para {veh_type}")
            
            # Validar que parámetros dependientes de escala tengan la estructura correcta
            if monetary_scale not in veh_params['theta_1']:
                raise ValueError(f"Falta escala {monetary_scale} en theta_1 para {veh_type}")
            if monetary_scale not in veh_params['theta_2']:
                raise ValueError(f"Falta escala {monetary_scale} en theta_2 para {veh_type}")
            if monetary_scale not in veh_params['beta_tar']:
                raise ValueError(f"Falta escala {monetary_scale} en beta_tar para {veh_type}")
            if monetary_scale not in veh_params['beta_occ']:
                raise ValueError(f"Falta escala {monetary_scale} en beta_occ para {veh_type}")
        
        log_validate("Parámetros cargados y validados correctamente", None)
        
        return ModelParameters(params_dict=params_dict, monetary_scale=monetary_scale)

