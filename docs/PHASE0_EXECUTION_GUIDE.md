# FASE 0: Guía de Ejecución Paso a Paso

## Resumen

Esta guía te lleva paso a paso a través de la Fase 0, explicando **qué estamos haciendo** y **por qué es importante** antes de implementar Fase 3.

---

## ¿Por qué Fase 0?

Antes de hacer cambios grandes, necesitamos:
1. **Entender** cómo funciona el sistema actual
2. **Documentar** el comportamiento esperado
3. **Identificar** qué datos tenemos y qué nos falta
4. **Establecer** una línea base para comparar después

**Analogía:** Es como tomar una "foto" del sistema antes de modificarlo, para poder comparar antes/después.

---

## Paso 1: Verificar que el Sistema Actual Funciona

### 1.1. Ejecutar Simulación Normal

```bash
python main.py
```

**Qué esperar:**
- La simulación se ejecuta normalmente
- Verás métricas al final (tiempo de ejecución, agentes, zonas)
- No debe haber errores

**Si hay errores:**
- Resuélvelos antes de continuar
- La Fase 0 asume que el sistema actual funciona

**Por qué hacemos esto:**
- Queremos asegurarnos de que tenemos un punto de partida válido
- Si el sistema no funciona ahora, no tiene sentido establecer una línea base

---

## Paso 2: Verificar Datos Disponibles

### 2.1. Ejecutar Script de Verificación

```bash
python tests/phase0_data_verification.py
```

**Qué hace este script:**

1. **Carga las zonas** del sistema actual
2. **Verifica tarifas:**
   - ¿Tienen las zonas tarifas por tipología (ZER, Lote)?
   - ¿Cuántas zonas tienen tarifas vs cuántas no?
   
3. **Verifica enforcement:**
   - ¿Hay datos de probabilidades de control?
   - ¿Hay datos de multas?
   - ¿Las zonas tienen estos atributos?

4. **Verifica capacidades ilegales:**
   - ¿Hay capacidades "Unregulated" (ilegales)?
   - ¿Cuántas zonas tienen capacidad ilegal?

5. **Verifica ocupaciones:**
   - ¿Se puede calcular ocupación por tipología?
   - ¿La estructura de datos lo permite?

6. **Verifica implementaciones:**
   - ¿Fase 2 está implementada? (debe ser SÍ)
   - ¿Fase 3 está implementada? (debe ser NO, es lo que vamos a hacer)

### 2.2. Revisar Reporte Generado

Abre `tests/data_verification_report.txt` y revisa:

**Sección 1: Tarifas**
- Si hay zonas sin tarifas → Necesitaremos cargarlas en Fase 2
- Si todas las zonas tienen tarifas → ✅ Listo para Fase 3

**Sección 2: Enforcement**
- Si no hay datos de enforcement → Necesitaremos cargarlos en Fase 2
- Si hay datos → ✅ Listo para Fase 3 Etapa 1

**Sección 3: Capacidades Ilegales**
- Si hay capacidades ilegales → ✅ Podemos implementar decisión ilegal
- Si no hay → Necesitaremos agregarlas o usar "Unregulated"

**Sección 4: Ocupaciones**
- Si la estructura permite calcular ocupación por tipología → ✅ Listo
- Si no → Necesitaremos agregar métodos helper

**Sección 5: Fase 2**
- Debe estar disponible → ✅ Podemos usarla como referencia
- Si no está → Necesitaremos implementarla primero

**Sección 6: Fase 3**
- Debe estar NO implementada → ✅ Esto es lo que vamos a hacer
- Si está implementada → Algo está mal

### 2.3. Documentar Hallazgos

**Crea una lista mental o escrita:**
- ✅ Qué datos SÍ tenemos
- ❌ Qué datos NO tenemos
- ⚠️ Qué datos están parcialmente disponibles

**Ejemplo:**
```
✅ Tenemos:
- Capacidades por tipología
- Ocupaciones por tipología (se puede calcular)
- Fase 2 implementada

❌ No tenemos:
- Datos de enforcement (probabilidades, multas)
- Tarifas en todas las zonas

⚠️ Parcial:
- Algunas zonas tienen tarifas, otras no
```

---

## Paso 3: Establecer Línea Base de Métricas

### 3.1. Ejecutar Script de Referencia

```bash
python tests/phase0_baseline_reference.py
```

**Qué hace este script:**

1. **Ejecuta la simulación** con la configuración actual
2. **Recolecta métricas clave:**
   - Total de llegadas por zona
   - Total de entradas (parqueos exitosos) por zona
   - Total de salidas por zona
   - Ocupación máxima por zona
   - Ocupación promedio por zona
   - Tiempo de ejecución

3. **Guarda resultados:**
   - JSON estructurado para comparación programática
   - Texto legible para revisión humana

### 3.2. Revisar Métricas Generadas

Abre `tests/baseline_summary.txt` y revisa:

**Resumen General:**
- ¿Cuántas zonas hay?
- ¿Cuántos agentes llegaron?
- ¿Cuántos ticks se procesaron?

**Estadísticas Agregadas:**
- Total de llegadas vs total de entradas
  - Si hay diferencia grande → Muchos agentes no parquearon (colas)
- Ocupación máxima vs capacidad
  - Si es cercana a capacidad → Sistema saturado
  - Si es baja → Sistema con holgura

**Resumen por Zona:**
- Revisa las primeras 10 zonas
- Identifica patrones (zonas muy ocupadas vs poco ocupadas)

### 3.3. Guardar para Comparación Futura

**Importante:**
- Guarda estos archivos (`baseline_metrics.json` y `baseline_summary.txt`)
- No los sobrescribas hasta que termines todas las fases
- Úsalos para comparar después de implementar Fase 3

**Comparación futura:**
```
Antes (Fase 0):
- Total llegadas: 10,000
- Total entradas: 8,500
- Ocupación máxima: 450

Después (Fase 3):
- Total llegadas: 10,000 (debe ser igual)
- Total entradas: 9,200 (puede aumentar si hay más opciones)
- Ocupación máxima: 480 (puede cambiar según decisiones)
```

---

## Paso 4: Leer Documentación del Estado Actual

### 4.1. Leer `docs/PHASE0_BASELINE_STATUS.md`

Este documento explica:
- Cómo funciona el flujo actual
- Qué estados tiene el agente
- Qué datos están disponibles
- Qué falta implementar

**Lee especialmente:**
- Sección 1: Flujo Actual de Decisión
- Sección 2: Estados del Agente
- Sección 3: Datos Disponibles

**Toma notas:**
- ¿Entiendes el flujo actual?
- ¿Hay algo que no queda claro?
- ¿Identificas dónde se integrará Fase 3?

---

## Paso 5: Resumen y Preparación para Fase 1

### 5.1. Crear Checklist de Preparación

**Verifica que tienes:**
- [ ] Sistema actual funciona (`python main.py` ejecuta sin errores)
- [ ] Reporte de verificación de datos generado
- [ ] Línea base de métricas establecida
- [ ] Documentación del estado actual leída
- [ ] Entiendes el flujo actual de decisión

### 5.2. Identificar Prerrequisitos para Fase 1

**Basado en el reporte de verificación, identifica:**
- ¿Necesitas cargar tarifas? → Se hará en Fase 2
- ¿Necesitas cargar enforcement? → Se hará en Fase 2
- ¿Necesitas agregar métodos a Zone? → Se hará en Fase 2

**Para Fase 1 (implementar funciones):**
- Solo necesitas los parámetros del modelo (`parametros_modelo.json`)
- Las funciones serán puras (sin efectos secundarios)
- No necesitas datos de zonas todavía

---

## Preguntas Frecuentes

### ¿Por qué no modificamos código en Fase 0?
**Respuesta:** Porque queremos entender el estado actual antes de cambiarlo. Es como medir una habitación antes de redecorarla.

### ¿Qué pasa si el script de verificación falla?
**Respuesta:** Probablemente `cfg` no está disponible. Ejecuta `python main.py` primero para verificar que funciona, luego intenta el script de nuevo.

### ¿Debo ejecutar estos scripts cada vez?
**Respuesta:** Solo una vez al inicio. Después de implementar Fase 3, puedes ejecutar el script de referencia de nuevo para comparar.

### ¿Qué hago si encuentro datos faltantes?
**Respuesta:** Documenta qué falta. En Fase 2 agregaremos la información necesaria a las zonas. Por ahora, solo identifica qué falta.

---

## Siguiente Paso

Una vez completada la Fase 0, estarás listo para:

**Fase 1:** Implementar funciones de Fase 3 (sin integrar)
- Crear funciones puras de decisión
- Probar con datos conocidos
- No modificar el flujo actual

---

**¡Fase 0 completada!** 🎉

Ahora tienes:
- ✅ Comprensión del sistema actual
- ✅ Línea base de métricas
- ✅ Identificación de datos disponibles/faltantes
- ✅ Documentación del estado actual

**Listo para Fase 1** 🚀

