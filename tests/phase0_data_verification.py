"""
FASE 0: Verificación de Datos Disponibles

Este script verifica qué datos están disponibles en el sistema actual
para implementar Fase 3 del modelo de decisión.

OBJETIVO:
- Verificar disponibilidad de tarifas por tipología
- Verificar disponibilidad de datos de enforcement (probabilidades, multas)
- Verificar capacidades ilegales
- Verificar ocupaciones por tipología
- Identificar qué datos faltan

USO:
    python tests/phase0_data_verification.py

SALIDA:
    - tests/data_verification_report.txt: Reporte de verificación
"""

import sys
from pathlib import Path
from typing import Dict, List, Set
from collections import defaultdict

# Agregar raíz del proyecto al path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from config import Config, Zone, PARKING_CLASSES, VEH_TYPES
from core.engine import simulate
from core.state import build_zones


def check_zone_tariffs(zones: Dict[int, Zone]) -> Dict[str, any]:
    """
    Verifica si las zonas tienen tarifas por tipología.
    
    Returns:
        dict: Estadísticas de tarifas disponibles
    """
    stats = {
        "zones_with_tariffs": 0,
        "zones_without_tariffs": 0,
        "tariffs_by_class": defaultdict(int),
        "zones_missing_tariffs": [],
    }
    
    for zone_id, zone in zones.items():
        has_tariff = False
        
        for cls in PARKING_CLASSES:
            tariff = zone.tariff_by_class.get(cls)
            if tariff is not None and tariff > 0:
                stats["tariffs_by_class"][cls] += 1
                has_tariff = True
        
        if has_tariff:
            stats["zones_with_tariffs"] += 1
        else:
            stats["zones_without_tariffs"] += 1
            stats["zones_missing_tariffs"].append(zone_id)
    
    return stats


def check_enforcement_data(zones: Dict[int, Zone]) -> Dict[str, any]:
    """
    Verifica si hay datos de enforcement (probabilidades y multas).
    
    Returns:
        dict: Estadísticas de datos de enforcement
    """
    stats = {
        "zones_with_enforcement": 0,
        "zones_without_enforcement": 0,
        "has_enforcement_probability": False,
        "has_fine_amount": False,
    }
    
    # Verificar si las zonas tienen atributos de enforcement
    sample_zone = next(iter(zones.values())) if zones else None
    
    if sample_zone:
        stats["has_enforcement_probability"] = hasattr(sample_zone, "enforcement_probability")
        stats["has_fine_amount"] = hasattr(sample_zone, "fine_amount")
    
    # Contar zonas con datos de enforcement
    for zone in zones.values():
        has_enforcement = (
            hasattr(zone, "enforcement_probability") and 
            getattr(zone, "enforcement_probability", 0) > 0
        ) or (
            hasattr(zone, "fine_amount") and 
            getattr(zone, "fine_amount", 0) > 0
        )
        
        if has_enforcement:
            stats["zones_with_enforcement"] += 1
        else:
            stats["zones_without_enforcement"] += 1
    
    return stats


def check_illegal_capacity(zones: Dict[int, Zone]) -> Dict[str, any]:
    """
    Verifica si hay capacidades ilegales (Unregulated).
    
    Returns:
        dict: Estadísticas de capacidades ilegales
    """
    stats = {
        "zones_with_illegal_capacity": 0,
        "zones_without_illegal_capacity": 0,
        "total_illegal_capacity": 0,
        "illegal_capacity_by_vehicle_type": defaultdict(int),
    }
    
    for zone in zones.values():
        unreg_cap = zone.capacity_by_class_type.get("Unregulated", {})
        total_unreg = sum(unreg_cap.values())
        
        if total_unreg > 0:
            stats["zones_with_illegal_capacity"] += 1
            stats["total_illegal_capacity"] += total_unreg
            
            for vt, cap in unreg_cap.items():
                stats["illegal_capacity_by_vehicle_type"][vt] += cap
        else:
            stats["zones_without_illegal_capacity"] += 1
    
    return stats


def check_occupation_by_typology(zones: Dict[int, Zone]) -> Dict[str, any]:
    """
    Verifica si se puede calcular ocupación por tipología.
    
    Returns:
        dict: Estadísticas de ocupaciones por tipología
    """
    stats = {
        "can_calculate_occupation_by_class": True,
        "zones_with_occupation_data": 0,
        "occupation_structure_ok": True,
    }
    
    for zone in zones.values():
        has_occupation = False
        
        for cls in PARKING_CLASSES:
            if cls in zone.capacity_by_class_type:
                cap_map = zone.capacity_by_class_type[cls]
                occ_map = zone.occupied_by_class_type.get(cls, {})
                
                # Verificar que la estructura permite calcular ocupación
                for vt in VEH_TYPES:
                    if vt in cap_map:
                        cap = cap_map[vt]
                        occ = occ_map.get(vt, 0)
                        
                        if cap > 0:
                            has_occupation = True
                            # Verificar que podemos calcular porcentaje
                            occ_rate = occ / cap if cap > 0 else 0.0
                            if occ_rate < 0 or occ_rate > 1:
                                stats["occupation_structure_ok"] = False
        
        if has_occupation:
            stats["zones_with_occupation_data"] += 1
    
    return stats


def check_phase2_implementation() -> Dict[str, any]:
    """
    Verifica si Fase 2 (migración) está implementada.
    
    Returns:
        dict: Estado de implementación de Fase 2
    """
    stats = {
        "phase2_available": False,
        "functions_available": {},
    }
    
    try:
        from policies.agent_decision import (
            prob_migrate,
            phase2_migration,
            attraction_weight,
            choose_destination,
        )
        stats["phase2_available"] = True
        stats["functions_available"] = {
            "prob_migrate": True,
            "phase2_migration": True,
            "attraction_weight": True,
            "choose_destination": True,
        }
    except ImportError as e:
        stats["error"] = str(e)
    
    return stats


def check_phase3_implementation() -> Dict[str, any]:
    """
    Verifica si Fase 3 está implementada.
    
    Returns:
        dict: Estado de implementación de Fase 3
    """
    stats = {
        "phase3_available": False,
        "stage1_available": False,
        "stage2_available": False,
        "functions_available": {},
    }
    
    # Verificar Fase 3 Etapa 1 (Ilegal vs Legal)
    try:
        # Estas funciones no existen aún, pero verificamos
        from policies import phase3_decision
        stats["stage1_available"] = True
        stats["phase3_available"] = True
    except ImportError:
        pass
    
    # Verificar Fase 3 Etapa 2 (ZER vs Lote)
    # (Por ahora no existe)
    
    return stats


def generate_verification_report(
    tariff_stats: Dict,
    enforcement_stats: Dict,
    illegal_capacity_stats: Dict,
    occupation_stats: Dict,
    phase2_stats: Dict,
    phase3_stats: Dict,
    output_path: Path,
):
    """
    Genera reporte de verificación de datos.
    """
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write("=" * 80 + "\n")
        f.write("VERIFICACIÓN DE DATOS PARA FASE 3\n")
        f.write("=" * 80 + "\n\n")
        
        # TARIFAS
        f.write("1. TARIFAS POR TIPOLOGÍA\n")
        f.write("-" * 80 + "\n")
        f.write(f"Zonas con tarifas: {tariff_stats['zones_with_tariffs']}\n")
        f.write(f"Zonas sin tarifas: {tariff_stats['zones_without_tariffs']}\n")
        f.write("\nTarifas por clase:\n")
        for cls, count in tariff_stats['tariffs_by_class'].items():
            f.write(f"  - {cls}: {count} zonas\n")
        
        if tariff_stats['zones_missing_tariffs']:
            f.write(f"\n⚠️  Zonas sin tarifas (primeras 10): {tariff_stats['zones_missing_tariffs'][:10]}\n")
        f.write("\n")
        
        # ENFORCEMENT
        f.write("2. DATOS DE ENFORCEMENT (PROBABILIDADES Y MULTAS)\n")
        f.write("-" * 80 + "\n")
        f.write(f"Zonas con enforcement: {enforcement_stats['zones_with_enforcement']}\n")
        f.write(f"Zonas sin enforcement: {enforcement_stats['zones_without_enforcement']}\n")
        f.write(f"Atributo 'enforcement_probability' existe: {enforcement_stats['has_enforcement_probability']}\n")
        f.write(f"Atributo 'fine_amount' existe: {enforcement_stats['has_fine_amount']}\n")
        
        if enforcement_stats['zones_without_enforcement'] > 0:
            f.write("\n⚠️  FALTA: Datos de enforcement no están disponibles\n")
        f.write("\n")
        
        # CAPACIDADES ILEGALES
        f.write("3. CAPACIDADES ILEGALES (UNREGULATED)\n")
        f.write("-" * 80 + "\n")
        f.write(f"Zonas con capacidad ilegal: {illegal_capacity_stats['zones_with_illegal_capacity']}\n")
        f.write(f"Zonas sin capacidad ilegal: {illegal_capacity_stats['zones_without_illegal_capacity']}\n")
        f.write(f"Capacidad ilegal total: {illegal_capacity_stats['total_illegal_capacity']}\n")
        f.write("\nCapacidad ilegal por tipo de vehículo:\n")
        for vt, cap in illegal_capacity_stats['illegal_capacity_by_vehicle_type'].items():
            f.write(f"  - {vt}: {cap} cupos\n")
        f.write("\n")
        
        # OCUPACIONES POR TIPOLOGÍA
        f.write("4. OCUPACIONES POR TIPOLOGÍA\n")
        f.write("-" * 80 + "\n")
        f.write(f"Estructura permite calcular ocupación por clase: {occupation_stats['can_calculate_occupation_by_class']}\n")
        f.write(f"Zonas con datos de ocupación: {occupation_stats['zones_with_occupation_data']}\n")
        f.write(f"Estructura de ocupación correcta: {occupation_stats['occupation_structure_ok']}\n")
        f.write("\n")
        
        # FASE 2
        f.write("5. IMPLEMENTACIÓN DE FASE 2 (MIGRACIÓN)\n")
        f.write("-" * 80 + "\n")
        f.write(f"Fase 2 disponible: {phase2_stats['phase2_available']}\n")
        if phase2_stats['phase2_available']:
            f.write("Funciones disponibles:\n")
            for func, available in phase2_stats['functions_available'].items():
                status = "✓" if available else "✗"
                f.write(f"  {status} {func}\n")
        else:
            f.write(f"  Error: {phase2_stats.get('error', 'Unknown')}\n")
        f.write("\n")
        
        # FASE 3
        f.write("6. IMPLEMENTACIÓN DE FASE 3 (DECISIÓN DE ESTACIONAMIENTO)\n")
        f.write("-" * 80 + "\n")
        f.write(f"Fase 3 disponible: {phase3_stats['phase3_available']}\n")
        f.write(f"Etapa 1 (Ilegal vs Legal): {phase3_stats['stage1_available']}\n")
        f.write(f"Etapa 2 (ZER vs Lote): {phase3_stats['stage2_available']}\n")
        f.write("\n⚠️  FASE 3 NO ESTÁ IMPLEMENTADA (esto es lo que vamos a hacer)\n")
        f.write("\n")
        
        # RESUMEN
        f.write("=" * 80 + "\n")
        f.write("RESUMEN Y RECOMENDACIONES\n")
        f.write("=" * 80 + "\n\n")
        
        issues = []
        if tariff_stats['zones_without_tariffs'] > 0:
            issues.append("Algunas zonas no tienen tarifas asignadas")
        if enforcement_stats['zones_without_enforcement'] > 0:
            issues.append("Faltan datos de enforcement (probabilidades y multas)")
        if not phase2_stats['phase2_available']:
            issues.append("Fase 2 no está completamente implementada")
        if not phase3_stats['phase3_available']:
            issues.append("Fase 3 no está implementada (esto es esperado)")
        
        if issues:
            f.write("⚠️  PROBLEMAS IDENTIFICADOS:\n")
            for i, issue in enumerate(issues, 1):
                f.write(f"  {i}. {issue}\n")
        else:
            f.write("✓ Todos los datos básicos están disponibles\n")
        
        f.write("\nPRÓXIMOS PASOS:\n")
        f.write("  1. Implementar funciones de Fase 3 (sin integrar)\n")
        f.write("  2. Agregar datos faltantes (enforcement, tarifas)\n")
        f.write("  3. Integrar Fase 3 en el flujo de llegadas\n")


def main():
    """
    Función principal: verifica datos disponibles.
    """
    print("=" * 80)
    print("FASE 0: Verificación de Datos Disponibles")
    print("=" * 80)
    print("\nEste script verifica qué datos están disponibles para implementar Fase 3.\n")
    
    # Necesitamos crear una configuración mínima para verificar
    # Por ahora, intentamos cargar desde main.py o creamos una básica
    
    print("Cargando configuración...")
    try:
        # Intentar usar la configuración del main.py
        # Necesitamos ejecutar la parte de inicialización de main.py
        import main
        
        # Verificar que cfg existe
        if not hasattr(main, 'cfg'):
            print("⚠️  No se encontró 'cfg' en main.py")
            print("   Esto puede ser normal si main.py no ha cargado la configuración aún")
            print("   Intentando cargar configuración directamente...")
            
            # Intentar cargar configuración manualmente
            # (Esto puede fallar si depende de archivos externos)
            print("   Por favor, ejecuta 'python main.py' primero para verificar que funciona")
            return 1
        
        cfg = main.cfg
        print("✓ Configuración cargada desde main.py")
    except Exception as e:
        print(f"⚠️  Error al cargar configuración: {e}")
        print("   Ejecuta 'python main.py' primero para verificar que funciona")
        return 1
    
    print("\nConstruyendo zonas...")
    zones = build_zones(cfg)
    print(f"✓ {len(zones)} zonas construidas")
    
    print("\nVerificando datos...")
    print("-" * 80)
    
    # Verificar tarifas
    print("1. Verificando tarifas...")
    tariff_stats = check_zone_tariffs(zones)
    
    # Verificar enforcement
    print("2. Verificando datos de enforcement...")
    enforcement_stats = check_enforcement_data(zones)
    
    # Verificar capacidades ilegales
    print("3. Verificando capacidades ilegales...")
    illegal_capacity_stats = check_illegal_capacity(zones)
    
    # Verificar ocupaciones
    print("4. Verificando ocupaciones por tipología...")
    occupation_stats = check_occupation_by_typology(zones)
    
    # Verificar Fase 2
    print("5. Verificando implementación de Fase 2...")
    phase2_stats = check_phase2_implementation()
    
    # Verificar Fase 3
    print("6. Verificando implementación de Fase 3...")
    phase3_stats = check_phase3_implementation()
    
    print("\nGenerando reporte...")
    output_dir = Path(__file__).parent
    output_path = output_dir / "data_verification_report.txt"
    generate_verification_report(
        tariff_stats,
        enforcement_stats,
        illegal_capacity_stats,
        occupation_stats,
        phase2_stats,
        phase3_stats,
        output_path,
    )
    
    print(f"✓ Reporte guardado en: {output_path}")
    print("\n" + "=" * 80)
    print("VERIFICACIÓN COMPLETADA")
    print("=" * 80)
    print(f"\nRevisa el reporte en: {output_path}")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())

