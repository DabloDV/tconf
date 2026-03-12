# FASE 0: Estado Actual del Sistema - Documentación de Línea Base

## Objetivo

Este documento describe el estado actual del sistema antes de implementar Fase 3 del modelo de decisión. Sirve como referencia para entender qué cambia y qué se mantiene.

## Fecha de Creación

[Se completará al ejecutar los scripts de Fase 0]

---

## 1. Flujo Actual de Decisión

### 1.1. Flujo de Llegadas (`process_arrivals_for_tick`)

**Estado actual:**
1. Se crea un agente con:
   - `vehicle_type`: Muestreado aleatoriamente
   - `parking_class`: Muestreado aleatoriamente (`sample_parking_class()`)
   - `state`: `"searching"`
   - `origin_zone`: Zona de llegada
   - `current_zone`: Zona de llegada

2. Se asigna perfil conductual (si aplica):
   - `assign_agent_cluster_from_params()`: Asigna `profile_label` (cluster)

3. Posible reclasificación inmediata:
   - Con probabilidad `INTRA_RECLASS_PROB`, cambia clase en la misma zona
   - Programa reclasificación para siguiente tick

4. Intento de parqueo inmediato:
   - `park()`: Intenta parquear en la clase asignada
   - Si hay cupo: `state = "parked"`, programa salida
   - Si no hay cupo: Entra a cola, `state = "waiting"`

**Características clave:**
- ❌ **NO** ejecuta Fase 2 (migración) al llegar
- ❌ **NO** ejecuta Fase 3 (decisión ilegal/legal)
- ✅ Asigna clase aleatoriamente
- ✅ Intenta parquear inmediatamente

### 1.2. Flujo desde Cola (`admit_from_queue`)

**Estado actual:**
1. Admisión directa:
   - Revisa cola por orden (FIFO)
   - Si hay cupo libre, parquea

2. Si no hay cupos, opciones:
   - **Reclasificación**: Cambia clase en misma zona
   - **Relocalización**: Migra a otra zona
     - Si tiene perfil: Usa `phase2_migration()` (Fase 2)
     - Si no tiene perfil: Elige zona más cercana

**Características clave:**
- ✅ Fase 2 se ejecuta **solo desde cola**
- ❌ Fase 3 **NO** se ejecuta

---

## 2. Estados del Agente

### Estados Actuales:
- `"searching"`: Buscando parqueo (recién llegado o después de reclasificación)
- `"waiting"`: En cola esperando cupo
- `"moving"`: Migrando a otra zona
- `"parked"`: Estacionado
- `"done"`: Salió del sistema

### Transiciones Actuales:
```
ARRIVAL → "searching"
    ↓
    ├─→ [park() exitoso] → "parked" → [tiempo cumplido] → "done"
    │
    └─→ [park() fallido] → "waiting" (en cola)
            ↓
            ├─→ [cupo disponible] → "parked" → "done"
            │
            ├─→ [reclasificación] → "searching" (misma zona, nueva clase)
            │
            └─→ [relocalización] → "moving" → [llegada a destino] → "searching"
```

---

## 3. Datos Disponibles en las Zonas

### 3.1. Estructura de `Zone`

```python
@dataclass
class Zone:
    id: int
    capacity_by_class_type: dict[str, dict[str, int]]  # {clase: {tipo_veh: capacidad}}
    occupied_by_class_type: dict[str, dict[str, int]]  # {clase: {tipo_veh: ocupación}}
    tariff_by_class: dict[str, Optional[float]]        # {clase: tarifa}
    occ_pct: float  # Ocupación porcentual global
    # ... otros atributos
```

### 3.2. Datos Disponibles

**✅ Disponible:**
- Capacidades por clase y tipo de vehículo
- Ocupaciones por clase y tipo de vehículo
- Tarifas por clase (si están cargadas)
- Ocupación porcentual global (`occ_pct`)

**❌ No Disponible (o no verificado):**
- Ocupación porcentual **por tipología** (solo global)
- Datos de enforcement (probabilidades de control, multas)
- Capacidades ilegales explícitas (solo "Unregulated")

### 3.3. Cálculo de Ocupación

**Actual:**
- `zone.occ_pct`: Ocupación global del hexágono
- Se calcula como: `occupied / capacity` (todas las clases juntas)

**Necesario para Fase 3:**
- Ocupación por tipología: `Occ_i,t = occupied_t / capacity_t`
- Donde `t` es la tipología (ZER, Lote, Ilegal)

---

## 4. Implementación de Fase 2

### 4.1. Funciones Disponibles

**✅ Implementadas:**
- `prob_migrate()`: Calcula probabilidad de migrar
- `attraction_weight()`: Calcula peso de atracción hacia vecinos
- `choose_destination()`: Selecciona destino usando muestreo multinomial
- `phase2_migration()`: Ejecuta flujo completo de Fase 2

### 4.2. Uso Actual

**Dónde se usa:**
- `admit_from_queue()`: Cuando un agente en cola decide relocalizarse
- `decide_profile_based_destination()`: Wrapper que llama a `phase2_migration()`

**Dónde NO se usa:**
- `process_arrivals_for_tick()`: Los agentes NO migran al llegar

### 4.3. Problema Identificado

**Escala de distancia:**
- `attraction_weight()` usa `walking_distance()` que retorna **metros**
- Según documentación, debería usar **cientos de metros**
- Esto puede causar valores incorrectos en los pesos de atracción

---

## 5. Implementación de Fase 3

### 5.1. Estado Actual

**❌ NO IMPLEMENTADA**

No existen las siguientes funciones:
- `calcular_ahorro_y_riesgo()`
- `V_ilegal()`
- `prob_illegal()`
- `fase3_etapa1_legal_vs_ilegal()`
- `util_legal()`
- `fase3_etapa2_elegir_tipologia_legal()`

### 5.2. Datos Necesarios

**Para Fase 3 Etapa 1 (Ilegal vs Legal):**
- ✅ Costo de mejor opción legal (se puede calcular desde tarifas)
- ❌ Costo de opción ilegal (típicamente 0, pero necesita verificación)
- ❌ Probabilidad de control (no disponible)
- ❌ Valor de multa (no disponible)
- ❌ Horas de uso esperadas (se puede estimar desde `stay_time`)

**Para Fase 3 Etapa 2 (ZER vs Lote):**
- ✅ Tarifas por tipología (si están cargadas)
- ✅ Ocupaciones por tipología (se puede calcular)
- ✅ Capacidades por tipología (disponible)
- ❌ Parámetros `tau_t`, `beta_tar`, `beta_occ` (necesitan verificación)

---

## 6. Parámetros del Modelo

### 6.1. Parámetros Cargados

**✅ Disponibles (Fase 2):**
- `a_0`, `a_1`, `a_2`: Parámetros de migración
- `alpha`, `beta`, `gamma`: Parámetros de atracción
- `WTP_k`: Disposición a pagar por cluster

**Carga:**
- `inout/demand_preload.py`: `load_params_model()` carga `parametros_modelo.json`
- Se almacena en `PARAMS` (módulo global)

### 6.2. Parámetros Faltantes

**❌ No verificados (Fase 3):**
- `theta_0`, `theta_1`, `theta_2`: Parámetros de decisión ilegal
- `tau_t`: Preferencia intrínseca por tipología legal
- `beta_tar`, `beta_occ`: Sensibilidades a tarifa y ocupación

**Nota:** Estos parámetros pueden estar en `parametros_modelo.json`, pero no se están usando.

---

## 7. Métricas Actuales

### 7.1. Métricas Recolectadas

**Por zona:**
- `total_arrivals`: Total de llegadas
- `total_enters`: Total de entradas (parqueos exitosos)
- `total_leaves`: Total de salidas
- `max_occupied`: Ocupación máxima
- `avg_occupied`: Ocupación promedio

**Agregadas:**
- Totales por zona
- Promedios globales

### 7.2. Métricas Faltantes

**No se rastrean:**
- Distribución de decisiones (ilegal vs legal)
- Distribución de tipologías legales (ZER vs Lote)
- Tasa de migración al llegar
- Tasa de elección ilegal
- Utilidades calculadas

---

## 8. Archivos Clave

### 8.1. Motor de Simulación
- `core/engine.py`: Loop principal, `simulate()`, `process_arrivals_for_tick()`

### 8.2. Decisiones
- `policies/agent_decision.py`: Fase 2 (migración)
- `policies/admission.py`: Parqueo y admisión desde cola
- `policies/relocation.py`: Relocalizaciones

### 8.3. Configuración
- `config.py`: `Config`, `Zone`, `Agent`
- `main.py`: Configuración inicial, ejecución

---

## 9. Próximos Pasos (Fase 1 en adelante)

1. **Fase 1**: Implementar funciones de Fase 3 (sin integrar)
2. **Fase 2**: Agregar información necesaria a las zonas
3. **Fase 3**: Crear wrapper de decisión completa
4. **Fase 4**: Modo opcional para usar nuevo modelo
5. **Fase 5**: Integrar Fase 2 en llegadas
6. **Fase 6**: Integrar Fase 3 Etapa 1
7. **Fase 7**: Integrar Fase 3 Etapa 2

---

## 10. Notas Importantes

### 10.1. Compatibilidad
- El sistema actual funciona correctamente
- Los cambios deben ser incrementales
- Cada fase debe mantener compatibilidad hacia atrás

### 10.2. Testing
- Usar `tests/phase0_baseline_reference.py` para establecer línea base
- Comparar métricas después de cada fase
- Verificar que no se rompe funcionalidad existente

### 10.3. Documentación
- Actualizar este documento después de cada fase
- Documentar cambios en el flujo
- Explicar nuevas funciones y su uso

---

**Última actualización:** [Fecha de creación de este documento]

