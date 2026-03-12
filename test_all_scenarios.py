#!/usr/bin/env python3
"""
Script wrapper para ejecutar secuencialmente todos los escenarios de prueba.
Copia los archivos de cada escenario a src/, ejecuta la simulación, y restaura los archivos originales.
"""

import subprocess
import shutil
from pathlib import Path
import sys
import os
import re
from datetime import datetime
from typing import Optional

# Configuración
SRC_DIR = Path("src")
SCENARIOS_DIR = Path("test_scenarios/scenarios")
BACKUP_DIR = Path("test_scenarios/backup_original")
MAIN_SCRIPT = "main.py"

# Archivos que se copiarán desde cada escenario
FILES_TO_COPY = [
    "demanda_llegadas_con_perfil_conductual.csv",
    "oferta_tarifas_hexagonos_tipologias.csv",
    "oferta_tarifas_hexagonos.csv",
    "oferta_via_nr.csv",
    "oferta_zer_lote.csv",
    "Output OD Matrix 5 Carro.csv",
    "Output OD Matrix 5 Pie.csv",
    "palanca_controles.csv",
    "tiempos_parqueo.csv",
]

# Lista de casos a probar
CASOS = [
    "caso1_migracion_inmediata",
    "caso2_salida_sistema",
    "caso3_parqueo_directo",
    "caso4_entrada_cola",
    "caso5_migracion_desde_cola",
    "caso6_cambio_ilegal",
    "caso7_cambio_tipologia",
    "caso8_zona_saturada",
    "caso9_solo_ilegal",
    "caso10_solo_una_tipologia",
]

def strip_ansi_codes(text: str) -> str:
    """
    Elimina códigos ANSI (colores, formato) de una cadena de texto.
    Útil para limpiar output antes de guardarlo en archivos de texto.
    """
    # Patrón regex para códigos ANSI: ESC[ seguido de números y letras hasta 'm'
    ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
    return ansi_escape.sub('', text)


def backup_original_files():
    """Hace backup de los archivos originales en src/"""
    print("\n" + "="*70)
    print("HACIENDO BACKUP DE ARCHIVOS ORIGINALES")
    print("="*70)
    
    if not SRC_DIR.exists():
        print(f"ERROR: Directorio {SRC_DIR} no existe")
        return False
    
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    
    backed_up = []
    for filename in FILES_TO_COPY:
        src_file = SRC_DIR / filename
        if src_file.exists():
            backup_file = BACKUP_DIR / filename
            shutil.copy2(src_file, backup_file)
            backed_up.append(filename)
            print(f"  [OK] Backup: {filename}")
        else:
            print(f"  [WARN] No encontrado: {filename} (se creará backup vacío)")
    
    print(f"\n[OK] Backup completado: {len(backed_up)} archivos guardados en {BACKUP_DIR}")
    return True

def restore_original_files():
    """Restaura los archivos originales desde el backup"""
    print("\n" + "="*70)
    print("RESTAURANDO ARCHIVOS ORIGINALES")
    print("="*70)
    
    if not BACKUP_DIR.exists():
        print(f"[WARN] ADVERTENCIA: Directorio de backup {BACKUP_DIR} no existe")
        print("  No se pueden restaurar los archivos originales")
        return False
    
    restored = []
    for filename in FILES_TO_COPY:
        backup_file = BACKUP_DIR / filename
        if backup_file.exists():
            src_file = SRC_DIR / filename
            shutil.copy2(backup_file, src_file)
            restored.append(filename)
            print(f"  [OK] Restaurado: {filename}")
        else:
            print(f"  [WARN] No hay backup de: {filename}")
    
    print(f"\n[OK] Restauración completada: {len(restored)} archivos restaurados")
    return True

def copy_scenario_files(caso: str):
    """Copia los archivos del escenario a src/"""
    scenario_dir = SCENARIOS_DIR / caso
    
    if not scenario_dir.exists():
        print(f"  [ERROR] Directorio {scenario_dir} no existe")
        return False
    
    copied = []
    missing = []
    
    for filename in FILES_TO_COPY:
        scenario_file = scenario_dir / filename
        if scenario_file.exists():
            src_file = SRC_DIR / filename
            shutil.copy2(scenario_file, src_file)
            copied.append(filename)
        else:
            missing.append(filename)
    
    if missing:
        print(f"  [WARN] ADVERTENCIA: Archivos faltantes en escenario: {', '.join(missing)}")
    
    print(f"  [OK] Archivos copiados: {len(copied)}/{len(FILES_TO_COPY)}")
    return len(copied) > 0

def run_simulation(caso: str):
    """Ejecuta la simulación con modo de prueba activado"""
    print(f"\n  {'-'*66}")
    print(f"  Ejecutando simulación para {caso}...")
    print(f"  {'-'*66}\n")
    
    try:
        # Activar modo de prueba
        env = os.environ.copy()
        env["TEST_MODE"] = "1"
        
        # Ejecutar main.py con TEST_MODE=1
        result = subprocess.run(
            [sys.executable, MAIN_SCRIPT],
            cwd=Path.cwd(),
            env=env,  # Pasar variable de entorno
            capture_output=True,  # Capturar output para debugging
            text=True,
            encoding='utf-8',
            errors='replace'  # Reemplazar caracteres problemáticos
        )
        
        # Guardar output en archivo temporal para debugging
        output_file = Path(f"test_output_{caso}.txt")
        with open(output_file, 'w', encoding='utf-8', errors='replace') as f:
            if result.stdout:
                f.write("=== STDOUT ===\n")
                # Limpiar códigos ANSI antes de guardar
                clean_stdout = strip_ansi_codes(result.stdout)
                f.write(clean_stdout)
                # Mostrar últimas 50 líneas (sin limpiar para ver colores en consola)
                lines = result.stdout.split('\n')
                if len(lines) > 50:
                    print("\n... (mostrando últimas 50 líneas del output) ...\n")
                    print('\n'.join(lines[-50:]))
                else:
                    print(result.stdout)
            if result.stderr:
                f.write("\n=== STDERR ===\n")
                # Limpiar códigos ANSI antes de guardar
                clean_stderr = strip_ansi_codes(result.stderr)
                f.write(clean_stderr)
                print(f"\n[WARN] Hay contenido en stderr (ver {output_file} para detalles)")
        
        if result.returncode == 0:
            print(f"\n  [OK] Simulación completada exitosamente para {caso}")
            return True
        else:
            print(f"\n  [ERROR] Simulación falló para {caso} (código: {result.returncode})")
            print(f"  [INFO] Output completo guardado en: {output_file}")
            return False
            
    except Exception as e:
        print(f"\n  [ERROR] EXCEPCIÓN al ejecutar simulación: {e}")
        import traceback
        traceback.print_exc()
        return False

def validate_scenario(caso: str) -> Optional[dict]:
    """Valida los resultados de un escenario"""
    try:
        # Importar aquí para evitar errores si el módulo no existe
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        from test_scenarios.test_validators import TestValidator
        
        validator = TestValidator()
        if not validator.results:
            return {
                "validated": False,
                "error": "No se encontraron resultados de prueba",
                "case": caso
            }
        
        result = validator.validate_case(caso)
        
        return {
            "validated": True,
            "case": caso,
            "passed": result.overall_passed,
            "validations": [
                {
                    "passed": v.passed,
                    "message": v.message,
                    "details": v.details
                }
                for v in result.validations
            ],
            "errors": result.errors,
            "agent_events_count": len(result.agent_events_summary)
        }
    except ImportError as e:
        return {
            "validated": False,
            "error": f"Error importando validadores: {e}",
            "case": caso
        }
    except Exception as e:
        return {
            "validated": False,
            "error": f"Error en validación: {e}",
            "case": caso
        }

def run_single_scenario(caso: str, index: int, total: int):
    """Ejecuta un escenario completo con validación"""
    print("\n" + "="*70)
    print(f"CASO {index}/{total}: {caso.upper()}")
    print("="*70)
    
    # Copiar archivos del escenario
    if not copy_scenario_files(caso):
        print(f"  [ERROR] No se pudieron copiar los archivos. Saltando caso...")
        return {"success": False, "validation": None}
    
    # Ejecutar simulación
    success = run_simulation(caso)
    
    # Validar resultados si la simulación fue exitosa
    validation_result = None
    if success:
        print(f"\n  {'-'*66}")
        print(f"  Validando resultados para {caso}...")
        print(f"  {'-'*66}\n")
        validation_result = validate_scenario(caso)
        
        if validation_result and validation_result.get("validated"):
            passed = validation_result.get("passed", False)
            validations = validation_result.get("validations", [])
            
            if passed:
                passed_count = len([v for v in validations if v.get("passed")])
                print(f"  [OK] Validación EXITOSA: {passed_count}/{len(validations)} verificaciones pasaron")
            else:
                failed_count = len([v for v in validations if not v.get("passed")])
                print(f"  [ERROR] Validación FALLIDA: {failed_count}/{len(validations)} verificaciones fallaron")
                for v in validations:
                    if not v.get("passed"):
                        print(f"    - ❌ {v.get('message', 'Validación falló')}")
            
            if validation_result.get("errors"):
                print(f"  [WARN] Errores encontrados:")
                for error in validation_result.get("errors", []):
                    print(f"    - {error}")
        else:
            error_msg = validation_result.get("error", "Error desconocido") if validation_result else "No se pudo validar"
            print(f"  [WARN] No se pudo validar: {error_msg}")
    
    return {"success": success, "validation": validation_result}

def main():
    """Función principal"""
    # Verificar argumentos de línea de comandos
    caso_especifico = None
    if len(sys.argv) > 1:
        caso_especifico = sys.argv[1]
        if caso_especifico not in CASOS:
            print(f"\n[ERROR] Caso '{caso_especifico}' no válido")
            print(f"Casos disponibles: {', '.join(CASOS)}")
            return 1
    
    casos_a_ejecutar = [caso_especifico] if caso_especifico else CASOS
    
    print("\n" + "="*70)
    print("EJECUTOR SECUENCIAL DE ESCENARIOS DE PRUEBA")
    print("="*70)
    print(f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    if caso_especifico:
        print(f"Modo: Ejecución única - {caso_especifico}")
    else:
        print(f"Modo: Ejecución secuencial de todos los casos")
    print(f"Total de casos: {len(casos_a_ejecutar)}")
    print("="*70)
    
    # Verificar que existen los directorios necesarios
    if not SCENARIOS_DIR.exists():
        print(f"\n[ERROR] Directorio de escenarios no existe: {SCENARIOS_DIR}")
        print("  Ejecuta primero: py generate_test_scenarios.py")
        return 1
    
    if not SRC_DIR.exists():
        print(f"\n[ERROR] Directorio src/ no existe")
        return 1
    
    if not Path(MAIN_SCRIPT).exists():
        print(f"\n[ERROR] Script principal no existe: {MAIN_SCRIPT}")
        return 1
    
    # Hacer backup de archivos originales
    if not backup_original_files():
        print("\n[WARN] ADVERTENCIA: No se pudo hacer backup. ¿Continuar? (s/n): ", end="")
        respuesta = input().strip().lower()
        if respuesta != 's':
            print("Cancelado por el usuario")
            return 1
    
    # Ejecutar cada caso
    resultados = {}
    exit_code = 0
    
    try:
        for i, caso in enumerate(casos_a_ejecutar, 1):
            result = run_single_scenario(caso, i, len(casos_a_ejecutar))
            resultados[caso] = result
            
            if not result.get("success"):
                exit_code = 1
            
            # Pausa opcional entre casos (comentar si no se desea)
            # print("\n  Presiona Enter para continuar con el siguiente caso...")
            # input()
    
    except KeyboardInterrupt:
        print("\n\n[WARN] INTERRUPCIÓN DEL USUARIO")
        print("Restaurando archivos originales...")
        restore_original_files()
        return 1
    
    finally:
        # Restaurar archivos originales
        restore_original_files()
    
    # Resumen final
    print("\n" + "="*70)
    print("RESUMEN DE EJECUCIÓN")
    print("="*70)
    
    exitosos = sum(1 for r in resultados.values() if r.get("success"))
    fallidos = len(resultados) - exitosos
    
    # Contar validaciones
    validaciones_exitosas = 0
    validaciones_totales = 0
    validation_results_dict = {}
    
    for caso, result in resultados.items():
        validation = result.get("validation")
        if validation and validation.get("validated"):
            validation_results_dict[caso] = validation
            validations = validation.get("validations", [])
            validaciones_totales += len(validations)
            validaciones_exitosas += len([v for v in validations if v.get("passed")])
    
    print(f"Total de casos: {len(resultados)}")
    print(f"  [OK] Exitosos: {exitosos}")
    print(f"  [ERROR] Fallidos: {fallidos}")
    print(f"\nValidaciones:")
    print(f"  [OK] Pasaron: {validaciones_exitosas}/{validaciones_totales}")
    print(f"  [ERROR] Fallaron: {validaciones_totales - validaciones_exitosas}/{validaciones_totales}")
    print("\nDetalle por caso:")
    
    for caso, result in resultados.items():
        success = result.get("success", False)
        validation = result.get("validation")
        estado = "[OK]" if success else "[ERROR] FALLÓ"
        
        if validation and validation.get("validated"):
            val_passed = validation.get("passed", False)
            estado_val = "[OK] VALIDADO" if val_passed else "[ERROR] VALIDACIÓN FALLÓ"
            print(f"  {estado} | {estado_val} - {caso}")
        else:
            print(f"  {estado} | [WARN] NO VALIDADO - {caso}")
    
    print("="*70)
    
    # Generar reporte HTML si hay resultados de validación
    if validation_results_dict:
        try:
            from test_scenarios.test_report_generator import generate_html_report
            from test_scenarios.test_validators import CaseValidationResult, ValidationResult
            
            # Convertir dict de validaciones a CaseValidationResult
            case_results = {}
            for caso, val_dict in validation_results_dict.items():
                validations = [
                    ValidationResult(
                        passed=v.get("passed", False),
                        message=v.get("message", ""),
                        details=v.get("details")
                    )
                    for v in val_dict.get("validations", [])
                ]
                case_results[caso] = CaseValidationResult(
                    case_name=caso,
                    overall_passed=val_dict.get("passed", False),
                    validations=validations,
                    agent_events_summary=[],
                    errors=val_dict.get("errors", [])
                )
            
            generate_html_report(case_results)
            print(f"\n[OK] Reporte HTML generado: test_scenarios/reporte_validacion.html")
        except Exception as e:
            print(f"\n[WARN] No se pudo generar reporte HTML: {e}")
            import traceback
            traceback.print_exc()
    
    return exit_code

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ["-h", "--help", "help"]:
        print("""
Uso: py test_all_scenarios.py [caso]

Ejecuta secuencialmente todos los escenarios de prueba o un caso específico.

Argumentos:
  [caso]    (opcional) Nombre del caso a ejecutar. Si se omite, ejecuta todos.

Ejemplos:
  py test_all_scenarios.py                    # Ejecuta todos los casos
  py test_all_scenarios.py caso1_migracion_inmediata  # Ejecuta solo caso 1

Casos disponibles:
""")
        for i, caso in enumerate(CASOS, 1):
            print(f"  {i:2d}. {caso}")
        print("""
Notas:
  - Se hace backup automático de los archivos originales en src/
  - Los archivos se restauran automáticamente al finalizar
  - Si se interrumpe (Ctrl+C), se restauran los archivos antes de salir
""")
        sys.exit(0)
    
    sys.exit(main())

