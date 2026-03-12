"""
Módulo de carga y preprocesamiento de datos.

Este módulo se encarga de:
- Preprocesar demanda_llegadas.csv y proporciones_conductuales.csv
- Generar demanda_llegadas_con_perfil_conductual.csv
- Cargar parámetros del modelo desde parametros_modelo.json
- Cargar tiempos de parqueo desde tiempos_parqueo.csv
"""

from .demand_loader import DemandLoader, DemandPreprocessor
from .parameters_loader import ParametersLoader, ModelParameters
from .parking_times_loader import ParkingTimesLoader

__all__ = [
    'DemandLoader',
    'DemandPreprocessor',
    'ParametersLoader',
    'ModelParameters',
    'ParkingTimesLoader',
]

