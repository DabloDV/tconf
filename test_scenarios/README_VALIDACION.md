# Sistema de Validación Automática - Guía de Uso

## Estado de Implementación

### ✅ Completado
- **test_validators.py**: Validadores para casos 1-4 implementados
- **Exportación condicional**: `main.py` y `engine.py` exportan datos cuando `TEST_MODE=1`
- **Integración**: `test_all_scenarios.py` ejecuta validación después de cada simulación
- **Generador de reportes**: `test_report_generator.py` crea reportes HTML automáticos

### ⏳ Pendiente
- Validadores para casos 5-10
- Validadores para casos 11-17 (cuando se implementen)

## Uso

### Ejecutar Pruebas con Validación

```bash
# Ejecutar todos los casos con validación automática
py test_all_scenarios.py

# Ejecutar un caso específico
py test_all_scenarios.py caso1_migracion_inmediata
```

### Qué Hace el Sistema

1. **Ejecuta simulación** con `TEST_MODE=1` activado
2. **Exporta resultados** a `test_results_temp.pkl`:
   - `agent_events`: Todos los eventos registrados
   - `agents_final`: Estados finales de agentes
   - `scheduled_relocs`: Migraciones programadas
   - `departures_at`: Salidas programadas
   - `zones_final`: Estados finales de zonas (colas, ocupación)
3. **Valida resultados** usando validadores específicos por caso
4. **Genera reporte HTML** con resultados detallados

### Estructura de Datos Exportados

```python
test_results = {
    "agent_events": [
        {
            "time_min": int,
            "agent_id": int,
            "zone": int,
            "state": str,
            "event": str,
            "vehicle_type": str,
            "parking_class": str,
            "origin_zone": Optional[int],
            "new_zone": Optional[int],
        },
        ...
    ],
    "agents_final": {
        agent_id: {
            "state": str,
            "parking_class": str,
            "vehicle_type": str,
            "exit_reason": Optional[str],
            "origin_zone": Optional[int],
            "target_zone": Optional[int],
        },
        ...
    },
    "scheduled_relocs": {
        tick: [(agent_id, dest_zone, origin_zone), ...],
        ...
    },
    "departures_at": {
        tick: [(agent_id, zone_id), ...],
        ...
    },
    "zones_final": {
        zone_id: {
            "queue": [agent_id, ...],
            "occupancy": {...},
        },
        ...
    },
}
```

## Validadores Implementados

### Caso 1: Migración Inmediata
- ✅ Agente migra inmediatamente en tick de llegada
- ✅ Evento MIGRATE_IMMEDIATE registrado
- ✅ scheduled_relocs contiene migración a zona 9994
- ✅ NO hay eventos QUEUE o ENTER antes de migrar

### Caso 2: Salida del Sistema
- ✅ Agente tiene state == "exiting"
- ✅ exit_reason == "no_valid_neighbors_with_capacity"
- ✅ Evento EXIT registrado
- ✅ Agente programado en departures_at

### Caso 3: Parqueo Directo
- ✅ Agente parquea inmediatamente
- ✅ Evento ENTER registrado
- ✅ NO hay eventos QUEUE
- ✅ Agente NO está en cola

### Caso 4: Entrada en Cola
- ✅ Primeros 2 agentes parquean
- ✅ Agentes 3-5 entran en cola
- ✅ Eventos QUEUE registrados
- ✅ Agentes están en zone.queue

## Agregar Nuevos Validadores

Para agregar un validador para un nuevo caso:

1. **Crear método en TestValidator**:
```python
def validate_caseN_nombre(self) -> CaseValidationResult:
    """Valida Caso N: Descripción"""
    case_name = "casoN_nombre"
    validations = []
    errors = []
    
    agent_events = self.get_agent_events()
    # ... validaciones específicas ...
    
    return CaseValidationResult(
        case_name=case_name,
        overall_passed=all(v.passed for v in validations),
        validations=validations,
        agent_events_summary=[],
        errors=errors
    )
```

2. **Agregar al case_map en validate_case()**:
```python
case_map = {
    ...
    "casoN_nombre": self.validate_caseN_nombre,
}
```

## Reportes Generados

El sistema genera automáticamente `test_scenarios/reporte_validacion.html` con:
- Resumen ejecutivo (total, exitosos, fallidos)
- Detalle por caso con verificaciones pasadas/fallidas
- Errores encontrados
- Eventos registrados

## Notas Importantes

- **No contamina código de producción**: Solo se activa con `TEST_MODE=1`
- **Solo lectura**: Los validadores solo leen resultados, no modifican nada
- **Archivo temporal**: `test_results_temp.pkl` se sobrescribe en cada ejecución
- **Compatibilidad**: Si no hay validador para un caso, se marca como "no implementado"





