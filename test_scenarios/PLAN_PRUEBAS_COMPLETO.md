# Plan Completo de Pruebas - Simulador de Estacionamiento

## Estado Actual

### ✅ Implementado
1. **10 casos de prueba básicos** cubriendo:
   - Migración inmediata
   - Salida del sistema
   - Parqueo directo
   - Entrada en cola
   - Migración desde cola
   - Cambio a ilegal
   - Cambio de tipología
   - Zona saturada
   - Solo capacidad ilegal
   - Solo una tipología

2. **Infraestructura básica**:
   - Generación de datos sintéticos (`generate_test_scenarios.py`)
   - Ejecución secuencial (`test_all_scenarios.py`)
   - Documentación de casos (`README.md`)

### ❌ Faltante Crítico

## 1. Sistema de Validación Automática

### 1.1 Problema Actual
- Los casos se ejecutan pero **no se valida automáticamente** si los resultados son correctos
- Requiere revisión manual de logs/consola
- No hay comparación con resultados esperados

### 1.2 Solución Propuesta
Crear un módulo `test_validators.py` que:

```python
# Estructura propuesta
class TestValidator:
    def validate_case1_migracion_inmediata(self, agent_events, agents, scheduled_relocs):
        """Valida que el agente migre inmediatamente"""
        # Verificaciones:
        # 1. Agente tiene state == "migrating" inmediatamente
        # 2. Evento MIGRATE_IMMEDIATE registrado
        # 3. scheduled_relocs contiene migración a zona 9994
        # 4. No hay eventos QUEUE o ENTER antes de migrar
        pass
    
    def validate_case2_salida_sistema(self, agent_events, agents):
        """Valida que el agente salga del sistema"""
        # Verificaciones:
        # 1. Agente tiene state == "exiting"
        # 2. exit_reason == "no_valid_neighbors_with_capacity"
        # 3. Evento EXIT registrado
        pass
    
    # ... validadores para cada caso
```

### 1.3 Verificaciones por Caso

| Caso | Verificaciones Clave |
|------|---------------------|
| Caso 1: Migración Inmediata | - `state == "migrating"` en tick de llegada<br>- Evento `MIGRATE_IMMEDIATE`<br>- `scheduled_relocs` contiene destino 9994<br>- NO hay `QUEUE` o `ENTER` antes |
| Caso 2: Salida Sistema | - `state == "exiting"`<br>- `exit_reason == "no_valid_neighbors_with_capacity"`<br>- Evento `EXIT` |
| Caso 3: Parqueo Directo | - `state == "parked"` inmediatamente<br>- Evento `ENTER`<br>- NO hay `QUEUE` |
| Caso 4: Entrada Cola | - Primeros 2 agentes: `state == "parked"`<br>- Agentes 3-5: `state == "waiting"`<br>- Eventos `QUEUE` para agentes 3-5 |
| Caso 5: Migración desde Cola | - Agente entra en cola inicialmente<br>- Después re-evalúa y migra<br>- `outcome.migrated == True`<br>- Destino: zona 9994 |
| Caso 6: Cambio a Ilegal | - Agente entra en cola<br>- Re-evalúa y elige ilegal<br>- `parking_class == "Unregulated"`<br>- Evento `RECLASS` |
| Caso 7: Cambio Tipología | - Agente entra en cola<br>- Re-evalúa y cambia de ZER a OffStreet<br>- `parking_class == "OffStreet"` |
| Caso 8: Zona Saturada | - Primer agente: `state == "parked"`<br>- Segundo agente: `state == "waiting"`<br>- Ocupación zona = 100% |
| Caso 9: Solo Ilegal | - Agente no puede parquear legalmente<br>- Puede elegir ilegal<br>- Si elige: `parking_class == "Unregulated"` |
| Caso 10: Solo Una Tipología | - Solo puede elegir ZER<br>- `parking_class == "ZER"` |

## 2. Casos de Prueba Adicionales

### 2.1 Casos Faltantes Críticos

#### Caso 11: Reclasificación en Misma Zona
**Objetivo:** Verificar que `INTRA_RECLASS_PROB` funciona correctamente

- **Zona 9988:** Con capacidad en múltiples clases (ZER y OffStreet)
- **Demanda:** 1 agente Auto en zona 9988, franja 0800
- **Configuración:** `INTRA_RECLASS_PROB = 1.0` (forzar reclasificación)

**Verificaciones esperadas:**
- Agente llega con clase inicial (ej: ZER)
- Con probabilidad `INTRA_RECLASS_PROB`, cambia de clase
- Evento `RECLASS` registrado
- `reclass_attempts` incrementado
- Agente intenta parquear en nueva clase

#### Caso 12: Múltiples Tipos de Vehículo
**Objetivo:** Verificar comportamiento con Moto vs Auto

- **Zona 9987:** Con capacidad para ambos tipos
- **Demanda:** 1 Auto + 1 Moto en zona 9987, franja 0800

**Verificaciones esperadas:**
- Ambos agentes pueden parquear
- Capacidades se calculan correctamente por tipo
- Eventos registrados con `vehicle_type` correcto

#### Caso 13: Diferentes Clusters Conductuales
**Objetivo:** Verificar que diferentes clusters toman decisiones diferentes

- **Zona 9986:** Con capacidad y múltiples opciones de migración
- **Demanda:** 1 agente CLUSTER_0 + 1 agente CLUSTER_1 en zona 9986

**Verificaciones esperadas:**
- Agentes con diferentes clusters pueden tomar decisiones diferentes
- Parámetros de cluster se aplican correctamente

#### Caso 14: Salida de Agentes (Leave)
**Objetivo:** Verificar que agentes salen correctamente cuando terminan de parquear

- **Zona 9985:** Con capacidad
- **Demanda:** 1 agente con `stay_time = 5 minutos` en zona 9985, franja 0800

**Verificaciones esperadas:**
- Agente parquea en tick 0
- Agente sale en tick 5
- Evento `LEAVE` registrado
- Cupo se libera correctamente
- `state == "done"` después de salir

#### Caso 15: Migración Múltiple
**Objetivo:** Verificar que un agente puede migrar varias veces

- **Zona 9984:** Sin capacidad
- **Zona 9983:** Sin capacidad
- **Zona 9982:** Con capacidad
- **Demanda:** 1 agente en zona 9984, franja 0800

**Verificaciones esperadas:**
- Agente migra de 9984 → 9983
- Agente migra de 9983 → 9982
- `reloc_hops` incrementado correctamente
- Eventos `MIGRATE_IMMEDIATE` o `RELOCATE` registrados

#### Caso 16: Alternativa 4 Activada
**Objetivo:** Verificar comportamiento con `USE_ALTERNATIVE_4_ARRIVAL = True`

- **Zona 9981:** Con capacidad en múltiples clases
- **Configuración:** `USE_ALTERNATIVE_4_ARRIVAL = True`
- **Demanda:** 1 agente en zona 9981

**Verificaciones esperadas:**
- Agente NO tiene `parking_class` inicial
- `decision_tree_tick_optimized` se ejecuta inmediatamente
- Agente solo entra en cola si clase elegida tiene capacidad pero está llena

#### Caso 17: Alternativa 4 Desactivada (Baseline)
**Objetivo:** Comparar con flujo tradicional

- **Zona 9980:** Misma configuración que Caso 16
- **Configuración:** `USE_ALTERNATIVE_4_ARRIVAL = False`
- **Demanda:** 1 agente en zona 9980

**Verificaciones esperadas:**
- Agente tiene `parking_class` inicial (aleatorio)
- Flujo tradicional se ejecuta
- Comparar resultados con Caso 16

## 3. Sistema de Reportes Automáticos

### 3.1 Estructura de Reporte
Crear `test_report_generator.py` que genere reportes HTML/JSON con:

```python
class TestReport:
    def generate_html_report(self, test_results):
        """Genera reporte HTML con:
        - Resumen ejecutivo (total, exitosos, fallidos)
        - Detalle por caso:
          - Estado (✓/✗)
          - Verificaciones pasadas/fallidas
          - Eventos registrados
          - Estados finales de agentes
          - Tiempo de ejecución
        - Gráficos de cobertura
        - Comparación con ejecuciones anteriores
        """
        pass
```

### 3.2 Información por Caso
- **Estado:** ✓ Exitoso / ✗ Fallido / ⚠ Advertencias
- **Verificaciones:**
  - Lista de verificaciones pasadas
  - Lista de verificaciones fallidas (con detalles)
- **Eventos registrados:** Tabla con todos los eventos del caso
- **Estados finales:** Estados de todos los agentes al final
- **Métricas:**
  - Tiempo de ejecución
  - Número de agentes procesados
  - Número de eventos registrados

## 4. Verificación de Eventos

### 4.1 Eventos Esperados por Caso
Cada caso debe definir eventos esperados:

```python
EXPECTED_EVENTS = {
    "caso1_migracion_inmediata": [
        {"event": "ARRIVE", "state": "searching"},
        {"event": "MIGRATE_IMMEDIATE", "state": "migrating"},
        # NO debe haber: QUEUE, ENTER antes de MIGRATE_IMMEDIATE
    ],
    "caso2_salida_sistema": [
        {"event": "ARRIVE", "state": "searching"},
        {"event": "EXIT", "state": "exiting"},
    ],
    # ...
}
```

### 4.2 Validación de Secuencia
- Verificar que eventos ocurren en orden correcto
- Verificar que eventos NO esperados no ocurren
- Verificar timestamps de eventos

## 5. Métricas de Cobertura

### 5.1 Cobertura de Estados
- ¿Qué estados de agente se están probando?
- ¿Qué transiciones de estado se están probando?

### 5.2 Cobertura de Eventos
- ¿Qué eventos se están probando?
- ¿Qué combinaciones de eventos se están probando?

### 5.3 Cobertura de Código
- ¿Qué funciones se están ejecutando?
- ¿Qué ramas de código se están probando?

## 6. Plan de Implementación

### Fase 1: Validación Básica (Prioridad Alta)
1. ✅ Crear `test_validators.py` con validadores para casos 1-10
2. ✅ Integrar validación en `test_all_scenarios.py`
3. ✅ Generar reportes básicos de éxito/fallo

### Fase 2: Casos Adicionales (Prioridad Media)
1. ✅ Agregar casos 11-17 a `generate_test_scenarios.py`
2. ✅ Crear validadores para casos nuevos
3. ✅ Actualizar documentación

### Fase 3: Reportes Avanzados (Prioridad Media)
1. ✅ Generador de reportes HTML detallados
2. ✅ Comparación con ejecuciones anteriores
3. ✅ Gráficos de cobertura

### Fase 4: Métricas y Análisis (Prioridad Baja)
1. ✅ Cobertura de código
2. ✅ Análisis de rendimiento
3. ✅ Detección de regresiones

## 7. Checklist de Completitud

### Validación
- [ ] Validadores implementados para todos los casos
- [ ] Verificación automática de estados
- [ ] Verificación automática de eventos
- [ ] Verificación automática de secuencias

### Casos de Prueba
- [ ] Casos 1-10 implementados y validados
- [ ] Casos 11-17 implementados
- [ ] Casos adicionales según necesidades

### Reportes
- [ ] Reportes HTML generados automáticamente
- [ ] Comparación con ejecuciones anteriores
- [ ] Métricas de cobertura

### Documentación
- [ ] README actualizado con nuevos casos
- [ ] Guía de uso de validadores
- [ ] Guía de interpretación de reportes

## 8. Próximos Pasos Inmediatos

1. **Implementar validadores básicos** para casos 1-10
2. **Integrar validación** en `test_all_scenarios.py`
3. **Generar reportes básicos** de éxito/fallo
4. **Agregar casos 11-14** (los más críticos)

---

**Última actualización:** 2025-12-17
**Estado:** Plan propuesto, pendiente de implementación





