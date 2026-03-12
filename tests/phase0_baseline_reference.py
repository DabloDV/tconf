"""
FASE 0: Script de Referencia - Línea Base del Sistema Actual

Este script ejecuta la simulación con la configuración actual y guarda
métricas de referencia para comparar con versiones futuras.

OBJETIVO:
- Establecer una línea base de comportamiento
- Documentar métricas esperadas
- Permitir comparación después de implementar Fase 3

USO:
    python tests/phase0_baseline_reference.py

SALIDA:
    - tests/baseline_metrics.json: Métricas agregadas
    - tests/baseline_summary.txt: Resumen ejecutivo
"""

import sys
from pathlib import Path
import json
import time
from datetime import datetime

# Agregar raíz del proyecto al path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from main import run_simulation
from config import Config


def collect_baseline_metrics(metrics, summary, exec_time, ticks):
    """
    Recolecta métricas clave de la simulación para establecer línea base.
    
    Args:
        metrics: Diccionario de métricas por zona y tick
        summary: Lista de resúmenes por zona (retornado por aggregate_hour)
        exec_time: Tiempo de ejecución en segundos
        ticks: Lista de ticks procesados
    
    Returns:
        dict: Métricas de referencia estructuradas
    """
    baseline = {
        "timestamp": datetime.now().isoformat(),
        "execution_time_seconds": exec_time,
        "summary": {
            "total_zones": len(summary) if isinstance(summary, list) else 0,
            "total_ticks": len(ticks) if ticks else 0,
            "total_agents": 0,  # Se calculará desde métricas
        },
        "zones_summary": [],
        "aggregate_stats": {
            "total_arrivals": 0,
            "total_enters": 0,
            "total_leaves": 0,
            "max_occupation": 0,
            "avg_occupation": 0.0,
        },
        "distribution_by_class": {},
        "distribution_by_vehicle_type": {},
    }
    
    # Procesar resumen por zona
    # summary es una lista de diccionarios, cada uno con datos de una zona
    if isinstance(summary, list):
        total_enters = 0
        total_leaves = 0
        max_occ = 0
        total_occ = 0.0
        zone_count = 0
        
        # Calcular distribución por clase desde métricas
        distribution_by_class = {}
        distribution_by_vehicle_type = {}
        
        for zone_data in summary:
            zone_id = zone_data.get("zone", zone_data.get("zone_id", "unknown"))
            enters = zone_data.get("served", zone_data.get("total_enters", 0))
            leaves = zone_data.get("finished", zone_data.get("total_leaves", 0))
            max_occupied = zone_data.get("max_occ", zone_data.get("max_occupied", 0))
            avg_occupied = zone_data.get("avg_occ", zone_data.get("avg_occupied", 0.0))
            capacity = zone_data.get("capacity", 0)
            
            # Calcular llegadas desde métricas
            arrivals = 0
            if zone_id in metrics:
                arrivals = sum(metrics[zone_id].get("arrivals", []))
            
            baseline["zones_summary"].append({
                "zone_id": zone_id,
                "capacity": capacity,
                "max_occupied": max_occupied,
                "avg_occupied": avg_occupied,
                "total_arrivals": arrivals,
                "total_enters": enters,
                "total_leaves": leaves,
            })
            
            total_enters += enters
            total_leaves += leaves
            max_occ = max(max_occ, max_occupied)
            total_occ += avg_occupied
            zone_count += 1
            
            # Acumular distribución por clase desde métricas
            if zone_id in metrics:
                for key in metrics[zone_id].keys():
                    if key.startswith("occCLS_"):
                        class_name = key.replace("occCLS_", "")
                        if class_name not in distribution_by_class:
                            distribution_by_class[class_name] = 0
                        # Sumar ocupación máxima de esta clase en esta zona
                        class_occ = metrics[zone_id][key]
                        if class_occ:
                            distribution_by_class[class_name] += max(class_occ)
                    
                    if key.startswith("occ_"):
                        vehicle_type = key.replace("occ_", "")
                        if vehicle_type not in distribution_by_vehicle_type:
                            distribution_by_vehicle_type[vehicle_type] = 0
                        # Sumar ocupación máxima de este tipo en esta zona
                        veh_occ = metrics[zone_id][key]
                        if veh_occ:
                            distribution_by_vehicle_type[vehicle_type] += max(veh_occ)
        
        # Calcular total de llegadas desde métricas
        total_arrivals = 0
        for zone_metrics in metrics.values():
            total_arrivals += sum(zone_metrics.get("arrivals", []))
        
        baseline["summary"]["total_agents"] = total_arrivals
        baseline["aggregate_stats"] = {
            "total_arrivals": total_arrivals,
            "total_enters": total_enters,
            "total_leaves": total_leaves,
            "max_occupation": max_occ,
            "avg_occupation": total_occ / zone_count if zone_count > 0 else 0.0,
        }
        baseline["distribution_by_class"] = distribution_by_class
        baseline["distribution_by_vehicle_type"] = distribution_by_vehicle_type
    
    return baseline


def generate_summary_report(baseline, output_path):
    """
    Genera un reporte de texto legible con el resumen de la línea base.
    
    Args:
        baseline: Diccionario con métricas de referencia
        output_path: Ruta donde guardar el reporte
    """
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write("=" * 80 + "\n")
        f.write("LÍNEA BASE DE REFERENCIA - SIMULACIÓN ACTUAL\n")
        f.write("=" * 80 + "\n\n")
        
        f.write(f"Fecha de ejecución: {baseline['timestamp']}\n")
        f.write(f"Tiempo de ejecución: {baseline['execution_time_seconds']:.3f} segundos\n\n")
        
        f.write("RESUMEN GENERAL\n")
        f.write("-" * 80 + "\n")
        summary = baseline["summary"]
        f.write(f"Zonas totales: {summary['total_zones']}\n")
        f.write(f"Ticks procesados: {summary['total_ticks']}\n")
        f.write(f"Agentes totales: {summary['total_agents']}\n\n")
        
        f.write("ESTADÍSTICAS AGREGADAS\n")
        f.write("-" * 80 + "\n")
        stats = baseline["aggregate_stats"]
        f.write(f"Total llegadas: {stats['total_arrivals']}\n")
        f.write(f"Total entradas: {stats['total_enters']}\n")
        f.write(f"Total salidas: {stats['total_leaves']}\n")
        f.write(f"Ocupación máxima: {stats['max_occupation']}\n")
        f.write(f"Ocupación promedio: {stats['avg_occupation']:.2f}\n\n")
        
        # Distribución por clase
        if "distribution_by_class" in baseline:
            f.write("DISTRIBUCIÓN POR CLASE DE PARQUEO\n")
            f.write("-" * 80 + "\n")
            for cls, count in sorted(baseline["distribution_by_class"].items()):
                f.write(f"  {cls}: {count} cupos ocupados (máximo)\n")
            f.write("\n")
        
        # Distribución por tipo de vehículo
        if "distribution_by_vehicle_type" in baseline:
            f.write("DISTRIBUCIÓN POR TIPO DE VEHÍCULO\n")
            f.write("-" * 80 + "\n")
            for vt, count in sorted(baseline["distribution_by_vehicle_type"].items()):
                f.write(f"  {vt}: {count} vehículos (máximo)\n")
            f.write("\n")
        
        f.write("RESUMEN POR ZONA (primeras 10)\n")
        f.write("-" * 80 + "\n")
        f.write(f"{'Zona':<10} {'Capacidad':<12} {'Max Ocup':<12} {'Avg Ocup':<12} "
                f"{'Llegadas':<12} {'Entradas':<12} {'Salidas':<12}\n")
        f.write("-" * 80 + "\n")
        
        for zone_data in baseline["zones_summary"][:10]:
            f.write(f"{str(zone_data['zone_id']):<10} "
                   f"{zone_data['capacity']:<12} "
                   f"{zone_data['max_occupied']:<12} "
                   f"{zone_data['avg_occupied']:<12.2f} "
                   f"{zone_data['total_arrivals']:<12} "
                   f"{zone_data['total_enters']:<12} "
                   f"{zone_data['total_leaves']:<12}\n")
        
        if len(baseline["zones_summary"]) > 10:
            f.write(f"\n... y {len(baseline['zones_summary']) - 10} zonas más\n")
        
        if len(baseline["zones_summary"]) > 10:
            f.write(f"\n... y {len(baseline['zones_summary']) - 10} zonas más\n")
        
        f.write("\n" + "=" * 80 + "\n")
        f.write("NOTAS\n")
        f.write("=" * 80 + "\n")
        f.write("- Esta línea base representa el comportamiento ACTUAL del sistema\n")
        f.write("- Las métricas se usarán para comparar después de implementar Fase 3\n")
        f.write("- Si cambias parámetros de simulación, regenera esta línea base\n")


def main():
    """
    Función principal: ejecuta simulación y guarda línea base.
    """
    print("=" * 80)
    print("FASE 0: Estableciendo Línea Base de Referencia")
    print("=" * 80)
    print("\nEste script ejecutará la simulación actual y guardará métricas")
    print("de referencia para comparar con versiones futuras.\n")
    
    # Crear directorio de salida si no existe
    output_dir = Path(__file__).parent
    output_dir.mkdir(exist_ok=True)
    
    print("Ejecutando simulación...")
    print("-" * 80)
    
    try:
        # Importar main.py para acceder a cfg y run_simulation
        import main
        
        # Verificar que cfg existe (se carga al importar main.py)
        if not hasattr(main, 'cfg'):
            print("⚠️  ERROR: No se encontró 'cfg' en main.py")
            print("   Esto puede ocurrir si main.py no carga la configuración correctamente.")
            print("   Verifica que main.py define 'cfg' a nivel de módulo.")
            return 1
        
        print(f"✓ Configuración cargada:")
        print(f"   - Zonas: {len(main.cfg.capacity)}")
        print(f"   - Duración: {main.cfg.SIM_DURATION_MIN} minutos")
        print(f"   - Tick: {main.cfg.TICK_MIN} minutos")
        
        # Ejecutar simulación
        print("\nEjecutando simulación...")
        ticks_df, agents_df, metrics, summary, exec_time = main.run_simulation(
            export_csv=False,
            fill_until_end=False
        )
        
        print(f"\n✓ Simulación completada en {exec_time:.3f} segundos")
        
        # Recolectar métricas de referencia
        print("\nRecolectando métricas de referencia...")
        baseline = collect_baseline_metrics(metrics, summary, exec_time, ticks)
        
        # Guardar métricas en JSON
        json_path = output_dir / "baseline_metrics.json"
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(baseline, f, indent=2, ensure_ascii=False)
        print(f"✓ Métricas guardadas en: {json_path}")
        
        # Generar reporte de texto
        txt_path = output_dir / "baseline_summary.txt"
        generate_summary_report(baseline, txt_path)
        print(f"✓ Reporte guardado en: {txt_path}")
        
        print("\n" + "=" * 80)
        print("LÍNEA BASE ESTABLECIDA EXITOSAMENTE")
        print("=" * 80)
        print(f"\nResumen:")
        print(f"  - Zonas: {baseline['summary']['total_zones']}")
        print(f"  - Agentes: {baseline['summary']['total_agents']}")
        print(f"  - Ticks: {baseline['summary']['total_ticks']}")
        print(f"  - Llegadas totales: {baseline['aggregate_stats']['total_arrivals']}")
        print(f"  - Entradas totales: {baseline['aggregate_stats']['total_enters']}")
        print(f"  - Ocupación máxima: {baseline['aggregate_stats']['max_occupation']}")
        print(f"\nArchivos generados:")
        print(f"  - {json_path}")
        print(f"  - {txt_path}")
        
    except Exception as e:
        print(f"\n✗ ERROR al ejecutar simulación: {e}")
        import traceback
        traceback.print_exc()
        return 1
    
    return 0


if __name__ == "__main__":
    sys.exit(main())

