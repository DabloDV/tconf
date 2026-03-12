# Escenarios de Prueba para el Simulador de Estacionamiento

Este directorio contiene sets de archivos CSV sintéticos diseñados para probar diferentes casos extremos del flujo estructurado de colas.

## Estructura

```
test_scenarios/
├── scenarios/
│   ├── caso1_migracion_inmediata/
│   ├── caso2_salida_sistema/
│   ├── caso3_parqueo_directo/
│   ├── caso4_entrada_cola/
│   ├── caso5_migracion_desde_cola/
│   ├── caso6_cambio_ilegal/
│   ├── caso7_cambio_tipologia/
│   ├── caso8_zona_saturada/
│   ├── caso9_solo_ilegal/
│   └── caso10_solo_una_tipologia/
├── backup_original/          # Backup automático de archivos originales
├── reporte_incidentes_pruebas.html  # Reporte de incidentes y correctivos
└── README.md
```

Cada directorio contiene los siguientes archivos (con los mismos nombres que los originales):

- `demanda_llegadas_con_perfil_conductual.csv`
- `oferta_tarifas_hexagonos_tipologias.csv`
- `oferta_tarifas_hexagonos.csv`
- `oferta_via_nr.csv`
- `oferta_zer_lote.csv`
- `Output OD Matrix 5 Carro.csv`
- `Output OD Matrix 5 Pie.csv`
- `palanca_controles.csv`
- `tiempos_parqueo.csv`

## Casos de Prueba

### Caso 1: Migración Inmediata
**Objetivo:** Verificar que un agente que llega a una zona sin capacidad migra inmediatamente.

- **Zona 9999:** Sin capacidad (ZER, OffStreet, Unregulated = 0)
- **Zona 9994:** Vecino con capacidad
- **Demanda:** 1 agente Auto en zona 9999, franja 0800

**Verificaciones esperadas:**
- Agente tiene `state == "migrating"` inmediatamente
- Evento `MIGRATE_IMMEDIATE` registrado
- Agente programado en `scheduled_relocs` con destino a zona 9994

---

### Caso 2: Salida del Sistema
**Objetivo:** Verificar que un agente sin opciones de migración se marca para salir.

- **Zona 9998:** Sin capacidad, aislada (sin vecinos con capacidad)
- **Demanda:** 1 agente Auto en zona 9998, franja 0800

**Verificaciones esperadas:**
- Agente tiene `state == "exiting"`
- `agent.exit_reason == "no_valid_neighbors_with_capacity"`
- Evento `EXIT` registrado

---

### Caso 3: Parqueo Directo
**Objetivo:** Verificar que un agente con capacidad disponible se parquea directamente.

- **Zona 9997:** Con capacidad suficiente (10 cupos ZER, 10 OffStreet)
- **Demanda:** 1 agente Auto en zona 9997, franja 0800

**Verificaciones esperadas:**
- Agente tiene `state == "parked"` inmediatamente
- Evento `ENTER` registrado
- Agente NO está en cola

---

### Caso 4: Entrada en Cola
**Objetivo:** Verificar que un agente que no puede parquear inmediatamente entra en cola.

- **Zona 9996:** Capacidad limitada (2 cupos ZER)
- **Demanda:** 5 agentes Auto en zona 9996, franja 0800

**Verificaciones esperadas:**
- Primeros 2 agentes: `state == "parked"`
- Agentes 3-5: `state == "waiting"` en cola
- Eventos `QUEUE` registrados

---

### Caso 5: Migración desde Cola
**Objetivo:** Verificar que un agente en cola re-evalúa y decide migrar (Fase 2).

- **Zona 9995:** Sin cupos, tarifas altas (8000)
- **Zona 9994:** Vecina con cupos, tarifas bajas (2000)
- **Demanda:** 1 agente Auto en zona 9995, franja 0800

**Verificaciones esperadas:**
- Agente entra en cola inicialmente
- Después de re-evaluación, decide migrar
- `outcome.migrated == True`
- Destino: zona 9994

---

### Caso 6: Cambio a Ilegal
**Objetivo:** Verificar que un agente en cola re-evalúa y elige parqueo ilegal (Fase 3 Etapa 1).

- **Zona 9993:** Sin cupos legales, con capacidad ilegal
- **Control:** Bajo (0.01), multa baja (5000)
- **Tarifas:** Muy altas (10000)

**Verificaciones esperadas:**
- Agente entra en cola
- Después de re-evaluación, elige ilegal
- `outcome.choose_illegal == True`
- `parking_class == "Unregulated"`

---

### Caso 7: Cambio de Tipología
**Objetivo:** Verificar que un agente en cola re-evalúa y cambia de ZER a OffStreet (Fase 3 Etapa 2).

- **Zona 9992:** Con cupos en ambas tipologías
- **Tarifas:** ZER caro (8000), OffStreet barato (2000)

**Verificaciones esperadas:**
- Agente entra en cola con tipología inicial
- Después de re-evaluación, cambia de tipología
- `outcome.chosen_legal_type == "lote"`
- `parking_class == "OffStreet"`

---

### Caso 8: Zona Saturada
**Objetivo:** Verificar comportamiento cuando una zona está al 100% de ocupación.

- **Zona 9991:** Capacidad muy pequeña (1 cupo)
- **Demanda:** 1 agente en 0800 (satura), 1 agente en 0805 (entra en cola)

**Verificaciones esperadas:**
- Primer agente: `state == "parked"`
- Segundo agente: `state == "waiting"` en cola
- Ocupación de zona = 100%

---

### Caso 9: Solo Capacidad Ilegal
**Objetivo:** Verificar que un agente puede elegir ilegal cuando no hay opciones legales.

- **Zona 9990:** Sin cupos legales, con capacidad ilegal (15 equivalentes)

**Verificaciones esperadas:**
- Agente no puede parquear legalmente
- Agente puede elegir ilegal según árbol de decisión
- Si elige ilegal: `parking_class == "Unregulated"`

---

### Caso 10: Solo Una Tipología
**Objetivo:** Verificar comportamiento cuando solo hay una opción legal disponible.

- **Zona 9989:** Solo con ZER (sin OffStreet)

**Verificaciones esperadas:**
- Agente solo puede elegir ZER en Fase 3 Etapa 2
- `outcome.chosen_legal_type == "zer"`
- `parking_class == "ZER"`

---

## Uso

### 1. Generar los escenarios

```bash
py generate_test_scenarios.py
```

### 2. Ejecutar pruebas

**Opción A: Ejecutar todos los casos secuencialmente (RECOMENDADO)**

```bash
# Ejecuta todos los casos uno tras otro
py test_all_scenarios.py
```

El script:
- Hace backup automático de los archivos originales en `test_scenarios/backup_original/`
- Para cada caso:
  - Copia los archivos del escenario a `src/`
  - Ejecuta `main.py`
  - Continúa con el siguiente caso
- Restaura automáticamente los archivos originales al finalizar
- Muestra un resumen con los resultados de cada caso

**Opción B: Ejecutar un caso específico**

```bash
# Ejecuta solo un caso
py test_all_scenarios.py caso1_migracion_inmediata
py test_all_scenarios.py caso2_salida_sistema
# etc.
```

**Opción C: Copiar archivos manualmente**

```bash
# Windows PowerShell
Copy-Item "test_scenarios\scenarios\caso1_migracion_inmediata\*" "src\" -Force

# Ejecutar simulación
py main.py

# Restaurar archivos originales desde backup
Copy-Item "test_scenarios\backup_original\*" "src\" -Force
```

### 3. Verificar resultados

Después de ejecutar la simulación, verificar:

1. **Eventos de agentes:** Revisar `agent_events` para eventos esperados
2. **Estados de agentes:** Verificar `agent.state` según el caso
3. **Programación de migraciones:** Revisar `scheduled_relocs`
4. **Cambios de clase:** Verificar `agent.parking_class`

---

## Notas Importantes

- **IDs de zonas:** Cada caso usa IDs únicos (9999, 9998, etc.) para evitar colisiones
- **Consistencia:** Todos los archivos en un caso usan los mismos IDs de zonas
- **Franjas horarias:** Solo se generan las franjas necesarias para pruebas (0800-0820)
- **Backup:** Siempre hacer backup de los archivos originales antes de usar un escenario
- **Restauración:** Restaurar los archivos originales después de cada prueba

---

## Troubleshooting

### Error: "Zona no encontrada"
- Verificar que todos los archivos del escenario se copiaron correctamente
- Verificar que los IDs de zonas son consistentes entre archivos

### Error: "Sin vecinos válidos"
- Verificar que `Output OD Matrix 5 Pie.csv` contiene conexiones entre zonas
- Para Caso 2 (salida del sistema), la matriz OD está vacía intencionalmente

### Error: "Sin demanda"
- Verificar que `demanda_llegadas_con_perfil_conductual.csv` contiene filas con `cantidad > 0`
- Verificar que la franja horaria coincide con el inicio de la simulación

---

## Mantenimiento

Para agregar nuevos casos de prueba:

1. Agregar función `generate_casoN_nombre()` en `generate_test_scenarios.py`
2. Agregar entrada en diccionario `casos` en función `main()`
3. Agregar IDs de zonas en `ZONA_BASE`
4. Ejecutar `py generate_test_scenarios.py` para regenerar

---

**Última actualización:** Generado automáticamente por `generate_test_scenarios.py`

