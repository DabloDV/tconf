# Arquitectura de Validación - Sin Contaminar Código de Producción

## Principio Fundamental

**Los validadores NO deben modificar el código de producción. Solo leen resultados después de la simulación.**

## Arquitectura Propuesta

### 1. Separación Clara de Responsabilidades

```
┌─────────────────────────────────────┐
│   CÓDIGO DE PRODUCCIÓN              │
│   (main.py, core/, policies/, etc.) │
│                                     │
│   ✓ Ejecuta simulación              │
│   ✓ Genera agent_events             │
│   ✓ Exporta resultados (opcional)   │
└─────────────────────────────────────┘
                    │
                    │ (lee resultados)
                    ▼
┌─────────────────────────────────────┐
│   CÓDIGO DE PRUEBAS                  │
│   (test_scenarios/)                  │
│                                     │
│   ✓ test_validators.py              │
│   ✓ test_all_scenarios.py           │
│   ✓ Solo lee, nunca modifica        │
└─────────────────────────────────────┘
```

### 2. Flujo de Validación

```
1. test_all_scenarios.py ejecuta main.py (subprocess)
   ↓
2. main.py ejecuta simulación normalmente
   ↓
3. main.py exporta resultados a archivo temporal (solo si TEST_MODE=True)
   ↓
4. test_all_scenarios.py lee archivo temporal
   ↓
5. test_validators.py valida resultados (solo lectura)
   ↓
6. Se genera reporte de validación
```

### 3. Implementación Sin Contaminación

#### Opción A: Exportación Condicional (RECOMENDADA)

**En `main.py` (mínimo cambio):**
```python
# Al final de run_simulation(), solo si TEST_MODE está activo
if os.getenv("TEST_MODE") == "1":
    # Exportar resultados a archivo temporal
    import json
    import pickle
    
    test_results = {
        "agent_events": agent_events.copy(),  # Copia, no referencia
        "agents_final": {aid: {
            "state": a.state,
            "parking_class": a.parking_class,
            # ... solo datos necesarios
        } for aid, a in agents.items()},
        "scheduled_relocs": dict(scheduled_relocs),  # Copia
    }
    
    with open("test_results_temp.pkl", "wb") as f:
        pickle.dump(test_results, f)
```

**Ventajas:**
- ✅ Solo se activa con variable de entorno `TEST_MODE=1`
- ✅ No afecta ejecución normal
- ✅ Código de producción permanece limpio
- ✅ Validadores completamente separados

#### Opción B: Archivo de Resultados Estándar

**En `main.py` (sin cambios):**
- Ya exporta `agent_events` a CSV opcionalmente
- Los validadores leen el CSV

**Ventajas:**
- ✅ Cero cambios en código de producción
- ✅ Usa infraestructura existente

**Desventajas:**
- ⚠️ CSV puede no tener toda la información necesaria
- ⚠️ Requiere parsear CSV

### 4. Estructura de Validadores

```python
# test_scenarios/test_validators.py
# Módulo completamente independiente, solo lectura

from typing import Dict, List, Optional
import pickle
import os

class TestValidator:
    """Validador de resultados de pruebas. Solo lectura."""
    
    def __init__(self, test_results_path: str = "test_results_temp.pkl"):
        self.results = self._load_results(test_results_path)
    
    def _load_results(self, path: str) -> Dict:
        """Carga resultados de simulación. Solo lectura."""
        if not os.path.exists(path):
            return {}
        with open(path, "rb") as f:
            return pickle.load(f)
    
    def validate_case1_migracion_inmediata(self) -> Dict[str, bool]:
        """Valida Caso 1. Solo lee datos, no modifica nada."""
        agent_events = self.results.get("agent_events", [])
        
        # Buscar agente en zona 9999
        agent_9999 = [e for e in agent_events 
                     if e.get("zone") == 9999]
        
        validations = {
            "migrated_immediately": False,
            "event_migrate_immediate": False,
            "no_queue_before_migrate": True,
            "destination_9994": False,
        }
        
        # Validaciones (solo lectura)
        # ...
        
        return validations
```

### 5. Integración en test_all_scenarios.py

```python
# test_all_scenarios.py
import os

def run_simulation(caso: str):
    """Ejecuta simulación con modo de prueba activado."""
    # Activar modo de prueba
    env = os.environ.copy()
    env["TEST_MODE"] = "1"
    
    result = subprocess.run(
        [sys.executable, MAIN_SCRIPT],
        env=env,  # Pasar variable de entorno
        # ...
    )
    
    # Después de ejecución, validar
    if result.returncode == 0:
        from test_validators import TestValidator
        validator = TestValidator()
        results = validator.validate_case(caso)
        return results
```

## Comparación de Opciones

| Aspecto | Opción A (Exportación Condicional) | Opción B (CSV Existente) |
|--------|-----------------------------------|-------------------------|
| **Cambios en producción** | Mínimos (1 bloque condicional) | Ninguno |
| **Completitud de datos** | ✅ Completo | ⚠️ Limitado a CSV |
| **Separación** | ✅ Total | ✅ Total |
| **Facilidad de implementación** | ✅ Fácil | ✅ Muy fácil |
| **Rendimiento** | ✅ Rápido (pickle) | ⚠️ Más lento (parse CSV) |

## Recomendación Final

**Usar Opción A (Exportación Condicional)** porque:
1. ✅ Cambio mínimo en código de producción (solo 1 bloque condicional)
2. ✅ Solo se activa con variable de entorno
3. ✅ Datos completos disponibles
4. ✅ Validadores completamente separados
5. ✅ No afecta ejecución normal

## Estructura de Archivos

```
test_scenarios/
├── test_validators.py          # Validadores (solo lectura)
├── test_all_scenarios.py       # Ejecutor (modificado para validar)
├── test_report_generator.py    # Generador de reportes
└── results/                    # Resultados de pruebas
    ├── caso1_results.pkl
    ├── caso2_results.pkl
    └── ...
```

## Garantías de No Contaminación

1. ✅ **Validadores solo leen**: No modifican `agent_events`, `agents`, ni ningún estado
2. ✅ **Exportación condicional**: Solo se activa con `TEST_MODE=1`
3. ✅ **Separación física**: Validadores en `test_scenarios/`, no en código principal
4. ✅ **Sin dependencias circulares**: Validadores no importan código de producción
5. ✅ **Ejecución normal intacta**: Sin `TEST_MODE`, todo funciona igual

## Ejemplo de Uso

```bash
# Ejecución normal (sin validación)
py main.py

# Ejecución con validación (para pruebas)
TEST_MODE=1 py test_all_scenarios.py
```

---

**Conclusión:** La validación puede implementarse sin contaminar el código de producción, usando exportación condicional y validadores completamente separados que solo leen resultados.





