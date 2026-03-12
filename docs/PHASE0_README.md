# FASE 0: Preparación y Validación - Guía de Uso

## Objetivo

La Fase 0 establece una **línea base** del sistema actual antes de implementar Fase 3. Esto nos permite:
1. Entender el comportamiento actual
2. Comparar métricas después de cada cambio
3. Verificar que no rompemos funcionalidad existente
4. Identificar qué datos están disponibles y cuáles faltan

---

## Archivos Creados

### 1. `tests/phase0_baseline_reference.py`
**Propósito:** Ejecuta la simulación actual y guarda métricas de referencia.

**Qué hace:**
- Ejecuta la simulación con la configuración actual
- Recolecta métricas clave (llegadas, entradas, salidas, ocupaciones)
- Guarda resultados en JSON y texto para comparación futura

**Cómo usar:**
```bash
# Asegúrate de estar en el directorio raíz del proyecto
python tests/phase0_baseline_reference.py
```

**Salida:**
- `tests/baseline_metrics.json`: Métricas en formato JSON
- `tests/baseline_summary.txt`: Reporte legible por humanos

**Importante:**
- Este script necesita que `main.py` ya haya cargado la configuración
- Si falla, ejecuta `python main.py` primero para verificar que todo funciona

---

### 2. `tests/phase0_data_verification.py`
**Propósito:** Verifica qué datos están disponibles para implementar Fase 3.

**Qué hace:**
- Verifica si las zonas tienen tarifas por tipología
- Verifica si hay datos de enforcement (probabilidades, multas)
- Verifica capacidades ilegales
- Verifica si se puede calcular ocupación por tipología
- Verifica estado de implementación de Fase 2 y Fase 3

**Cómo usar:**
```bash
python tests/phase0_data_verification.py
```

**Salida:**
- `tests/data_verification_report.txt`: Reporte detallado de verificación

**Qué revisar:**
- ¿Hay zonas sin tarifas? → Necesitamos cargar tarifas
- ¿Hay datos de enforcement? → Necesitamos cargar enforcement
- ¿Fase 2 está completa? → Verificar funciones disponibles
- ¿Fase 3 está implementada? → Debe ser "NO" (es lo que vamos a hacer)

---

### 3. `docs/PHASE0_BASELINE_STATUS.md`
**Propósito:** Documentación del estado actual del sistema.

**Contenido:**
- Descripción del flujo actual de decisión
- Estados del agente y transiciones
- Datos disponibles en las zonas
- Estado de implementación de Fase 2 y Fase 3
- Archivos clave del sistema

**Cuándo leer:**
- Antes de empezar Fase 1
- Cuando necesites entender cómo funciona el sistema actual
- Para comparar antes/después de cambios

---

## Proceso Recomendado

### Paso 1: Ejecutar Verificación de Datos
```bash
python tests/phase0_data_verification.py
```

**Qué esperar:**
- El script puede fallar si `cfg` no está disponible
- Si falla, ejecuta `python main.py` primero para cargar configuración
- Revisa el reporte generado para ver qué datos faltan

**Acción:**
- Lee `tests/data_verification_report.txt`
- Identifica qué datos faltan
- Documenta qué necesitas cargar/agregar

---

### Paso 2: Establecer Línea Base de Métricas
```bash
python tests/phase0_baseline_reference.py
```

**Qué esperar:**
- La simulación se ejecuta normalmente
- Se guardan métricas de referencia
- Puede tardar varios minutos dependiendo del tamaño

**Acción:**
- Revisa `tests/baseline_summary.txt`
- Verifica que las métricas tienen sentido
- Guarda estos valores para comparación futura

**Nota:** Si cambias parámetros de simulación después, regenera esta línea base.

---

### Paso 3: Leer Documentación del Estado Actual
```bash
# Abre en tu editor
docs/PHASE0_BASELINE_STATUS.md
```

**Qué hacer:**
- Lee la sección "Flujo Actual de Decisión"
- Entiende cómo funcionan las llegadas actualmente
- Revisa qué datos están disponibles

---

## Interpretación de Resultados

### Verificación de Datos

**Si encuentras:**
- ❌ Zonas sin tarifas → Necesitarás cargar tarifas en Fase 2
- ❌ Sin datos de enforcement → Necesitarás cargar enforcement en Fase 2
- ✅ Fase 2 implementada → Puedes usarla como referencia
- ❌ Fase 3 no implementada → Esto es esperado, es lo que vamos a hacer

### Línea Base de Métricas

**Métricas importantes:**
- `total_arrivals`: Total de agentes que llegaron
- `total_enters`: Total de agentes que parquearon exitosamente
- `max_occupation`: Ocupación máxima alcanzada
- `avg_occupation`: Ocupación promedio

**Después de implementar Fase 3:**
- Compara estas métricas con las nuevas
- Verifica que no hay cambios drásticos inesperados
- Analiza cambios esperados (más migraciones, decisiones ilegales, etc.)

---

## Troubleshooting

### Error: "No se encontró 'cfg' en main.py"
**Causa:** El script necesita que `main.py` haya cargado la configuración.

**Solución:**
1. Ejecuta `python main.py` primero para verificar que funciona
2. Luego ejecuta el script de referencia
3. O modifica el script para cargar la configuración directamente

### Error: "ModuleNotFoundError"
**Causa:** Faltan imports o paths incorrectos.

**Solución:**
1. Asegúrate de estar en el directorio raíz del proyecto
2. Verifica que los imports en los scripts sean correctos
3. Revisa que los módulos existan

### La simulación tarda mucho
**Causa:** Normal si hay muchas zonas y agentes.

**Solución:**
- Usa una configuración más pequeña para pruebas
- O espera a que termine (puede tardar varios minutos)

---

## Próximos Pasos

Una vez completada la Fase 0:

1. ✅ Tienes una línea base de métricas
2. ✅ Sabes qué datos están disponibles
3. ✅ Entiendes el flujo actual
4. ✅ Identificaste qué falta

**Siguiente fase:** Fase 1 - Implementar funciones de Fase 3 (sin integrar)

---

## Notas Importantes

- **No modifiques** el código de simulación en esta fase
- Solo estamos **observando** y **documentando**
- Los scripts son de **solo lectura** del estado actual
- Guarda los resultados para comparación futura

---

**Última actualización:** [Fecha de creación]

