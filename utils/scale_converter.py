"""
Utilidades para conversión de escalas monetarias y de distancia.

Este módulo proporciona funciones para convertir:
- Tarifas y multas de moneda local a miles o fracciones SMDLV
- Distancias de metros a cientos de metros
"""

from typing import Optional


# ============================================================================
# CONVERSIÓN MONETARIA
# ============================================================================

def convert_tariff_to_scale(
    tariff_local: float,
    scale: str,
    smdlv_base: float = 1.0
) -> float:
    """
    Convierte tarifa de moneda local a escala seleccionada.
    
    Args:
        tariff_local: Tarifa en moneda local
        scale: "miles" o "smdlv"
        smdlv_base: Valor base SMDLV (moneda local por día)
    
    Returns:
        Tarifa en la escala seleccionada
    """
    if scale == "miles":
        # Convertir a miles: dividir por 1000
        return tariff_local / 1000.0
    elif scale == "smdlv":
        # Convertir a fracción SMDLV: dividir por (smdlv_base / 24)
        # Asumiendo que smdlv_base es por día, y tarifa es por hora
        # Fracción SMDLV por hora = tarifa_local / (smdlv_base / 24)
        if smdlv_base <= 0:
            raise ValueError("smdlv_base debe ser > 0 para conversión SMDLV")
        return tariff_local / (smdlv_base / 24.0)
    else:
        raise ValueError(f"Escala monetaria inválida: {scale}. Use 'miles' o 'smdlv'")


def convert_fine_to_scale(
    fine_local: float,
    scale: str,
    smdlv_base: float = 1.0
) -> float:
    """
    Convierte multa de moneda local a escala seleccionada.
    
    Args:
        fine_local: Multa en moneda local
        scale: "miles" o "smdlv"
        smdlv_base: Valor base SMDLV (moneda local por día)
    
    Returns:
        Multa en la escala seleccionada
    """
    if scale == "miles":
        # Convertir a miles: dividir por 1000
        return fine_local / 1000.0
    elif scale == "smdlv":
        # Convertir a fracción SMDLV: dividir por smdlv_base
        # Multa en fracción SMDLV = multa_local / smdlv_base
        if smdlv_base <= 0:
            raise ValueError("smdlv_base debe ser > 0 para conversión SMDLV")
        return fine_local / smdlv_base
    else:
        raise ValueError(f"Escala monetaria inválida: {scale}. Use 'miles' o 'smdlv'")


# ============================================================================
# CONVERSIÓN DE DISTANCIA
# ============================================================================

def convert_distance_to_scale(distance_meters: float) -> float:
    """
    Convierte distancia de metros a cientos de metros.
    
    Los coeficientes del modelo están calibrados para distancias en cientos de metros.
    
    **IMPORTANTE**: Esta función solo debe usarse para distancias de la matriz OD
    (usadas en decisiones de migración). NO debe usarse para longitudes de segmentos
    viales, que se usan directamente en metros para calcular vehículos equivalentes.
    
    Args:
        distance_meters: Distancia en metros (desde matriz OD)
    
    Returns:
        Distancia en cientos de metros
    """
    return distance_meters / 100.0


# ============================================================================
# VALIDACIÓN
# ============================================================================

def validate_monetary_scale(scale: str) -> bool:
    """
    Valida que la escala monetaria sea válida.
    
    Args:
        scale: Escala a validar
    
    Returns:
        True si es válida, False en caso contrario
    """
    return scale in ("miles", "smdlv")