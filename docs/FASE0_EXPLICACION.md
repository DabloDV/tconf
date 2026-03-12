# FASE 0: Preparación y Validación - Explicación Detallada

## 📋 Objetivo General

Establecer una **línea base de referencia** del comportamiento actual del simulador antes de implementar Fase 3. Esto nos permitirá:

1. **Comparar** el comportamiento antes y después de implementar Fase 3
2. **Validar** que el sistema funciona correctamente antes de modificarlo
3. **Documentar** el estado actual del sistema
4. **Facilitar el debugging** si algo sale mal después

---

## 🎯 ¿Por qué es importante esta fase?

### Antes de hacer cambios grandes

Cuando vamos a modificar un sistema complejo, es crucial:

- **Saber qué funciona bien** para no romperlo
- **Tener un punto de referencia** para comparar
- **Entender el estado actual** antes de cambiarlo

### Analogía

Es como tomar una "foto" del comportamiento actual. Después de implementar Fase 3, podremos comparar la "foto nueva" con la "foto antigua" y ver qué cambió.

---

## 📝 ¿Qué vamos a hacer en Fase 0?

### Paso 1: Crear Test de Referencia (Línea Base)

**¿Qué es?**
- Ejecutar la simulación actual **tal como está**
- Guardar todas las métricas importantes
- Documentar el comportamiento esperado

**¿Qué métricas guardamos?**
- Total de agentes que llegaron
- Total de agentes que entraron (parquearon)
- Total de agentes que salieron
- Ocupación máxima y promedio por zona
- Distribución de agentes por clase de parqueo (ZER, OffStreet, Unregulated)
- Distribución por tipo de vehículo

**¿Dónde se guarda?**
- `tests/baseline_metrics.json`: Datos estructurados (para comparación automática)
- `tests/baseline_summary.txt`: Reporte legible (para revisión humana)

**¿Por qué ambos formatos?**
- JSON: Fácil de comparar programáticamente
- TXT: Fácil de leer y entender

---

### Paso 2: Revisar Datos Disponibles

**¿Qué verificamos?**

#### 2.1 Tarifas por Tipología
- ¿Las zonas tienen tarifas para ZER?
- ¿Las zonas tienen tarifas para Lote?
- ¿Cuántas zonas tienen tarifas vs cuántas no?

**¿Por qué es importante?**
- Fase 3 Etapa 2 necesita tarifas para calcular utilidades
- Sin tarifas, no podemos calcular `U_i,t^(k) = tau + beta_tar * Tar_i,t + ...`

#### 2.2 Datos de Enforcement (Control y Multas)
- ¿Hay probabilidades de control por zona?
- ¿Hay valores de multa por zona?
- ¿Están disponibles por franja horaria y tipo de vehículo?

**¿Por qué es importante?**
- Fase 3 Etapa 1 necesita estos datos para calcular riesgo
- Sin enforcement, no podemos calcular `Riesgo_esperado = (Pr(control) * Multa) / horas_uso`

#### 2.3 Capacidades Ilegales
- ¿Cuántas zonas tienen capacidad en "Unregulated"?
- ¿Cuánta capacidad ilegal hay en total?
- ¿Está distribuida por tipo de vehículo?

**¿Por qué es importante?**
- Fase 3 Etapa 1 necesita saber si hay opción ilegal disponible
- Si no hay capacidad ilegal, `P_ilegal = 0` automáticamente

#### 2.4 Ocupaciones por Tipología
- ¿Podemos calcular ocupación de ZER por separado?
- ¿Podemos calcular ocupación de Lote por separado?
- ¿La estructura de datos lo permite?

**¿Por qué es importante?**
- Fase 3 Etapa 2 necesita `Occ_i,t` (ocupación de tipología `t` en hexágono `i`)
- No podemos usar ocupación global, debe ser por tipología

#### 2.5 Estado de Fase 2
- ¿Fase 2 está completamente implementada?
- ¿Qué funciones están disponibles?

**¿Por qué es importante?**
- Fase 2 es prerrequisito para Fase 3
- Necesitamos saber qué tenemos disponible

#### 2.6 Estado de Fase 3
- ¿Fase 3 está implementada? (esperamos que no)
- ¿Qué funciones faltan?

**¿Por qué es importante?**
- Confirmar que estamos empezando desde cero
- Identificar qué necesitamos implementar

**¿Dónde se guarda?**
- `tests/data_verification_report.txt`: Reporte completo de verificación

---

### Paso 3: Crear Rama de Desarrollo

**¿Qué es?**
- Crear una rama separada en Git para trabajar
- No modificar el código principal hasta que esté listo

**¿Por qué es importante?**
- Podemos experimentar sin romper el código principal
- Podemos volver atrás fácilmente si algo sale mal
- Podemos comparar cambios fácilmente

**¿Cómo se hace?**
```bash
git checkout -b feature/fase3-decision-model
```

---

## 🔍 ¿Qué información vamos a obtener?

### Del Test de Referencia

1. **Métricas agregadas:**
   - Total de llegadas, entradas, salidas
   - Ocupación máxima y promedio
   - Tiempo de ejecución

2. **Métricas por zona:**
   - Capacidad de cada zona
   - Ocupación máxima y promedio
   - Llegadas, entradas, salidas por zona

3. **Distribución de agentes:**
   - Cuántos agentes usaron ZER
   - Cuántos agentes usaron OffStreet
   - Cuántos agentes usaron Unregulated
   - Distribución por tipo de vehículo

### Del Reporte de Verificación

1. **Estado de tarifas:**
   - Cuántas zonas tienen tarifas
   - Qué clases tienen tarifas
   - Qué zonas faltan tarifas

2. **Estado de enforcement:**
   - Si existe el atributo `enforcement_probability`
   - Si existe el atributo `fine_amount`
   - Cuántas zonas tienen datos de enforcement

3. **Estado de capacidades:**
   - Cuántas zonas tienen capacidad ilegal
   - Capacidad ilegal total
   - Distribución por tipo de vehículo

4. **Estado de ocupaciones:**
   - Si la estructura permite calcular ocupación por tipología
   - Si los cálculos son correctos

5. **Estado de implementación:**
   - Qué funciones de Fase 2 están disponibles
   - Qué funciones de Fase 3 faltan

---

## 📊 ¿Cómo vamos a usar esta información?

### Después de implementar Fase 3

1. **Ejecutar simulación con Fase 3**
2. **Comparar métricas:**
   - ¿Cambió el total de llegadas? (No debería)
   - ¿Cambió la distribución por clases? (Sí debería)
   - ¿Cambió la ocupación? (Puede cambiar)
3. **Identificar problemas:**
   - Si algo cambió de forma inesperada, investigar
   - Si las métricas son muy diferentes, revisar lógica

### Para planificar implementación

1. **Identificar datos faltantes:**
   - Si faltan tarifas, necesitamos cargarlas
   - Si faltan datos de enforcement, necesitamos agregarlos
2. **Identificar funciones faltantes:**
   - Saber exactamente qué necesitamos implementar
3. **Priorizar trabajo:**
   - Empezar con lo que ya tenemos datos
   - Dejar para después lo que requiere datos nuevos

---

## ⚠️ ¿Qué problemas podemos encontrar?

### Problemas comunes

1. **Faltan tarifas:**
   - Algunas zonas no tienen tarifas asignadas
   - **Solución:** Cargar desde CSV o usar valores por defecto

2. **Faltan datos de enforcement:**
   - No hay probabilidades de control
   - No hay valores de multa
   - **Solución:** Cargar desde CSV o usar valores por defecto

3. **Estructura de datos incompleta:**
   - No podemos calcular ocupación por tipología
   - **Solución:** Agregar métodos helper a la clase Zone

4. **Fase 2 incompleta:**
   - Faltan algunas funciones
   - **Solución:** Completar Fase 2 antes de Fase 3

---

## ✅ Criterios de Éxito

### Fase 0 se considera exitosa si:

1. ✅ **Test de referencia ejecutado:**
   - La simulación se ejecuta sin errores
   - Se generan los archivos de métricas
   - Las métricas son razonables (no hay valores negativos, etc.)

2. ✅ **Reporte de verificación generado:**
   - Se identifican todos los datos disponibles
   - Se identifican todos los datos faltantes
   - Se documenta el estado de Fase 2 y Fase 3

3. ✅ **Rama de desarrollo creada:**
   - Se crea la rama en Git
   - Se puede trabajar sin afectar código principal

---

## 🚀 Próximos Pasos (Después de Fase 0)

Una vez completada Fase 0, sabremos:

1. **Qué datos tenemos** → Podemos empezar a implementar funciones que usen esos datos
2. **Qué datos faltan** → Podemos planificar cómo obtenerlos o usar valores por defecto
3. **Qué funciones tenemos** → Podemos reutilizar código existente
4. **Qué funciones faltan** → Podemos implementarlas desde cero

**Entonces pasaremos a Fase 1:** Implementar funciones de Fase 3 (sin integrar)

---

## 📚 Archivos Generados

Después de ejecutar Fase 0, tendremos:

- `tests/baseline_metrics.json`: Métricas de referencia en formato JSON
- `tests/baseline_summary.txt`: Resumen ejecutivo legible
- `tests/data_verification_report.txt`: Reporte completo de verificación de datos

Estos archivos nos servirán como referencia durante todo el proceso de implementación.

