# FASE 0: Estado Actual y Próximos Pasos

## 📊 Resumen de lo realizado

### ✅ Documentación creada

1. **`docs/FASE0_EXPLICACION.md`**
   - Explicación detallada de qué es la Fase 0
   - Por qué es importante
   - Qué vamos a hacer en cada paso
   - Qué información obtendremos
   - Cómo usaremos esa información

2. **`docs/PHASE0_RESUMEN_EJECUCION.md`**
   - Resumen de ejecución
   - Pasos para completar Fase 0
   - Problemas potenciales y soluciones
   - Interpretación de resultados
   - Checklist de Fase 0

3. **`docs/PHASE0_ESTADO_ACTUAL.md`** (este documento)
   - Estado actual del trabajo
   - Próximos pasos inmediatos

### ✅ Scripts preparados y ajustados

1. **`tests/phase0_baseline_reference.py`**
   - ✅ Ajustado para trabajar con estructura real de `summary`
   - ✅ Agregado cálculo de distribución por clase y tipo de vehículo
   - ✅ Mejorado reporte de texto
   - ⚠️ Pendiente: Ejecutar después de instalar dependencias

2. **`tests/phase0_data_verification.py`**
   - ✅ Ya existía y está funcional
   - ⚠️ Pendiente: Ejecutar para verificar datos

---

## 🎯 Objetivo de la Fase 0

Establecer una **línea base de referencia** del comportamiento actual antes de implementar Fase 3. Esto nos permitirá:

1. **Comparar** comportamiento antes y después
2. **Validar** que el sistema funciona antes de modificarlo
3. **Documentar** el estado actual
4. **Facilitar debugging** si algo sale mal

---

## 📝 Pasos de la Fase 0 (explicación detallada)

### Paso 1: Crear Test de Referencia (Línea Base)

**¿Qué es?**
- Ejecutar la simulación actual **tal como está**
- Guardar todas las métricas importantes
- Documentar el comportamiento esperado

**¿Qué hace el script `phase0_baseline_reference.py`?**

1. **Importa main.py:**
   - Accede a la configuración `cfg` que ya está cargada
   - Usa la función `run_simulation()` existente

2. **Ejecuta la simulación:**
   - Llama a `run_simulation()` que internamente llama a `simulate(cfg)`
   - Obtiene `metrics`, `summary`, `ticks`, y `exec_time`

3. **Recolecta métricas:**
   - Procesa el `summary` (lista de resúmenes por zona)
   - Calcula estadísticas agregadas
   - Calcula distribución por clase y tipo de vehículo

4. **Guarda resultados:**
   - `baseline_metrics.json`: Datos estructurados para comparación automática
   - `baseline_summary.txt`: Reporte legible para revisión humana

**¿Qué métricas guardamos?**
- Total de llegadas, entradas, salidas
- Ocupación máxima y promedio
- Distribución por clase de parqueo (ZER, OffStreet, Unregulated)
- Distribución por tipo de vehículo (Car, Motorbike, Truck, Bus)
- Métricas por zona (capacidad, ocupación, llegadas, entradas, salidas)

**¿Por qué es importante?**
- Después de implementar Fase 3, podremos comparar estas métricas
- Si algo cambia de forma inesperada, sabremos qué cambió
- Podremos validar que la implementación es correcta

---

### Paso 2: Revisar Datos Disponibles

**¿Qué es?**
- Verificar qué datos están disponibles en el sistema actual
- Identificar qué datos faltan para implementar Fase 3
- Documentar el estado de implementación de Fase 2 y Fase 3

**¿Qué hace el script `phase0_data_verification.py`?**

1. **Carga configuración:**
   - Intenta cargar `cfg` desde `main.py`
   - Construye las zonas usando `build_zones(cfg)`

2. **Verifica tarifas:**
   - Revisa si las zonas tienen `tariff_by_class`
   - Cuenta cuántas zonas tienen tarifas para cada clase
   - Identifica zonas sin tarifas

3. **Verifica enforcement:**
   - Revisa si las zonas tienen `enforcement_probability`
   - Revisa si las zonas tienen `fine_amount`
   - Cuenta cuántas zonas tienen datos de enforcement

4. **Verifica capacidades ilegales:**
   - Revisa capacidad en "Unregulated"
   - Calcula capacidad ilegal total
   - Distribución por tipo de vehículo

5. **Verifica ocupaciones:**
   - Verifica si podemos calcular ocupación por tipología
   - Verifica que la estructura de datos lo permite

6. **Verifica implementación:**
   - Revisa qué funciones de Fase 2 están disponibles
   - Revisa qué funciones de Fase 3 faltan

7. **Genera reporte:**
   - `data_verification_report.txt`: Reporte completo de verificación

**¿Por qué es importante?**
- Sabremos exactamente qué datos tenemos vs qué datos faltan
- Podremos planificar cómo obtener los datos faltantes
- Sabremos qué funciones necesitamos implementar

---

### Paso 3: Crear Rama de Desarrollo

**¿Qué es?**
- Crear una rama separada en Git para trabajar
- No modificar el código principal hasta que esté listo

**¿Cómo se hace?**
```bash
git checkout -b feature/fase3-decision-model
```

**¿Por qué es importante?**
- Podemos experimentar sin romper el código principal
- Podemos volver atrás fácilmente si algo sale mal
- Podemos comparar cambios fácilmente con `git diff`

**¿Cuándo hacerlo?**
- Antes de empezar a modificar código
- Después de completar Paso 1 y Paso 2 (opcional pero recomendado)

---

## 🚀 Cómo ejecutar Fase 0

### Opción 1: Ejecutar paso a paso

#### 1. Instalar dependencias (si es necesario)
```bash
pip install pandas
```

#### 2. Ejecutar test de referencia
```bash
py tests/phase0_baseline_reference.py
```

**Salida esperada:**
- `tests/baseline_metrics.json`
- `tests/baseline_summary.txt`

#### 3. Ejecutar verificación de datos
```bash
py tests/phase0_data_verification.py
```

**Salida esperada:**
- `tests/data_verification_report.txt`

#### 4. Crear rama de desarrollo (opcional)
```bash
git checkout -b feature/fase3-decision-model
```

### Opción 2: Ejecutar todo de una vez

```bash
# 1. Instalar dependencias
pip install pandas

# 2. Ejecutar test de referencia
py tests/phase0_baseline_reference.py

# 3. Ejecutar verificación de datos
py tests/phase0_data_verification.py

# 4. Crear rama (opcional)
git checkout -b feature/fase3-decision-model
```

---

## 📊 Qué información obtendremos

### Del test de referencia

**Archivo: `baseline_metrics.json`**
```json
{
  "timestamp": "2024-...",
  "execution_time_seconds": 123.456,
  "summary": {
    "total_zones": 1227,
    "total_ticks": 192,
    "total_agents": 50000
  },
  "aggregate_stats": {
    "total_arrivals": 50000,
    "total_enters": 45000,
    "total_leaves": 40000,
    "max_occupation": 250,
    "avg_occupation": 180.5
  },
  "distribution_by_class": {
    "ZER": 15000,
    "OffStreet": 20000,
    "Unregulated": 10000
  },
  "distribution_by_vehicle_type": {
    "Car": 35000,
    "Motorbike": 8000,
    "Truck": 1000,
    "Bus": 1000
  },
  "zones_summary": [...]
}
```

**Archivo: `baseline_summary.txt`**
- Resumen ejecutivo legible
- Estadísticas agregadas
- Distribución por clase y tipo de vehículo
- Resumen por zona (primeras 10)

### Del reporte de verificación

**Archivo: `data_verification_report.txt`**
- Estado de tarifas (cuántas zonas tienen, cuántas faltan)
- Estado de enforcement (si existe, cuántas zonas tienen)
- Estado de capacidades ilegales
- Estado de ocupaciones (si podemos calcular por tipología)
- Estado de Fase 2 (qué funciones están disponibles)
- Estado de Fase 3 (qué funciones faltan)
- Resumen y recomendaciones

---

## ⚠️ Problemas comunes y soluciones

### Problema 1: Faltan dependencias

**Síntoma:**
```
ModuleNotFoundError: No module named 'pandas'
```

**Solución:**
```bash
pip install pandas
```

### Problema 2: No se encuentra `cfg` en main.py

**Síntoma:**
```
⚠️ ERROR: No se encontró 'cfg' en main.py
```

**Solución:**
- Verificar que `main.py` define `cfg` a nivel de módulo (línea ~101)
- Ejecutar `main.py` primero para verificar que funciona:
  ```bash
  py main.py
  ```

### Problema 3: La simulación tarda mucho

**Síntoma:** El script tarda mucho en ejecutarse

**Solución temporal:**
- Reducir `SIM_DURATION_MIN` en `main.py` para pruebas rápidas
- Usar un subconjunto de zonas para pruebas

### Problema 4: Métricas no razonables

**Síntoma:** Valores negativos, ocupaciones mayores que capacidades

**Solución:**
- Revisar el código de recolección de métricas
- Verificar que la simulación funciona correctamente
- Ejecutar `main.py` directamente para verificar

---

## ✅ Criterios de éxito

### Fase 0 se considera exitosa si:

1. ✅ **Test de referencia ejecutado:**
   - La simulación se ejecuta sin errores
   - Se generan `baseline_metrics.json` y `baseline_summary.txt`
   - Las métricas son razonables (no hay valores imposibles)

2. ✅ **Reporte de verificación generado:**
   - Se genera `data_verification_report.txt`
   - Se identifican todos los datos disponibles
   - Se identifican todos los datos faltantes
   - Se documenta el estado de Fase 2 y Fase 3

3. ✅ **Rama de desarrollo creada (opcional):**
   - Se crea la rama en Git
   - Se puede trabajar sin afectar código principal

---

## 🎯 Próximos pasos (después de Fase 0)

Una vez completada Fase 0, sabremos:

1. **Qué datos tenemos** → Podemos empezar Fase 1 (implementar funciones que usen esos datos)
2. **Qué datos faltan** → Podemos planificar cómo obtenerlos o usar valores por defecto
3. **Qué funciones tenemos** → Podemos reutilizar código existente
4. **Qué funciones faltan** → Podemos implementarlas desde cero

**Entonces pasaremos a Fase 1:** Implementar funciones de Fase 3 (sin integrar)

---

## 📚 Archivos de referencia

- `docs/FASE0_EXPLICACION.md`: Explicación detallada
- `docs/PHASE0_RESUMEN_EJECUCION.md`: Resumen de ejecución
- `docs/PHASE0_ESTADO_ACTUAL.md`: Este documento (estado actual)

---

## 💡 Consejos

1. **Ejecutar en orden:** Primero test de referencia, luego verificación de datos
2. **Revisar resultados:** Leer los reportes generados antes de continuar
3. **Documentar problemas:** Si encuentras problemas, documentarlos
4. **No apresurarse:** Tomar tiempo para entender los resultados
5. **Hacer preguntas:** Si algo no está claro, preguntar antes de continuar

---

## ❓ Preguntas frecuentes

### ¿Por qué necesitamos la línea base?

Para comparar el comportamiento antes y después de implementar Fase 3. Si algo cambia de forma inesperada, sabremos qué cambió.

### ¿Qué pasa si la simulación tarda mucho?

Puedes reducir temporalmente `SIM_DURATION_MIN` en `main.py` para pruebas rápidas. La línea base debe usar la misma configuración que usarás después.

### ¿Qué pasa si faltan datos?

No es un problema. El reporte de verificación identificará qué datos faltan, y podemos planificar cómo obtenerlos o usar valores por defecto.

### ¿Necesito crear la rama de desarrollo?

No es estrictamente necesario, pero es muy recomendado. Te permite experimentar sin riesgo.

### ¿Qué hago si encuentro problemas?

Documenta el problema y continúa. Muchos problemas se resolverán en fases posteriores cuando implementemos las funciones necesarias.

