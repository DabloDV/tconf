# ===== CONFIGURACIÓN DE CODIFICACIÓN UTF-8 PARA WINDOWS =====
import sys
import os
if sys.platform == 'win32':
    # Configurar stdout y stderr para usar UTF-8
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    # También configurar la variable de entorno para Python
    os.environ['PYTHONIOENCODING'] = 'utf-8'

from config import Config, Agent, Zone, VEH_TYPES, PARKING_CLASSES, RELOCATE_PROB, QUEUE_RELOCATE_PROB, NUM_ZONES, load_travel_cost_csv
from core.engine import simulate
from core.state import build_zones
from inout.export import export_ticks_csv, export_agents_csv_router
from inout.static_cache import load_travel_cost_csv_or_cache
from inout.unregulated_capacity import build_unregulated_capacity
from inout.demand_precalc import build_demand, build_demand_per_zone_demanda
from inout.demand_preload import preload_demand_all_zones
from inout.data_loaders import (
    load_capacity_data, load_tariff_data, load_enforcement_data,
    load_parking_times_data, load_demand_with_clusters_data
)
from log.events import agent_events
from log.simple_logger import (
    setup_logging, log_init, log_validate, log_load, log_process,
    log_sim_agent, log_sim_zone, log_sim_tick, log_perf,
    log_warn, log_error
)
from paths import data_file
from policies.capacities import apply_equivalent_vehicle_rule
from inout.offstreet import apply_offstreet_from_csv
from inout.zer_capacity import apply_zer_from_csv


from collections import defaultdict
from typing import Optional
from pathlib import Path

import glob
import random
import csv
import time #para cronometrizar
import pandas as pd

# ===== CONFIGURACIÓN DE SEMILLA PARA REPRODUCIBILIDAD =====
# La semilla se puede establecer desde:
# 1. Variable de entorno RANDOM_SEED (tiene prioridad)
# 2. Variable de entorno TEST_MODE (si está activo, usa semilla por defecto 42)
# 3. Parámetro RANDOM_SEED en Config (se establece después)
# 4. Si ninguna está definida, no se establece semilla (comportamiento aleatorio)

DEFAULT_TEST_SEED = 42  # Semilla por defecto para modo de prueba

def initialize_random_seed(seed: Optional[int] = None, cfg: Optional["Config"] = None):
    """
    Inicializa la semilla global de random para garantizar reproducibilidad.
    
    Args:
        seed: Semilla a usar. Si es None, intenta obtenerla de variables de entorno.
              Si es None y no hay variables de entorno, no establece semilla.
        cfg: Config opcional para logging (puede ser None si se llama antes de crear cfg)
    """
    if seed is None:
        # Intentar obtener desde variable de entorno RANDOM_SEED
        env_seed = os.environ.get("RANDOM_SEED")
        if env_seed:
            try:
                seed = int(env_seed)
            except ValueError:
                log_warn(f"RANDOM_SEED inválido: {env_seed}. Usando comportamiento aleatorio.", cfg)
                return
        
        # Si TEST_MODE está activo y no hay RANDOM_SEED, usar semilla por defecto
        if seed is None and os.environ.get("TEST_MODE") == "1":
            seed = DEFAULT_TEST_SEED
    
    if seed is not None:
        random.seed(seed)
        # Solo loggear si cfg está disponible (después de setup_logging)
        # Si no, silenciosamente establecer la semilla sin imprimir
        if cfg is not None:
            log_init(f"Semilla de aleatoriedad establecida: {seed}", cfg)
    else:
        if cfg is not None:
            log_init("No se estableció semilla - comportamiento aleatorio (no reproducible)", cfg)

# Establecer semilla al importar el módulo (si está configurada)
# Esto asegura que incluso el random.randint() en línea 116 use la semilla
initialize_random_seed(42)

# Cargar matriz OD para distancias caminando (usada en pesos de atracción)
OD_PATH_WALK = data_file("Output OD Matrix 5 Pie.csv")
od_walk, topk = load_travel_cost_csv_or_cache(
    csv_path=OD_PATH_WALK,
    cache_path=data_file("travel_od_cache.pkl"),
    use_cache=True
)
if not od_walk:
    raise SystemExit("OD CSV/cache is empty (Pie)")

# Cargar matriz OD para distancias en vehículo (usada en tiempos de desplazamiento)
OD_PATH_DRIVE = data_file("Output OD Matrix 5 Carro.csv")
od_drive, _ = load_travel_cost_csv_or_cache(
    csv_path=OD_PATH_DRIVE,
    cache_path=data_file("travel_od_cache_drive.pkl"),
    use_cache=True
)
if not od_drive:
    raise SystemExit("OD CSV/cache is empty (Carro)")

# Para compatibilidad, usar od_walk como travel_cost (distancias caminando)
od = od_walk

#formar NUM_ZONES por 'od'
NUM_ZONES = max(od.keys()) + 1

#Capacidad, oferta por zona
capacity = {zid: 0 for zid in range(NUM_ZONES)}

#Ratios por defecto por tipo de vehículo
default_split = {"Motorbike": 0.10, "Car": 0.75, "Bus": 0.05, "Truck": 0.10}

#Ratios por defecto por tipo de clase
class_split = {"ZER": 0.20, "OffStreet": 0.40, "Unregulated":0.40}

def derive_capacity_by_class_type(
    capacity_total: dict[int, int],
    class_split: dict[str, float],
    veh_split: dict[str, float],
) -> dict[int, dict[str, dict[str, int]]]:
    """
    Construye capacity_by_class_type:

    - Solo genera capacidad sintética para ZER (según class_split["ZER"]).
    - OffStreet y Unregulated se inicializan en 0 para todos los tipos.
      Su capacidad real vendrá después desde los CSV:
        * apply_offstreet_from_csv(cfg)
        * build_unregulated_capacity(...)
    """
    out: dict[int, dict[str, dict[str, int]]] = {}

    zer_ratio = class_split.get("ZER", 0.0)

    for zid, cap in capacity_total.items():
        out[zid] = {}

        # --- ZER: inyección sintética ---
        zer_cap = int(cap * zer_ratio)

        # Distribución por tipo de vehículo dentro de ZER
        vt_raw_zer = {vt: int(zer_cap * veh_split[vt]) for vt in veh_split}
        vt_assigned = sum(vt_raw_zer.values())
        # Ajuste de redondeo a Car (como antes)
        vt_raw_zer["Car"] += zer_cap - vt_assigned

        out[zid]["ZER"] = vt_raw_zer

        # --- OffStreet y Unregulated: solo placeholders en cero ---
        out[zid]["OffStreet"] = {vt: 0 for vt in veh_split}
        out[zid]["Unregulated"] = {vt: 0 for vt in veh_split}

    return out

capacity_by_class_type = derive_capacity_by_class_type(capacity, class_split, default_split) #basa la capacidad por tipo de cupo proporcionando los ratios correspondientes

travel_range_per_zone = {
    z: (2, 7)
    for z in capacity.keys()
}

cfg = Config(
    SIM_DURATION_MIN= 1440,
    TICK_MIN= 5, 
    STAY_TIME_DEFAULT= 25, 
    capacity= capacity, 
    demand_per_zone= {
        z: cap + random.randint(0, 10) for z, cap in capacity.items() #La demanda de 0 a 10 más que la oferta para formar colas
    }, 

    dist_walk={i: 100 + i*10 for i in range(NUM_ZONES)},
    dist_drive={i: 50 + i*5 for i in range(NUM_ZONES)},


    capacity_by_class_type=capacity_by_class_type,
    travel_range_per_zone=travel_range_per_zone,
    travel_cost=od_walk,  # Matriz OD para distancias caminando (Pie.csv)
    travel_cost_drive=od_drive,  # Matriz OD para distancias en vehículo (Carro.csv)
    DEBUG_ZONES=[9989, 9990, 9991, 9992, 9993, 9994, 9995, 9996, 9997, 9998, 9999]
)

# Calcular DEBUG_MAX_TICK_IDX para cubrir toda la simulación (24 horas)
# SIM_DURATION_MIN = 1440 minutos, TICK_MIN = 5 minutos
# 1440 / 5 = 288 ticks
cfg.DEBUG_MAX_TICK_IDX = (cfg.SIM_DURATION_MIN // cfg.TICK_MIN) + 1  # +1 para incluir el último tick

cfg.USE_REAL_CAPACITIES = True
cfg.REAL_CAPACITIES_PATH = "src/oferta_zer_lote.csv"
cfg.REAL_UNREGULATED_PATH = "src/oferta_via_nr.csv"

cfg.USE_REAL_TARIFFS = True
cfg.REAL_TARIFFS_TIPOLOGIAS_PATH = "src/oferta_tarifas_hexagonos_tipologias.csv"
cfg.REAL_TARIFFS_HEXAGONOS_PATH = "src/oferta_tarifas_hexagonos.csv"

cfg.USE_REAL_ENFORCEMENT = True
cfg.REAL_ENFORCEMENT_PATH = "src/palanca_controles.csv"

cfg.USE_REAL_PARKING_TIMES = True
cfg.REAL_PARKING_TIMES_PATH = "src/tiempos_parqueo.csv"

cfg.USE_REAL_DEMAND_WITH_CLUSTERS = True
cfg.REAL_DEMAND_CLUSTERS_PATH = "src/demanda_llegadas_con_perfil_conductual.csv"

# Configurar semilla de aleatoriedad para reproducibilidad
# Se puede establecer desde variable de entorno RANDOM_SEED o TEST_MODE
# También se puede establecer directamente: cfg.RANDOM_SEED = 42
if os.environ.get("TEST_MODE") == "1":
    # En modo de prueba, usar semilla por defecto si no está configurada
    if not hasattr(cfg, 'RANDOM_SEED') or cfg.RANDOM_SEED is None:
        cfg.RANDOM_SEED = DEFAULT_TEST_SEED
elif os.environ.get("RANDOM_SEED"):
    # Si hay variable de entorno RANDOM_SEED, usarla
    try:
        cfg.RANDOM_SEED = int(os.environ.get("RANDOM_SEED"))
    except ValueError:
        log_warn("RANDOM_SEED inválido en variable de entorno. Usando comportamiento aleatorio.", cfg)

# Desactivar sistema antiguo cuando USE_REAL_CAPACITIES está activo
# para evitar mezclar datos de diferentes fuentes
if cfg.USE_REAL_CAPACITIES:
    cfg.USE_ZER_FROM_CSV = False
    cfg.USE_OFFSTREET_FROM_CSV = False
else:
    # Sistema antiguo: solo si NO estamos usando datos reales
    cfg.USE_DECISION_TREE_V2 = True #Al activarse, iniciará la versión 2
    cfg.DEBUG_ZER_READ = True
    cfg.USE_ZER_FROM_CSV = True
    cfg.ZER_CSV_PATH = data_file("Hexagonos_ZER.csv")
    cfg.USE_OFFSTREET_FROM_CSV = True
    cfg.OFFSTREET_CSV_PATH = data_file("Hexagonos_capacidad2.csv")
cfg.travel_cost = od_walk  # Matriz OD para distancias caminando (Pie.csv)
cfg.travel_cost_drive = od_drive  # Matriz OD para distancias en vehículo (Carro.csv)
cfg.nearest_candidates_map = topk

# Inicializar sistema de logging (después de crear cfg, antes de cargar datos)
setup_logging(cfg)

# Sistema antiguo de Unregulated: solo si NO estamos usando datos reales
# IMPORTANTE: Si USE_REAL_CAPACITIES está activo, NO cargar Unregulated desde el sistema antiguo
# para evitar mezclar datos de diferentes fuentes. Los datos reales se cargan en load_capacity_data()
if not cfg.USE_REAL_CAPACITIES:
    unreg_cap = build_unregulated_capacity(
        csv_path=data_file("CapacidadesEquivalentes.csv")
    )

    for zid, caps_dict in unreg_cap.items():

        if zid not in cfg.capacity_by_class_type: #asegura que la zona exista en el dict global
            cfg.capacity_by_class_type[zid] = {}

        zone_caps = cfg.capacity_by_class_type[zid]

        #asegurar que la clase Unregulated exista
        if "Unregulated" not in zone_caps:
            zone_caps["Unregulated"] = {}

        #capacidad por tipo de vehículo
        for vt, cap_val in caps_dict.items():
            #se fuerza 0 en capacidad si es negativa o None
            zone_caps["Unregulated"][vt] = max(int(cap_val), 0)


def _minutes_to_hhmm_and_compact_local(m: int):
    h = (m // 60) % 24
    mm = m % 60
    return f"{h:02d}:{mm:02d}", f"{h:02d}{mm:02d}"

def _infer_tick_step(ticks: list[int]) -> int:
    if len(ticks) >= 2:
        return max(1, ticks[1] - ticks[0])
    return 5

def build_ticks_dataframe(metrics: dict[int, dict[str, list[int]]],
                          ticks: list[int]):
    """
    Construye el df de ticks
    """
    if not metrics or not ticks:
        return pd.DataFrame()

    any_zid = next(iter(metrics))
    type_cols = [k for k in metrics[any_zid].keys() if k.startswith("occ_")]
    class_cols = [k for k in metrics[any_zid].keys() if k.startswith("occCLS_")]

    base_cols = [
        "time_min", "time_hhmm", "time_hhmm_compact", "zone",
        "occupied", "queue", "arrivals", "enters", "leaves",
    ]
    fieldnames = base_cols + sorted(type_cols) + sorted(class_cols)

    step = _infer_tick_step(ticks)

    if ticks:
        ticks_export = list(ticks) + [ticks[-1] + step]
        has_boundary = True
    else:
        ticks_export = list(ticks)
        has_boundary = False

    rows: list[dict] = []
    n_ticks = len(ticks)

    for zid in sorted(list(metrics.keys())):
        m = metrics[zid]
        for i, t in enumerate(ticks_export):
            #si es fila de cierre repetimos el último estado observado
            src_idx = (n_ticks - 1) if (has_boundary and i == len(ticks_export) - 1) else i

            hhmm, hhmm_compact = _minutes_to_hhmm_and_compact_local(t)
            row = {
                "time_min": t,
                "time_hhmm": hhmm,
                "time_hhmm_compact": hhmm_compact,
                "zone": zid,
                "occupied": m["occupied"][src_idx],
                "queue": m["queue"][src_idx],
                "arrivals": m["arrivals"][src_idx],
                "enters": m["enters"][src_idx],
                "leaves": m["leaves"][src_idx],
            }
            for col in type_cols + class_cols:
                row[col] = m[col][src_idx]
            rows.append(row)

    return pd.DataFrame(rows, columns=fieldnames)

def build_agents_forwardfill_dataframe(
    agent_events: list[dict],
    ticks: list[int],
    fill_until_end: bool = True,
) -> pd.DataFrame:
    """Versión en memoria de export_agents_forwardfill_csv.""" #Legacy. Limpiar.
    if not agent_events or not ticks:
        return pd.DataFrame(columns=[
            "time_min", "time_hhmm", "time_hhmm_compact", "agent_id",
            "zone", "state", "vehicle_type", "parking_class",
        ])

    from collections import defaultdict as _dd
    by_agent = _dd(list)
    for ev in agent_events:
        if "agent_id" in ev and "time_min" in ev:
            by_agent[ev["agent_id"]].append(ev)
    for evs in by_agent.values():
        evs.sort(key=lambda e: e["time_min"])

    fieldnames = [
        "time_min", "time_hhmm", "time_hhmm_compact", "agent_id",
        "zone", "state", "vehicle_type", "parking_class",
    ]

    rows: list[dict] = []
    last_tick = ticks[-1]

    for aid, evs in by_agent.items():
        cur_zone = cur_state = cur_vt = cur_cls = None
        first_t = evs[0]["time_min"]
        last_agent_t = evs[-1]["time_min"]
        end_t = last_tick if fill_until_end else last_agent_t
        i = 0

        for t in ticks:
            if t < first_t:
                continue
            if t > end_t:
                break

            while i < len(evs) and evs[i]["time_min"] == t:
                e = evs[i]
                cur_state = e.get("state", cur_state)
                cur_zone  = e.get("zone", cur_zone)
                cur_vt    = e.get("vehicle_type", cur_vt)
                cur_cls   = e.get("parking_class", cur_cls)
                i += 1

            if cur_state is None:
                continue

            hhmm, hhmm_compact = _minutes_to_hhmm_and_compact_local(t)
            rows.append({
                "time_min": t,
                "time_hhmm": hhmm,
                "time_hhmm_compact": hhmm_compact,
                "agent_id": aid,
                "zone": cur_zone,
                "state": cur_state,
                "vehicle_type": cur_vt,
                "parking_class": cur_cls,
            })

    return pd.DataFrame(rows, columns=fieldnames)

def build_agent_events_dataframe(agent_events: list[dict]) -> pd.DataFrame:
    """Construye un dataframe de seguimiento de actividad (DE AGENTES) en memoria."""
    if not agent_events:
        return pd.DataFrame(columns=[
            "time_min", "time_hhmm", "time_hhmm_compact", "agent_id",
            "zone", "state", "vehicle_type", "parking_class",
        ])

    base_fields = [
        "time_min", "time_hhmm", "time_hhmm_compact", "agent_id",
        "zone", "state", "vehicle_type", "parking_class",
    ]
    extra: list[str] = []
    if any("event" in ev for ev in agent_events):
        extra.append("event")
    elif any("action" in ev for ev in agent_events):
        extra.append("action")
    if any("origin_zone" in ev for ev in agent_events):
        extra.append("origin_zone")
    if any("new_zone" in ev for ev in agent_events):
        extra.append("new_zone")

    fieldnames = base_fields + extra

    rows: list[dict] = []
    for ev in sorted(agent_events, key=lambda e: e.get("time_min", -1)):
        t = ev.get("time_min", 0)
        hhmm, hhmm_compact = _minutes_to_hhmm_and_compact_local(t)
        row = {k: ev.get(k) for k in fieldnames}
        row["time_hhmm"] = hhmm
        row["time_hhmm_compact"] = hhmm_compact
        rows.append(row)

    return pd.DataFrame(rows, columns=fieldnames)

def build_agents_dataframe(
    agent_events: list[dict],
    ticks: list[int],
    cfg,
    fill_until_end: bool = True,
) -> pd.DataFrame:
    """Construye un dataframe de seguimiento de actividad (GENERAL) en memoria."""
    if not agent_events or not ticks:
        return pd.DataFrame(columns=[
            "time_min", "time_hhmm", "time_hhmm_compact", "agent_id",
            "zone", "state", "vehicle_type", "parking_class",
        ])

    step = _infer_tick_step(ticks)
    ticks_to_use = list(ticks) + ([ticks[-1] + step] if ticks else [])

    if getattr(cfg, "EXPORT_EVENTS_ONLY", False):
        return build_agent_events_dataframe(agent_events)
    else:
        return build_agents_forwardfill_dataframe(
            agent_events,
            ticks_to_use,
            fill_until_end=fill_until_end,
        )

def _resolve_real_demand_csv(cfg) -> Optional[str]:
    #Configurable
    for attr in ("DEMANDA_CSV_PATH", "DEMAND_PER_ZONE_CSV_PATH"):
        p = getattr(cfg, attr, None)
        if p and os.path.exists(p):
            return p
    #En el cwd
    candidate = data_file("Demanda.csv")
    if candidate.exists():
        return str(candidate)
    return None

def _resolve_global_demand_csv(cfg) -> Optional[str]:
    for attr in ("DEMAND_CSV_PATH", "CSV_DEMAND_PATH", "PRECALC_DEMAND_PATH"):
        p = getattr(cfg, attr, None)
        if p and os.path.exists(p):
            return p

    #busca patrón precalc_demand_*.csv en cwd
    precalc_candidates = sorted(glob.glob("precalc_demand_*.csv"))
    if precalc_candidates:
        return precalc_candidates[0]

    for name in ("Demanda.csv", "demanda.csv"):
        if os.path.exists(name):
            return name
    return None

# ===== CARGAR DATOS REALES SI ESTÁN CONFIGURADOS =====
# IMPORTANTE: Si USE_REAL_CAPACITIES está activo, NO usar el sistema antiguo
# para evitar mezclar datos de diferentes fuentes
if cfg.USE_REAL_CAPACITIES:
    load_capacity_data(cfg)
    # Verificación rápida
    # Contar solo zonas que tienen datos REALES (capacidad > 0) de ZER o OffStreet
    zonas_con_datos_reales = {
        zid for zid, tipologias in cfg.capacity_by_class_type.items()
        if any(
            tipologia in ['ZER', 'OffStreet'] and 
            any(cap > 0 for cap in tipologias[tipologia].values())
            for tipologia in tipologias.keys()
        )
    }
    log_validate(f"Total zonas en sistema (de matriz OD): {len(cfg.capacity_by_class_type)}", cfg)
    log_validate(f"Zonas con datos REALES cargados del CSV (ZER/OffStreet > 0): {len(zonas_con_datos_reales)}", cfg)
    if zonas_con_datos_reales:
        sample_zid = list(zonas_con_datos_reales)[0]
        log_validate(f"Ejemplo zona {sample_zid}: {cfg.capacity_by_class_type[sample_zid]}", cfg)
    if cfg.unregulated_equivalents:
        log_validate(f"Equivalentes no regulados: {len(cfg.unregulated_equivalents)} zonas", cfg)

# Cargar tarifas (debe hacerse después de capacidades para calcular tarifas globales)
if cfg.USE_REAL_TARIFFS:
    load_tariff_data(cfg)
    # Verificación
    zonas_con_tarifas_tipologia = len(cfg.tarifas_by_tipologia)
    zonas_con_tarifas_agregadas = len(cfg.tarifas_agregadas)
    log_validate(f"Zonas con tarifas por tipología: {zonas_con_tarifas_tipologia}", cfg)
    log_validate(f"Zonas con tarifas agregadas: {zonas_con_tarifas_agregadas}", cfg)
    if cfg.tarifas_by_tipologia:
        sample_zid = list(cfg.tarifas_by_tipologia.keys())[0]
        #print(f"[TEST] Ejemplo tarifas por tipología zona {sample_zid}: {cfg.tarifas_by_tipologia[sample_zid]}")
    if cfg.tarifas_agregadas:
        sample_zid = list(cfg.tarifas_agregadas.keys())[0]
        #print(f"[TEST] Ejemplo tarifas agregadas zona {sample_zid}: {cfg.tarifas_agregadas[sample_zid]}")    

if cfg.USE_REAL_ENFORCEMENT:
    load_enforcement_data(cfg)
    # Verificación
    zonas_con_controles = len(cfg.controles_multa)
    log_validate(f"Zonas con controles de multa: {zonas_con_controles}", cfg)
    if cfg.controles_multa:
        sample_zid = list(cfg.controles_multa.keys())[0]
        #print(f"[TEST] Ejemplo controles zona {sample_zid}: {cfg.controles_multa[sample_zid]}")

if cfg.USE_REAL_PARKING_TIMES:
    load_parking_times_data(cfg)
    # Verificación
    zonas_con_tiempos = len(cfg.tiempos_parqueo)
    log_validate(f"Zonas con tiempos de parqueo: {zonas_con_tiempos}", cfg)
    if cfg.tiempos_parqueo:
        sample_zid = list(cfg.tiempos_parqueo.keys())[0]
        #print(f"[TEST] Ejemplo tiempos zona {sample_zid}: {cfg.tiempos_parqueo[sample_zid]}")

if cfg.USE_REAL_DEMAND_WITH_CLUSTERS:
    load_demand_with_clusters_data(cfg)
    zonas_con_demanda = len(cfg.demanda_by_zone_tick_cluster)
    total_ticks_con_demanda = sum(len(ticks) for ticks in cfg.demanda_by_zone_tick_cluster.values())
    log_validate(f"Zonas con demanda cargada: {zonas_con_demanda}", cfg)
    log_validate(f"Total ticks con demanda: {total_ticks_con_demanda}", cfg)
    if cfg.demanda_by_zone_tick_cluster:
        sample_zid = list(cfg.demanda_by_zone_tick_cluster.keys())[0]
        sample_ticks = list(cfg.demanda_by_zone_tick_cluster[sample_zid].keys())
        if sample_ticks:
            sample_tick = sample_ticks[0]
            log_validate(f"Ejemplo zona {sample_zid}, tick {sample_tick}: {cfg.demanda_by_zone_tick_cluster[sample_zid][sample_tick]}", cfg)    

# Sistema antiguo de capacidades: solo si NO estamos usando datos reales
# NOTA: apply_equivalent_vehicle_rule modifica ZER y Unregulated,
# por lo que no debe ejecutarse cuando USE_REAL_CAPACITIES está activo
if not cfg.USE_REAL_CAPACITIES:
    apply_offstreet_from_csv(cfg) #fuera de vía
    apply_zer_from_csv(cfg) #ZER
    apply_equivalent_vehicle_rule(cfg) #calcula equivalentes para ZER y Unregulated

def initialize_simulation_seed(cfg: Config):
    """
    Inicializa la semilla de aleatoriedad para la simulación.
    Prioridad:
    1. cfg.RANDOM_SEED (si está configurado)
    2. Variable de entorno RANDOM_SEED
    3. Variable de entorno TEST_MODE (usa semilla por defecto)
    4. Ninguna (comportamiento aleatorio)
    """
    seed = None
    
    # Prioridad 1: Semilla en Config
    if hasattr(cfg, 'RANDOM_SEED') and cfg.RANDOM_SEED is not None:
        seed = cfg.RANDOM_SEED
    
    # Prioridad 2: Variable de entorno RANDOM_SEED
    if seed is None:
        env_seed = os.environ.get("RANDOM_SEED")
        if env_seed:
            try:
                seed = int(env_seed)
            except ValueError:
                from log.simple_logger import log_warn
                log_warn(f"RANDOM_SEED inválido: {env_seed}", cfg)
    
    # Prioridad 3: TEST_MODE activo (usa semilla por defecto)
    if seed is None and os.environ.get("TEST_MODE") == "1":
        seed = DEFAULT_TEST_SEED
    
    # Establecer semilla si se encontró una
    if seed is not None:
        random.seed(seed)
        log_init(f"Semilla de simulación establecida: {seed}", cfg)
    else:
        log_init("No se estableció semilla - comportamiento aleatorio (no reproducible)", cfg)

def reset_config_data(cfg: Config):
    """
    Limpia todos los datos dinámicos de cfg que se cargan desde CSVs o se generan durante la simulación.
    Esto previene que datos de una ejecución previa contaminen la siguiente.
    
    IMPORTANTE: Esta función NO limpia atributos base de cfg que son necesarios para la inicialización
    (como capacity_by_class_type base inicializado con derive_capacity_by_class_type, travel_cost, etc.).
    Solo limpia datos que se cargan dinámicamente desde CSVs o se generan durante la simulación.
    
    Compatible con:
    - Sistema nuevo (USE_REAL_CAPACITIES=True): Limpia datos reales antes de recargarlos
    - Sistema antiguo (USE_REAL_CAPACITIES=False): Preserva estructura base, solo limpia datos dinámicos
    """
    # Limpiar datos reales cargados desde CSVs (solo si están activos)
    if cfg.USE_REAL_TARIFFS:
        if hasattr(cfg, 'tarifas_by_tipologia'):
            cfg.tarifas_by_tipologia.clear()
        if hasattr(cfg, 'tarifas_agregadas'):
            cfg.tarifas_agregadas.clear()
        if hasattr(cfg, 'tarifas_globales_agregadas'):
            cfg.tarifas_globales_agregadas.clear()
    
    if cfg.USE_REAL_ENFORCEMENT:
        if hasattr(cfg, 'controles_multa'):
            cfg.controles_multa.clear()
    
    if cfg.USE_REAL_PARKING_TIMES:
        if hasattr(cfg, 'tiempos_parqueo'):
            cfg.tiempos_parqueo.clear()
    
    if cfg.USE_REAL_DEMAND_WITH_CLUSTERS:
        if hasattr(cfg, 'demanda_by_zone_tick_cluster'):
            cfg.demanda_by_zone_tick_cluster.clear()
    
    if cfg.USE_REAL_CAPACITIES:
        if hasattr(cfg, 'unregulated_equivalents'):
            cfg.unregulated_equivalents.clear()
        # En modo datos reales, capacity_by_class_type se carga completamente desde CSV
        # Limpiar completamente porque load_capacity_data() lo reconstruirá desde cero
        if hasattr(cfg, 'capacity_by_class_type'):
            cfg.capacity_by_class_type.clear()
    # NOTA: Si USE_REAL_CAPACITIES=False, NO limpiar capacity_by_class_type
    # porque contiene la estructura base inicializada con derive_capacity_by_class_type
    # que se modifica por apply_offstreet_from_csv, apply_zer_from_csv, etc.
    
    # Limpiar datos dinámicos creados durante la simulación (siempre)
    # Estos se recrean en cada ejecución
    if hasattr(cfg, 'demand_by_zone_tick'):
        cfg.demand_by_zone_tick = None
    
    if hasattr(cfg, 'demand_vtype_schedule'):
        cfg.demand_vtype_schedule = None
    
    if hasattr(cfg, 'demand_cluster_info'):
        cfg.demand_cluster_info = None
    
    if hasattr(cfg, 'cluster_counters'):
        cfg.cluster_counters = {}
    
    if hasattr(cfg, 'current_demand_by_zone'):
        cfg.current_demand_by_zone = {}
    
    # travel_delay_min se recalcula en simulate(), limpiarlo por seguridad
    if hasattr(cfg, 'travel_delay_min'):
        cfg.travel_delay_min = None
    
    # Limpiar precalc_demand_by_tick si existe
    if hasattr(cfg, 'precalc_demand_by_tick'):
        cfg.precalc_demand_by_tick = None

def run_simulation(
    fill_until_end: bool = True,
    export_csv: bool = False,
):
    """Ejecuta una simulación y devuelve dataframes + métricas."""
    # Establecer semilla de aleatoriedad para reproducibilidad
    initialize_simulation_seed(cfg)
    
    # Reiniciar eventos de agentes para no acumular entre runs
    agent_events.clear()
    
    # Limpiar datos dinámicos de cfg para evitar contaminación entre ejecuciones
    reset_config_data(cfg)
    
    # Recargar datos reales después de limpiar (si están activos)
    # Esto asegura que cada ejecución tenga datos frescos del CSV actual
    if cfg.USE_REAL_CAPACITIES:
        load_capacity_data(cfg)
    
    if cfg.USE_REAL_TARIFFS:
        load_tariff_data(cfg)
    
    if cfg.USE_REAL_ENFORCEMENT:
        load_enforcement_data(cfg)
    
    if cfg.USE_REAL_PARKING_TIMES:
        load_parking_times_data(cfg)
    
    if cfg.USE_REAL_DEMAND_WITH_CLUSTERS:
        load_demand_with_clusters_data(cfg)
    
    # ===== NUEVO: Verificar si hay demanda con clusters =====
    if cfg.USE_REAL_DEMAND_WITH_CLUSTERS and cfg.demanda_by_zone_tick_cluster:
        # Usar demanda con clusters (ya cargada)
        log_init("Usando demanda con perfiles conductuales", cfg)
        
        # Pasar estructura con clusters directamente a preload_demand_all_zones
        # La función se encarga de agregar clusters para obtener total por tipo
        preload_demand_all_zones(
            cfg, 
            None,  # demand será construido internamente desde demanda_clusters
            demanda_clusters=cfg.demanda_by_zone_tick_cluster
        )

        # Verificar que demanda_by_zone_tick_cluster se preservó
        log_validate(f"demanda_by_zone_tick_cluster preservado: {bool(getattr(cfg, 'demanda_by_zone_tick_cluster', None))}", cfg)
        log_validate(f"Zonas en demanda_by_zone_tick_cluster: {len(cfg.demanda_by_zone_tick_cluster) if hasattr(cfg, 'demanda_by_zone_tick_cluster') else 0}", cfg)
        
        # Verificar que demand_by_zone_tick se creó
        log_validate(f"demand_by_zone_tick creado: {bool(getattr(cfg, 'demand_by_zone_tick', None))}", cfg)
        if hasattr(cfg, 'demand_by_zone_tick'):
            log_validate(f"Zonas en demand_by_zone_tick: {len(cfg.demand_by_zone_tick)}", cfg)
        
        # Verificar consistencia: comparar una zona específica
        if hasattr(cfg, 'demanda_by_zone_tick_cluster') and hasattr(cfg, 'demand_by_zone_tick'):
            sample_zid = list(cfg.demanda_by_zone_tick_cluster.keys())[0] if cfg.demanda_by_zone_tick_cluster else None
            if sample_zid:
                # Comparar agregación manual vs la que hizo preload_demand_all_zones
                sample_tick = list(cfg.demanda_by_zone_tick_cluster[sample_zid].keys())[0] if cfg.demanda_by_zone_tick_cluster[sample_zid] else None
                if sample_tick:
                    # Agregación manual
                    manual_sum = {}
                    for tipo_veh, clusters_dict in cfg.demanda_by_zone_tick_cluster[sample_zid][sample_tick].items():
                        manual_sum[tipo_veh] = sum(clusters_dict.values())
                    # Lo que guardó preload_demand_all_zones
                    stored = cfg.demand_by_zone_tick.get(sample_zid, {}).get(sample_tick, {})
                    log_validate(f"Zona {sample_zid}, tick {sample_tick}:", cfg)
                    log_validate(f"  Manual: {manual_sum}", cfg)
                    log_validate(f"  Stored: {stored}", cfg)
                    log_validate(f"  Coinciden: {manual_sum == stored}", cfg)

    else:
        # Código existente para demanda tradicional
        real_csv = _resolve_real_demand_csv(cfg)
        if real_csv:
            per_zone_map = build_demand_per_zone_demanda(
                real_csv,
                sep=";",
                mark="start",
                tick_min=cfg.TICK_MIN,
            )
            preload_demand_all_zones(cfg, per_zone_map)
        else:
            global_csv = _resolve_global_demand_csv(cfg)
            if global_csv:
                dmap = build_demand(global_csv)  #{minute -> {'Car','Motorbike','Truck','Bus'}}
                preload_demand_all_zones(cfg, dmap)
                log_load(f"global loaded from {global_csv} | minutes={len(dmap)}", cfg)
            else:
                log_warn("No demand CSV found (neither Demanda.csv nor precalc_demand*.csv).", cfg)
    
    log_validate(f"demand_by_zone_tick present?: {bool(getattr(cfg, 'demand_by_zone_tick', None))}", cfg)

    if getattr(cfg, "DEBUG_OFFSTREET_READ", False):
        log_sim_zone("\nOffStreet PRE-SIM:", cfg)
        for zid in (944, 945, 946, 947):
            log_sim_zone(
                f"  Zona {zid}: {cfg.capacity_by_class_type.get(zid, {}).get('OffStreet', {})}",
                cfg
            )

    t0 = time.perf_counter()
    metrics, summary, ticks = simulate(cfg) #engine.py
    t1 = time.perf_counter()

    if getattr(cfg, "DEBUG_OFFSTREET_READ", False):
        log_sim_zone("\nOffStreet POST-SIM:", cfg)
        for zid in (944, 945, 946, 947):
            log_sim_zone(
                f"  Zona {zid}: {cfg.capacity_by_class_type.get(zid, {}).get('OffStreet', {})}",
                cfg
            )
    
    exec_time = t1 - t0

    #Construir dataframes en memoria
    ticks_df = build_ticks_dataframe(metrics, ticks)
    agents_df = build_agents_dataframe(
        agent_events,
        ticks,
        cfg,
        fill_until_end=fill_until_end,
    )

    #Export opcional para compatibilidad
    if export_csv:
        export_ticks_csv(metrics, ticks, "ticks.csv")
        export_agents_csv_router(
            agent_events,
            ticks,
            "agents_ticks.csv",
            cfg,
            fill_until_end=fill_until_end,
        )
        log_load("CSVs created: ticks.csv, agents_ticks.csv", cfg)

    log_perf(f"Tiempo de ejecución: {exec_time:.3f} s", cfg)

    # ===== EXPORTACIÓN CONDICIONAL PARA PRUEBAS (TEST_MODE=1) =====
    # Solo se activa con variable de entorno TEST_MODE=1
    # No afecta ejecución normal
    if os.getenv("TEST_MODE") == "1":
        import pickle
        from pathlib import Path
        
        # Exportar datos disponibles en main.py
        # Nota: agents_final y scheduled_relocs se exportan desde engine.py
        # Aquí solo exportamos lo que está disponible en main.py
        test_results_path = Path("test_results_temp.pkl")
        
        # Cargar resultados existentes (engine.py ya exportó agents_final y scheduled_relocs)
        test_results = {}
        if test_results_path.exists():
            try:
                with open(test_results_path, "rb") as f:
                    test_results = pickle.load(f)
            except:
                pass
        
        # Agregar datos de main.py
        test_results["agent_events"] = agent_events.copy()  # Copia, no referencia
        test_results["exec_time"] = exec_time
        test_results["ticks"] = ticks
        
        # Guardar (engine.py ya guardó, pero actualizamos con datos de main.py)
        with open(test_results_path, "wb") as f:
            pickle.dump(test_results, f)
        
        log_init(f"[TEST_MODE] Resultados de main.py exportados: {len(agent_events)} eventos", cfg)

    # ===== EXPORTACIÓN CONDICIONAL PARA PRUEBAS (TEST_MODE=1) =====
    # Solo se activa con variable de entorno TEST_MODE=1
    # No afecta ejecución normal
    if os.getenv("TEST_MODE") == "1":
        import pickle
        from pathlib import Path
        
        # Exportar datos disponibles en main.py
        # Nota: agents_final y scheduled_relocs se exportan desde engine.py
        # Aquí solo exportamos lo que está disponible en main.py
        test_results_path = Path("test_results_temp.pkl")
        
        # Cargar resultados existentes (engine.py ya exportó agents_final y scheduled_relocs)
        test_results = {}
        if test_results_path.exists():
            try:
                with open(test_results_path, "rb") as f:
                    test_results = pickle.load(f)
            except:
                pass
        
        # Agregar datos de main.py
        test_results["agent_events"] = agent_events.copy()  # Copia, no referencia
        test_results["exec_time"] = exec_time
        test_results["ticks"] = ticks
        
        # Guardar (engine.py ya guardó, pero actualizamos con datos de main.py)
        with open(test_results_path, "wb") as f:
            pickle.dump(test_results, f)
        
        print(f"[TEST_MODE] Resultados de main.py exportados: {len(agent_events)} eventos")

    return ticks_df, agents_df, metrics, summary, exec_time


if __name__ == "__main__":
    import sys
    try:
        run_simulation(fill_until_end=True, export_csv=False)
        sys.exit(0)
    except Exception as e:
        import traceback
        print(f"\n[ERROR] Excepción no capturada en main.py: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)