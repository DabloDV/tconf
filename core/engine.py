from collections import defaultdict, deque
from typing import Dict, List, Tuple, Optional
from debug.trace_csv import TickTraceCSV

import random
import os

from config import (
    Config, Agent, Zone,
    RELOCATE_PROB, INTRA_RECLASS_PROB, QUEUE_RELOCATE_PROB,
)

# ===== DEBUG: Listas centralizadas para filtrado =====
# Zonas de interés para debug
ZONAS_DEBUG = [68, 51, 581, 791, 963, 20, 9999, 9994]  # Agregadas 9999 y 9994 para pruebas
# Agentes de interés para seguimiento completo
AGENTES_DEBUG_FLUJO = [214716, 117237, 0]  # Agregado agente 0 para pruebas
from core.state import build_zones, build_tick_list
from policies.arrival import build_arrival_schedule, sample_vehicle_type_flat, sample_parking_class
from policies.arrival_demand import build_arrival_schedule_from_vtype
from policies.relocation import (
    process_scheduled_relocations,
    process_scheduled_reclass,
    pick_other_class_in_zone,
    precalc_nearest_candidates,
    pick_nearest_zone,
)
from policies.admission import process_leaves, park, admit_from_queue
from metrics.series import (
    get_vehicle_types, get_parking_classes,
    init_metrics_store, snapshot, aggregate_hour
)
from log.events import log_agent_event, agent_events
from log.simple_logger import (
    log_init, log_validate, log_load, log_process,
    log_sim_agent, log_sim_zone, log_sim_tick, log_perf,
    log_warn
)
from utils.timers import Timers

from inout.demand_precalc import build_demand
from inout.demand_preload import preload_demand_all_zones, PARAMS
from debug.trace_csv import close_decision_trace

# --------------------------------------------------------------------
# Construye schedule por tipo tomando cfg.demand_by_zone_tick.
#   cfg.demand_by_zone_tick: {zid -> {minute -> {"Car","Motorbike","Truck","Bus": int}}}
# Devuelve {zid -> [ {tipo->int} por cada minuto en tick_list ] }
# --------------------------------------------------------------------
def _build_vtype_schedule_from_preloaded(cfg: Config,
                                         zones: Dict[int, Zone],
                                         tick_list: List[int]) -> Optional[Dict[int, List[Dict[str, int]]]]:
    """
    Versión adaptada que:
    1. Usa demanda tradicional si está disponible
    2. Usa demanda con clusters si está disponible (agregando clusters)
    3. Preserva información de clusters en cfg para uso futuro
    """
    VEH_ORDER = ("Car", "Motorbike", "Truck", "Bus")
    zero = {vt: 0 for vt in VEH_ORDER}
    
    # Prioridad: demanda con clusters si está disponible
    demanda_clusters = getattr(cfg, "demanda_by_zone_tick_cluster", None)
    per_zone = getattr(cfg, "demand_by_zone_tick", None)
       # Verificación de qué datos están disponibles
    log_validate(f"demanda_by_zone_tick_cluster disponible: {bool(demanda_clusters)}", cfg)
    if demanda_clusters:
        log_validate(f"Zonas en demanda_clusters: {len(demanda_clusters)}", cfg)
        sample_zid = list(demanda_clusters.keys())[0] if demanda_clusters else None
        if sample_zid:
            sample_ticks = list(demanda_clusters[sample_zid].keys())
            if sample_ticks:
                sample_tick = sample_ticks[0]
                log_validate(f"Ejemplo demanda_clusters zona {sample_zid}, tick {sample_tick}: {demanda_clusters[sample_zid][sample_tick]}", cfg)

    log_validate(f"demand_by_zone_tick disponible: {bool(per_zone)}", cfg)

    # Si hay demanda con clusters, usarla (agregando clusters)
    if demanda_clusters:
        # Estructura sparse: {zona_id: {tick_min: {tipo_veh: cantidad}}}
        # Solo almacena zonas y ticks con demanda > 0
        schedule: Dict[int, Dict[int, Dict[str, int]]] = {}
        zone_keys = sorted(list(zones.keys()))
        csv_keys = sorted(list(demanda_clusters.keys()))
        
        # Mapeo de zonas (similar a código existente)
        if set(zone_keys) == set(csv_keys):
            mapping = {zid: zid for zid in zone_keys}
            mode = "id_match"
        elif len(zone_keys) == len(csv_keys) and len(zone_keys) > 0:
            mapping = {zk: ck for zk, ck in zip(zone_keys, csv_keys)}
            mode = "order_zip"
        else:
            # Sin mapeo: solo incluir zonas que están en el CSV
            mapping = None
            mode = "sparse_real_data_only"
        
        for zid in zone_keys:
            if mapping:
                src = mapping[zid]
                zmap = demanda_clusters.get(src, {})
            else:
                # Sin mapeo: solo usar datos si la zona está en el CSV
                zmap = demanda_clusters.get(zid, {})
            
            # Solo crear entrada en schedule si hay datos reales
            if zmap:
                schedule[zid] = {}
                # IMPORTANTE: Ordenar ticks para garantizar reproducibilidad en construcción de schedule
                for tick_min in sorted(zmap.keys()):
                    tipos_dict = zmap[tick_min]
                    payload = {}
                    # IMPORTANTE: Ordenar tipos de vehículo para garantizar reproducibilidad
                    for tipo_veh in VEH_ORDER:
                        if tipo_veh in tipos_dict:
                            clusters_dict = tipos_dict[tipo_veh]
                            # Agregar todos los clusters para obtener total
                            total = sum(clusters_dict.values())
                            if total > 0:
                                payload[tipo_veh] = total
                    
                    # Solo agregar tick si hay demanda > 0
                    if payload:
                        schedule[zid][tick_min] = payload
        
        # Guardar información de clusters para uso en process_arrivals_for_tick
        # Estructura: {zona_id: {minuto: {tipo_vehiculo: {cluster_id: cantidad}}}}
        setattr(cfg, "demand_cluster_info", demanda_clusters)
        
        zonas_con_demanda = len(schedule)
        ticks_totales = sum(len(ticks) for ticks in schedule.values())
        log_process(f"demand mapping mode: {mode} (sparse, solo datos reales); zonas_engine={len(zone_keys)} zonas_csv={len(csv_keys)} zonas_con_demanda={zonas_con_demanda} ticks_con_demanda={ticks_totales}", cfg)
        return schedule
    
    # Código existente para demanda tradicional
    if not per_zone:
        return None

    zero = {vt: 0 for vt in VEH_ORDER}
    zone_keys = sorted(list(zones.keys()))
    csv_keys  = sorted(list(per_zone.keys()))

    #Primer filtro o intento: llaves idénticas
    if set(zone_keys) == set(csv_keys):
        mapping = {zid: zid for zid in zone_keys}
        mode = "id_match"
    #Segundo filtro o intento: si hay mismo tamaño entonces emparejar por orden
    elif len(zone_keys) == len(csv_keys) and len(zone_keys) > 0:
        mapping = {zk: ck for zk, ck in zip(zone_keys, csv_keys)}
        mode = "order_zip"
    else:
        mapping = None
        mode = "uniform_broadcast_from_csv_avg"

    schedule: Dict[int, List[Dict[str, int]]] = {}

    if mapping is not None:
        for zid in zone_keys:
            src = mapping[zid]
            zmap = per_zone.get(src, {})
            vec: List[Dict[str, int]] = []
            for minute in tick_list:
                payload = zmap.get(minute, zero)
                vec.append({
                    "Car":       max(int(payload.get("Car", 0)), 0),
                    "Motorbike": max(int(payload.get("Motorbike", 0)), 0),
                    "Truck":     max(int(payload.get("Truck", 0)), 0),
                    "Bus":       max(int(payload.get("Bus", 0)), 0),
                })
            schedule[zid] = vec
    else:
        #Último intento: promediar demanda CSV y repartir a todas las zonas
        agg: Dict[int, Dict[str, int]] = {}
        n_src = max(1, len(csv_keys))
        for zmap in per_zone.values():
            for minute, payload in zmap.items():
                dst = agg.setdefault(minute, {"Car": 0, "Motorbike": 0, "Truck": 0, "Bus": 0})
                for vt in VEH_ORDER:
                    dst[vt] += int(payload.get(vt, 0))
        #promedio por zona de origen
        for minute, payload in agg.items():
            for vt in VEH_ORDER:
                payload[vt] = int(round(payload[vt] / float(n_src)))

        for zid in zone_keys:
            vec: List[Dict[str, int]] = []
            for minute in tick_list:
                payload = agg.get(minute, zero)
                vec.append({
                    "Car":       max(int(payload.get("Car", 0)), 0),
                    "Motorbike": max(int(payload.get("Motorbike", 0)), 0),
                    "Truck":     max(int(payload.get("Truck", 0)), 0),
                    "Bus":       max(int(payload.get("Bus", 0)), 0),
                })
            schedule[zid] = vec

    log_process(f"demand mapping mode: {mode}; zones_engine={len(zone_keys)} zones_csv={len(csv_keys)}", cfg)
    return schedule

def assign_agent_cluster_from_params(agent: Agent) -> None:
    """
    Asigna un cluster_id al agente usando PARAMS (parametros_modelo.json).
    Por ahora: sorteo uniforme entre los clusters definidos para su tipo.
    DEPRECADO: Se usa solo como fallback cuando no hay demanda con clusters.
    """
    vt = agent.vehicle_type
    if vt == "Car":
        model_key = "Auto"
    elif vt == "Motorbike":
        model_key = "Moto"
    else:
        # Para Bus/Truck/Bicycle no aplicamos el modelo de migración por ahora.
        return

    try:
        cluster_keys = list(PARAMS[model_key]["WTP_k"].keys())
    except Exception:
        return

    if not cluster_keys:
        return

    agent.profile_label = random.choice(cluster_keys)


def assign_agent_cluster_from_demand(
    agent: Agent,
    zone_id: int,
    tick_minutes: int,
    cfg: Config
) -> bool:
    """
    Asigna un cluster_id al agente desde la demanda real con clusters.
    Garantiza asignación estricta: las cantidades asignadas coinciden exactamente
    con las demandas del CSV.
    
    Args:
        agent: Agente al que asignar cluster
        zone_id: ID de la zona donde llegó el agente
        tick_minutes: Minuto actual de la simulación
        cfg: Configuración con demand_cluster_info y cluster_counters
    
    Returns:
        True si se asignó cluster, False si no hay clusters disponibles
    """
    # Verificar si hay demanda con clusters
    demanda_clusters = getattr(cfg, "demand_cluster_info", None)
    if not demanda_clusters:
        return False
    
    # Obtener datos de clusters para esta zona y tick
    zona_data = demanda_clusters.get(zone_id, {})
    tick_data = zona_data.get(tick_minutes, {})
    tipo_data = tick_data.get(agent.vehicle_type, {})
    
    if not tipo_data:
        # No hay clusters para este tipo de vehículo en este tick/zona
        return False
    
    # Inicializar contadores si no existen
    if not hasattr(cfg, "cluster_counters"):
        cfg.cluster_counters = {}
    counters = cfg.cluster_counters
    
    # Inicializar contador para esta zona/tick/tipo si no existe
    key = (zone_id, tick_minutes, agent.vehicle_type)
    if key not in counters:
        # Inicializar con copia de la demanda original
        # IMPORTANTE: Ordenar por cluster_id para garantizar reproducibilidad
        # El orden del diccionario afecta la iteración posterior en clusters_disponibles
        counters[key] = {cluster_id: cantidad for cluster_id, cantidad in sorted(tipo_data.items())}
    
    counter = counters[key]
    
    # Filtrar clusters disponibles (con cantidad > 0)
    clusters_disponibles = {
        cluster_id: cantidad_restante 
        for cluster_id, cantidad_restante in counter.items() 
        if cantidad_restante > 0
    }
    
    if not clusters_disponibles:
        # No hay clusters disponibles (todos agotados)
        return False
    
    # Asignar cluster proporcionalmente a las cantidades restantes
    total_restante = sum(clusters_disponibles.values())
    if total_restante <= 0:
        return False
    
    # Crear lista de clusters con pesos
    # IMPORTANTE: Ordenar por cluster_id para garantizar reproducibilidad
    # El orden de los pesos en random.choices() afecta el resultado incluso con la misma semilla
    clusters_list = []
    pesos = []
    for cluster_id, cantidad in sorted(clusters_disponibles.items()):
        clusters_list.append(cluster_id)
        pesos.append(cantidad / total_restante)
    
    # Muestrear cluster proporcionalmente
    cluster_asignado = random.choices(clusters_list, weights=pesos, k=1)[0]
    
    # Decrementar contador
    counter[cluster_asignado] = counter[cluster_asignado] - 1
    
    # Asignar al agente
    agent.profile_label = cluster_asignado
    
    # DEBUG: Solo para zonas/agentes en lista
    if zone_id in ZONAS_DEBUG or agent.id in AGENTES_DEBUG_FLUJO:
        log_process(f"A{agent.id} -> cluster {cluster_asignado} (zona {zone_id}, {agent.vehicle_type})", cfg)
    
    return True

def process_arrivals_for_tick(
    now: int,
    tick_idx: int,
    zones: Dict[int, Zone],
    arrivals_schedule: Optional[Dict[int, List[int]]],
    agents: Dict[int, Agent],
    next_id_ref: Dict[str, int],
    cfg: Config,
    scheduled_relocs: Dict[int, List[Tuple[int, int, int]]],
    departures_at: Dict[int, List[Tuple[int, int]]],
    scheduled_reclass: Dict[int, List[Tuple[int, int, str]]],
    exited_agents_snapshot: Optional[Dict[int, Dict]] = None,
    departures_at_snapshot: Optional[Dict[int, List[Tuple[int, int]]]] = None,
) -> Tuple[Dict[int, int], Dict[int, int]]:
    arrivals_by_zone = defaultdict(int)
    enters_direct = defaultdict(int)

    use_external = bool(getattr(cfg, "USE_EXTERNAL_DEMAND", False) and getattr(cfg, "demand_vtype_schedule", None))

    for zid in sorted(zones.keys()):
        z = zones[zid]

        vtype_counts = None
        if use_external:
            schedule_data = cfg.demand_vtype_schedule.get(z.id)
            if schedule_data is not None:
                if isinstance(schedule_data, list):
                    vtype_counts = schedule_data[tick_idx] if 0 <= tick_idx < len(schedule_data) else None
                elif isinstance(schedule_data, dict):
                    vtype_counts = schedule_data.get(now)
            debug_max_tick_idx = getattr(cfg, "DEBUG_MAX_TICK_IDX", 288)
            if z.id in getattr(cfg, "DEBUG_ZONES", []) and tick_idx < debug_max_tick_idx and vtype_counts is not None:
                log_sim_tick(f"arrivals t={now} idx={tick_idx} zone={z.id} vtype_counts={vtype_counts}", cfg)

        if vtype_counts:
            n_new = sum(max(0, int(v)) for v in vtype_counts.values())
        else:
            if arrivals_schedule is not None and z.id in arrivals_schedule:
                zone_schedule = arrivals_schedule[z.id]
                if isinstance(zone_schedule, list):
                    n_new = zone_schedule[tick_idx] if 0 <= tick_idx < len(zone_schedule) else 0
                else:
                    n_new = zone_schedule.get(now, 0)
            else:
                n_new = 0

        if n_new <= 0:
            continue

        arrivals_by_zone[z.id] = n_new

        if vtype_counts:
            vt_iter: List[str] = []
            VEH_ORDER = ("Car", "Motorbike", "Truck", "Bus")
            for vt in VEH_ORDER:
                if vt in vtype_counts:
                    cnt = vtype_counts[vt]
                    cnt_i = max(0, int(cnt))
                    if cnt_i > 0:
                        vt_iter.extend([vt] * cnt_i)
            if len(vt_iter) > n_new:
                vt_iter = vt_iter[:n_new]
            elif len(vt_iter) < n_new:
                vt_iter.extend([sample_vehicle_type_flat(z) for _ in range(n_new - len(vt_iter))])
        else:
            vt_iter = [sample_vehicle_type_flat(z) for _ in range(n_new)]

        for _ in range(n_new):
            veh = vt_iter.pop() if vt_iter else sample_vehicle_type_flat(z)
            zref = z

            if getattr(cfg, "USE_ALTERNATIVE_4_ARRIVAL", False):
                aid = next_id_ref["v"]
                next_id_ref["v"] += 1
                agent = Agent(
                    id=aid,
                    vehicle_type=veh,
                    parking_class=None,
                    target_zone=zref.id,
                    arrival_time=now,
                    stay_time=0,
                    state="searching",
                    origin_zone=zref.id,
                    current_zone=zref,
                )

                agents[aid] = agent

                if cfg.USE_REAL_DEMAND_WITH_CLUSTERS:
                    cluster_asignado = assign_agent_cluster_from_demand(agent, zref.id, now, cfg)
                    if not cluster_asignado:
                        assign_agent_cluster_from_params(agent)
                else:
                    assign_agent_cluster_from_params(agent)

                from policies.relocation import check_zone_has_capacity_for_vehicle_type, get_valid_neighbors_with_capacity
                debug_agente_activo = aid in AGENTES_DEBUG_FLUJO

                if cfg.USE_REAL_CAPACITIES and not check_zone_has_capacity_for_vehicle_type(zref, veh, cfg):
                    valid_neighbors = get_valid_neighbors_with_capacity(cfg, zref.id, veh, zones)

                    if valid_neighbors:
                        from policies.relocation import travel_delay_between, ceil_to_tick
                        dest_zid = valid_neighbors[0]
                        delay = travel_delay_between(zref.id, dest_zid, cfg)
                        arrival_tick = ceil_to_tick(now, delay, cfg.TICK_MIN)

                        scheduled_relocs.setdefault(arrival_tick, []).append((aid, dest_zid, zref.id))
                        agents[aid].state = "migrating"

                        if zref.id in ZONAS_DEBUG or debug_agente_activo:
                            log_sim_agent(f"A{aid}: migra {zref.id}->{dest_zid} (tick {arrival_tick})", cfg)

                        log_agent_event(
                            now, aid, zref.id, "migrating", "MIGRATE_IMMEDIATE", veh, None,
                            origin_zone=zref.id, new_zone=dest_zid
                        )
                        continue
                    else:
                        agents[aid].state = "exiting"
                        agents[aid].exit_reason = "no_valid_neighbors_with_capacity"
                        departure_tick = now + cfg.TICK_MIN
                        departures_at.setdefault(departure_tick, []).append((aid, zref.id))

                        if os.getenv("TEST_MODE") == "1" and exited_agents_snapshot is not None:
                            exited_agents_snapshot[aid] = {
                                "state": "exiting",
                                "exit_reason": "no_valid_neighbors_with_capacity",
                                "parking_class": None,
                                "vehicle_type": veh,
                                "origin_zone": zref.id,
                                "target_zone": zref.id,
                            }
                            if departures_at_snapshot is not None:
                                if departure_tick not in departures_at_snapshot:
                                    departures_at_snapshot[departure_tick] = []
                                departures_at_snapshot[departure_tick].append((aid, zref.id))

                        if zref.id in ZONAS_DEBUG or debug_agente_activo:
                            log_sim_agent(f"A{aid}: sale del sistema (zona {zref.id}, sin vecinos)", cfg)

                        log_agent_event(now, aid, zref.id, "exiting", "EXIT", veh, None, origin_zone=zref.id)
                        continue

                from policies.agent_decision import decision_tree_tick_optimized, DecisionOutcome
                from policies.relocation import nearest_candidates
                from inout.demand_preload import PARAMS

                neighbor_ids = nearest_candidates(cfg, zref.id)
                neighbor_zones_list = [zones[nz] for nz in neighbor_ids if nz in zones]

                outcome: DecisionOutcome = decision_tree_tick_optimized(
                    agent=agent,
                    current_zone=zref,
                    neighbor_zones=neighbor_zones_list,
                    cfg=cfg,
                    params_model=PARAMS,
                    now=now,
                )

                if outcome.migrated:
                    if outcome.dest_zone_id and outcome.dest_zone_id in zones:
                        from policies.relocation import travel_delay_between, ceil_to_tick
                        dest_zid = outcome.dest_zone_id
                        delay = travel_delay_between(zref.id, dest_zid, cfg)
                        arrival_tick = ceil_to_tick(now, delay, cfg.TICK_MIN)

                        scheduled_relocs.setdefault(arrival_tick, []).append((aid, dest_zid, zref.id))
                        agents[aid].state = "migrating"

                        if zref.id in ZONAS_DEBUG or debug_agente_activo:
                            log_sim_agent(f"A{aid}: migra {zref.id}->{dest_zid} (tick {arrival_tick})", cfg)

                        log_agent_event(
                            now, aid, zref.id, "migrating", "MIGRATE_IMMEDIATE", veh, None,
                            origin_zone=zref.id, new_zone=dest_zid
                        )
                        continue

                    agents[aid].state = "exiting"
                    agents[aid].exit_reason = "decision_migrated_no_dest"
                    departure_tick = now + cfg.TICK_MIN
                    departures_at.setdefault(departure_tick, []).append((aid, zref.id))
                    log_agent_event(now, aid, zref.id, "exiting", "EXIT", veh, agent.parking_class, origin_zone=zref.id)
                    continue

                elif outcome.choose_illegal:
                    agent.parking_class = "Unregulated"

                    if park(aid, zref, now, agents, cfg.STAY_TIME_DEFAULT, departures_at, cfg):
                        enters_direct[zref.id] += 1
                        if debug_agente_activo or zref.id in ZONAS_DEBUG:
                            log_sim_agent(f"A{aid}: parqueó ilegal (zona {zref.id})", cfg)
                        log_agent_event(now, aid, zref.id, "parked", "ENTER", veh, "Unregulated")
                    else:
                        from policies.agent_decision import get_free_capacity_fast
                        illegal_cap = get_free_capacity_fast(zref, "Unregulated", veh)
                        if illegal_cap > 0:
                            if park(aid, zref, now, agents, cfg.STAY_TIME_DEFAULT, departures_at, cfg):
                                enters_direct[zref.id] += 1
                                if debug_agente_activo or zref.id in ZONAS_DEBUG:
                                    log_sim_agent(f"A{aid}: parqueó ilegal (zona {zref.id}) - reintento exitoso", cfg)
                                log_agent_event(now, aid, zref.id, "parked", "ENTER", veh, "Unregulated")
                            else:
                                zref.queues_by_group.setdefault(("Unregulated", veh), deque()).append(aid)
                                agents[aid].state = "waiting"
                                if debug_agente_activo or zref.id in ZONAS_DEBUG:
                                    log_sim_agent(f"A{aid}: en cola ilegal (zona {zref.id})", cfg)
                                log_agent_event(now, aid, zref.id, "waiting", "QUEUE", veh, "Unregulated")
                        else:
                            valid_neighbors = get_valid_neighbors_with_capacity(cfg, zref.id, veh, zones)
                            if valid_neighbors:
                                from policies.relocation import travel_delay_between, ceil_to_tick
                                dest_zid = valid_neighbors[0]
                                delay = travel_delay_between(zref.id, dest_zid, cfg)
                                arrival_tick = ceil_to_tick(now, delay, cfg.TICK_MIN)
                                scheduled_relocs.setdefault(arrival_tick, []).append((aid, dest_zid, zref.id))
                                agents[aid].state = "migrating"
                                log_agent_event(
                                    now, aid, zref.id, "migrating", "MIGRATE_IMMEDIATE", veh, "Unregulated",
                                    origin_zone=zref.id, new_zone=dest_zid
                                )
                                continue

                            agents[aid].state = "exiting"
                            agents[aid].exit_reason = "no_valid_neighbors_after_park_fail"
                            departure_tick = now + cfg.TICK_MIN
                            departures_at.setdefault(departure_tick, []).append((aid, zref.id))
                            log_agent_event(now, aid, zref.id, "exiting", "EXIT", veh, agent.parking_class, origin_zone=zref.id)
                            continue

                elif outcome.chosen_legal_type:
                    t = (outcome.chosen_legal_type or "").lower()
                    if t in ("zer", "zona_zer", "z.e.r"):
                        pcls = "ZER"
                    elif t in ("lote", "offstreet", "off_street"):
                        pcls = "OffStreet"
                    else:
                        pcls = "OffStreet"
                    agent.parking_class = pcls

                    if park(aid, zref, now, agents, cfg.STAY_TIME_DEFAULT, departures_at, cfg):
                        enters_direct[zref.id] += 1
                        if debug_agente_activo or zref.id in ZONAS_DEBUG:
                            log_sim_agent(f"A{aid}: parqueó (zona {zref.id}, {pcls})", cfg)
                        log_agent_event(now, aid, zref.id, "parked", "ENTER", veh, pcls)
                    else:
                        from policies.agent_decision import get_free_capacity_fast
                        legal_cap = get_free_capacity_fast(zref, pcls, veh)
                        if legal_cap > 0:
                            if park(aid, zref, now, agents, cfg.STAY_TIME_DEFAULT, departures_at, cfg):
                                enters_direct[zref.id] += 1
                                if debug_agente_activo or zref.id in ZONAS_DEBUG:
                                    log_sim_agent(f"A{aid}: parqueó (zona {zref.id}, {pcls}) - reintento exitoso", cfg)
                                log_agent_event(now, aid, zref.id, "parked", "ENTER", veh, pcls)
                            else:
                                zref.queues_by_group.setdefault((pcls, veh), deque()).append(aid)
                                agents[aid].state = "waiting"
                                if debug_agente_activo or zref.id in ZONAS_DEBUG:
                                    log_sim_agent(f"A{aid}: en cola (zona {zref.id}, {pcls})", cfg)
                                log_agent_event(now, aid, zref.id, "waiting", "QUEUE", veh, pcls)
                        else:
                            valid_neighbors = get_valid_neighbors_with_capacity(cfg, zref.id, veh, zones)
                            if valid_neighbors:
                                from policies.relocation import travel_delay_between, ceil_to_tick
                                dest_zid = valid_neighbors[0]
                                delay = travel_delay_between(zref.id, dest_zid, cfg)
                                arrival_tick = ceil_to_tick(now, delay, cfg.TICK_MIN)
                                scheduled_relocs.setdefault(arrival_tick, []).append((aid, dest_zid, zref.id))
                                agents[aid].state = "migrating"
                                log_agent_event(
                                    now, aid, zref.id, "migrating", "MIGRATE_IMMEDIATE", veh, pcls,
                                    origin_zone=zref.id, new_zone=dest_zid
                                )
                                continue

                            agents[aid].state = "exiting"
                            agents[aid].exit_reason = "no_valid_neighbors_after_park_fail"
                            departure_tick = now + cfg.TICK_MIN
                            departures_at.setdefault(departure_tick, []).append((aid, zref.id))
                            log_agent_event(now, aid, zref.id, "exiting", "EXIT", veh, agent.parking_class, origin_zone=zref.id)
                            continue

                else:
                    agents[aid].state = "exiting"
                    agents[aid].exit_reason = "decision_no_action"
                    departure_tick = now + cfg.TICK_MIN
                    departures_at.setdefault(departure_tick, []).append((aid, zref.id))
                    log_agent_event(now, aid, zref.id, "exiting", "EXIT", veh, agent.parking_class, origin_zone=zref.id)
                    continue

                continue

            pcls = sample_parking_class(z)

            if random.random() < RELOCATE_PROB:
                new_cls = pick_other_class_in_zone(zref, pcls, veh)
                if new_cls and new_cls != pcls:
                    pcls = new_cls

            aid = next_id_ref["v"]
            next_id_ref["v"] += 1
            agent = Agent(
                id=aid,
                vehicle_type=veh,
                parking_class=pcls,
                target_zone=zref.id,
                arrival_time=now,
                stay_time=0,
                state="searching",
                origin_zone=zref.id,
                current_zone=zref,
            )

            agents[aid] = agent

            if cfg.USE_REAL_DEMAND_WITH_CLUSTERS:
                cluster_asignado = assign_agent_cluster_from_demand(agent, zref.id, now, cfg)
                if not cluster_asignado:
                    assign_agent_cluster_from_params(agent)
            else:
                assign_agent_cluster_from_params(agent)

            if cfg.USE_REAL_CAPACITIES:
                from policies.relocation import check_zone_has_capacity_for_vehicle_type, get_valid_neighbors_with_capacity

                debug_agente_activo = aid in AGENTES_DEBUG_FLUJO

                if not check_zone_has_capacity_for_vehicle_type(zref, veh, cfg):
                    valid_neighbors = get_valid_neighbors_with_capacity(cfg, zref.id, veh, zones)

                    if valid_neighbors:
                        from policies.relocation import travel_delay_between, ceil_to_tick
                        dest_zid = valid_neighbors[0]
                        delay = travel_delay_between(zref.id, dest_zid, cfg)
                        arrival_tick = ceil_to_tick(now, delay, cfg.TICK_MIN)

                        scheduled_relocs.setdefault(arrival_tick, []).append((aid, dest_zid, zref.id))
                        agents[aid].state = "migrating"

                        if zref.id in ZONAS_DEBUG or debug_agente_activo:
                            log_sim_agent(f"A{aid}: migra {zref.id}->{dest_zid} (tick {arrival_tick})", cfg)

                        log_agent_event(
                            now, aid, zref.id, "migrating", "MIGRATE_IMMEDIATE", veh, pcls,
                            origin_zone=zref.id, new_zone=dest_zid
                        )
                        continue
                    else:
                        agents[aid].state = "exiting"
                        agents[aid].exit_reason = "no_valid_neighbors_with_capacity"
                        departure_tick = now + cfg.TICK_MIN
                        departures_at.setdefault(departure_tick, []).append((aid, zref.id))

                        if os.getenv("TEST_MODE") == "1" and exited_agents_snapshot is not None:
                            exited_agents_snapshot[aid] = {
                                "state": "exiting",
                                "exit_reason": "no_valid_neighbors_with_capacity",
                                "parking_class": pcls,
                                "vehicle_type": veh,
                                "origin_zone": zref.id,
                                "target_zone": zref.id,
                            }
                            if departures_at_snapshot is not None:
                                if departure_tick not in departures_at_snapshot:
                                    departures_at_snapshot[departure_tick] = []
                                departures_at_snapshot[departure_tick].append((aid, zref.id))

                        if zref.id in ZONAS_DEBUG or debug_agente_activo:
                            log_sim_agent(f"A{aid}: sale del sistema (zona {zref.id}, sin vecinos)", cfg)

                        log_agent_event(now, aid, zref.id, "exiting", "EXIT", veh, pcls, origin_zone=zref.id)
                        continue

            debug_agente_activo = aid in AGENTES_DEBUG_FLUJO

            if random.random() < INTRA_RECLASS_PROB:
                new_cls = pick_other_class_in_zone(zref, pcls, veh)
                if new_cls and new_cls != pcls:
                    if not hasattr(agents[aid], "reclass_attempts"):
                        agents[aid].reclass_attempts = 0
                    agents[aid].reclass_attempts += 1
                    log_agent_event(
                        now, aid, zref.id, "searching", "RECLASS", veh, pcls,
                        origin_zone=zref.id, new_zone=zref.id
                    )
                    scheduled_reclass.setdefault(now + cfg.TICK_MIN, []).append((aid, zref.id, new_cls))
                    continue

            if park(aid, zref, now, agents, cfg.STAY_TIME_DEFAULT, departures_at, cfg):
                enters_direct[zref.id] += 1
                if debug_agente_activo or zref.id in ZONAS_DEBUG:
                    log_sim_agent(f"A{aid}: parqueó (zona {zref.id}, {pcls})", cfg)
                log_agent_event(now, aid, zref.id, "parked", "ENTER", veh, pcls)
            else:
                zref.queues_by_group.setdefault((pcls, veh), deque()).append(aid)
                agents[aid].state = "waiting"
                if debug_agente_activo or zref.id in ZONAS_DEBUG:
                    log_sim_agent(f"A{aid}: en cola (zona {zref.id}, {pcls})", cfg)
                log_agent_event(now, aid, zref.id, "waiting", "QUEUE", veh, pcls)

    return arrivals_by_zone, enters_direct



def simulate(cfg: Config):
    #Capacidades + equivalencias
        
    def _precompute_travel_delay_minutes(cfg: Config):
        if getattr(cfg, "travel_delay_min", None) is not None:
            return
        m_per_min = (cfg.AVG_TRAVEL_SPEED_KMH * 1000.0) / 60.0
        out = {}
        # Usar matriz de distancias en vehículo (travel_cost_drive) para tiempos de desplazamiento
        travel_matrix = getattr(cfg, "travel_cost_drive", None)
        if travel_matrix is None:
            # Fallback a travel_cost si travel_cost_drive no está disponible (compatibilidad)
            travel_matrix = cfg.travel_cost
        for o, dests in travel_matrix.items():
            od = {}
            for d, meters in dests.items():
                if meters and meters > 0:
                    od[d] = float(meters) / m_per_min
            out[o] = od
        cfg.travel_delay_min = out
        
    _precompute_travel_delay_minutes(cfg)
    
    # ===== NUEVO: Inicializar contadores de clusters para asignación estricta =====
    # Verificar demanda_by_zone_tick_cluster que se carga en main.py antes de simulate()
    if cfg.USE_REAL_DEMAND_WITH_CLUSTERS and hasattr(cfg, "demanda_by_zone_tick_cluster") and cfg.demanda_by_zone_tick_cluster:
        # Inicializar estructura de contadores vacía (se llenará bajo demanda en assign_agent_cluster_from_demand)
        cfg.cluster_counters = {}
    
    # ===== TEST_MODE: Inicializar estructuras para capturar agentes "exiting" =====
    # Capturar agentes "exiting" antes de que process_leaves() los elimine
    exited_agents_snapshot = {}  # {agent_id: {state, exit_reason, ...}}
    departures_at_snapshot = {}  # Copia acumulativa de departures_at antes de consumir
    
    #Zonas
    log_sim_zone("Antes de llamar build_zones", cfg)
    zones = build_zones(cfg)
    
    # DEBUG: Prueba 4 - Verificar construcción selectiva de zonas
    log_init(f"Total zonas construidas: {len(zones)}", cfg)
    if cfg.USE_REAL_CAPACITIES or cfg.USE_REAL_TARIFFS or cfg.USE_REAL_ENFORCEMENT or cfg.USE_REAL_PARKING_TIMES or cfg.USE_REAL_DEMAND_WITH_CLUSTERS:
        log_init(f"Modo datos reales activo", cfg)
        log_validate(f"Zonas con capacidades: {len(cfg.capacity_by_class_type) if cfg.capacity_by_class_type else 0}", cfg)
        log_validate(f"Zonas con unregulated: {len(cfg.unregulated_equivalents) if cfg.unregulated_equivalents else 0}", cfg)
        log_validate(f"Zonas con demanda: {len(cfg.demanda_by_zone_tick_cluster) if cfg.demanda_by_zone_tick_cluster else 0}", cfg)
        if cfg.tarifas_by_tipologia:
            log_validate(f"Zonas con tarifas por tipología: {len(cfg.tarifas_by_tipologia)}", cfg)
        if cfg.tarifas_agregadas:
            log_validate(f"Zonas con tarifas agregadas: {len(cfg.tarifas_agregadas)}", cfg)
        if cfg.controles_multa:
            log_validate(f"Zonas con controles: {len(cfg.controles_multa)}", cfg)
        if cfg.tiempos_parqueo:
            log_validate(f"Zonas con tiempos: {len(cfg.tiempos_parqueo)}", cfg)
    else:
        log_init(f"Modo tradicional: todas las zonas de la matriz OD", cfg)
    log_init(f"IDs de zonas construidas (primeros 10): {sorted(list(zones.keys()))[:10]}", cfg)
    log_sim_zone(f"Después de build_zones, zonas construidas: {len(zones)}", cfg)

    if cfg.USE_REAL_TARIFFS or cfg.USE_REAL_ENFORCEMENT or cfg.USE_REAL_PARKING_TIMES:
        zonas_con_datos = 0
        for zid, zone in zones.items():
            tiene_tarifas = bool(zone.tarifas_by_tipologia or zone.tarifa_agregada)
            tiene_controles = bool(zone.controles_multa)
            tiene_tiempos = bool(zone.tiempos_parqueo)
            if tiene_tarifas or tiene_controles or tiene_tiempos:
                zonas_con_datos += 1
                if zonas_con_datos == 1:  # Mostrar solo el primer ejemplo
                    log_validate(f"Ejemplo zona {zid} con datos inyectados:", cfg)
                    if tiene_tarifas:
                        log_validate(f"  - Tarifas: {bool(zone.tarifas_by_tipologia)} tipologías, {bool(zone.tarifa_agregada)} agregada", cfg)
                    if tiene_controles:
                        log_validate(f"  - Controles: {len(zone.controles_multa)} tipos de vehículo", cfg)
                    if tiene_tiempos:
                        log_validate(f"  - Tiempos: {len(zone.tiempos_parqueo)} tipologías", cfg)
        log_validate(f"Zonas con datos reales inyectados: {zonas_con_datos}", cfg)

    log_validate(f"demand_by_zone_tick presente?: {bool(getattr(cfg, 'demand_by_zone_tick', None))}", cfg)


    #Si no hay demanda por zona precargada, intentar CSV global
    if not getattr(cfg, "demand_by_zone_tick", None):
        csv_path = getattr(cfg, "DEMAND_CSV_PATH", None)
        if csv_path:
            try:
                dmap = build_demand(csv_path)          # {minute->{tipo->int}}
                preload_demand_all_zones(cfg, dmap)    # replica parejo por zona
            except Exception:
                pass

    #Ticks del día
    ticks = build_tick_list(cfg)  #lista de minutos reales (300,305...)

    #Si hay demanda precargada, armar schedule por tipo usando esos ticks
    _sched = _build_vtype_schedule_from_preloaded(cfg, zones, ticks)
    if _sched is not None:
       log_process(f"Schedule construido: {len(_sched)} zonas", cfg)
       # Verificar que demand_cluster_info se preservó
       log_validate(f"demand_cluster_info preservado: {bool(getattr(cfg, 'demand_cluster_info', None))}", cfg)
       
       # Comparar valores agregados: schedule vs demanda original
       if hasattr(cfg, 'demanda_by_zone_tick_cluster') and cfg.demanda_by_zone_tick_cluster:
            sample_zid = list(cfg.demanda_by_zone_tick_cluster.keys())[0]
            sample_tick_idx = 0  # Primer tick del schedule
            if sample_zid in _sched and sample_tick_idx < len(_sched[sample_zid]):
                # Valor en schedule (puede ser estructura densa o sparse)
                tick_min = ticks[sample_tick_idx] if sample_tick_idx < len(ticks) else None
                if tick_min is not None:
                    if isinstance(_sched[sample_zid], list):
                        # Estructura densa
                        schedule_value = _sched[sample_zid][sample_tick_idx]
                    else:
                        # Estructura sparse
                        schedule_value = _sched[sample_zid].get(tick_min, {})
                    
                    # Valor esperado (agregando clusters del tick correspondiente)
                    expected = {}
                    for tipo_veh, clusters_dict in cfg.demanda_by_zone_tick_cluster[sample_zid].get(tick_min, {}).items():
                        expected[tipo_veh] = sum(clusters_dict.values())
                    log_validate(f"Zona {sample_zid}, tick {tick_min}:", cfg)
                    log_validate(f"  Schedule: {schedule_value}", cfg)
                    log_validate(f"  Esperado: {expected}", cfg)
                    log_validate(f"  Coinciden: {schedule_value == expected}", cfg)

       cfg.demand_vtype_schedule = _sched

       # Verificar estructura sparse
       if isinstance(_sched, dict) and _sched:
            sample_zid = list(_sched.keys())[0]
            sample_data = _sched[sample_zid]
            log_process(f"Tipo de estructura: {type(sample_data).__name__}", cfg)
            if isinstance(sample_data, dict):
                log_process(f"Zona {sample_zid} tiene {len(sample_data)} ticks con demanda (no todos los ticks)", cfg)
                sample_tick = list(sample_data.keys())[0] if sample_data else None
                if sample_tick:
                    log_process(f"Ejemplo tick {sample_tick}: {sample_data[sample_tick]}", cfg)
            log_process(f"Total zonas en schedule: {len(_sched)}", cfg)
            # Calcular zonas esperadas del CSV dinámicamente
            demanda_clusters = getattr(cfg, "demanda_by_zone_tick_cluster", None)
            zonas_esperadas_csv = len(demanda_clusters) if demanda_clusters else 0
            log_process(f"Zonas esperadas del CSV: {zonas_esperadas_csv}", cfg)

       cfg.USE_EXTERNAL_DEMAND = True
       cfg.DEMAND_TICK_MIN = cfg.TICK_MIN
       z_any = next(iter(zones.keys()))
       # Manejar estructura densa o sparse
       if z_any in cfg.demand_vtype_schedule:
           schedule_data = cfg.demand_vtype_schedule[z_any]
           if isinstance(schedule_data, list):
               head = [(ticks[i], schedule_data[i]) for i in range(min(24, len(ticks)))]
           else:
               head = [(t, schedule_data.get(t, {})) for t in ticks[:24]]
       else:
           head = []
       log_process(f"schedule listo: zone={z_any} ticks[0]={ticks[0]} head6={head[:6]}", cfg)
    else:
        log_process("NO hay demand_by_zone_tick precargado. Usar generador interno.", cfg)

    #Calendario de llegadas (total por tick)
    if getattr(cfg, "USE_EXTERNAL_DEMAND", False) and getattr(cfg, "demand_vtype_schedule", None):
        arrivals_schedule = build_arrival_schedule_from_vtype(cfg.demand_vtype_schedule, ticks)  #{zid -> [totales]}
    else:
        arrivals_schedule = build_arrival_schedule(cfg.demand_per_zone, len(ticks))

    #Métricas y estructuras
    agents: Dict[int, Agent] = {}
    next_id_ref = {"v": 0}
    veh_types = get_vehicle_types(zones)
    classes = get_parking_classes(zones)
    metrics = init_metrics_store(zones, veh_types, classes)

    #Colas de eventos
    scheduled_relocs: Dict[int, List[Tuple[int, int, int]]] = {}
    departures_at: Dict[int, List[Tuple[int, int]]] = {}
    scheduled_reclass: Dict[int, List[Tuple[int, int, str]]] = {}

    timers = Timers(enabled=getattr(cfg, "DEBUG_TIMERS", False))

    with timers.timeit("neighbors_precalc"):
        precalc_nearest_candidates(cfg)
        
    tracer = TickTraceCSV("debug_trace.csv", write_zone_rows=False)
    #Loop principal
    for t_idx, now in enumerate(ticks):
        agents_total_start = len(agents)

        # =========================
        # Demand snapshot per zone
        # =========================
        if not hasattr(cfg, "current_demand_by_zone"):
            cfg.current_demand_by_zone = {}
        cdz = cfg.current_demand_by_zone
        cdz.clear()

        _per_vtype = getattr(cfg, "demand_vtype_schedule", None)
        if _per_vtype is not None:
            # IMPORTANTE: Ordenar zonas para garantizar reproducibilidad
            for zid in sorted(zones.keys()):
                schedule_data = _per_vtype.get(zid)
                if schedule_data is not None:
                    if isinstance(schedule_data, list):
                        if 0 <= t_idx < len(schedule_data):
                            payload = schedule_data[t_idx]
                            cdz[zid] = {
                                "Car":       int(payload.get("Car", 0)),
                                "Motorbike": int(payload.get("Motorbike", 0)),
                                "Truck":     int(payload.get("Truck", 0)),
                                "Bus":       int(payload.get("Bus", 0)),
                            }
                        else:
                            cdz[zid] = {"Car": 0, "Motorbike": 0, "Truck": 0, "Bus": 0}
                    elif isinstance(schedule_data, dict):
                        payload = schedule_data.get(now, {})
                        cdz[zid] = {
                            "Car":       int(payload.get("Car", 0)),
                            "Motorbike": int(payload.get("Motorbike", 0)),
                            "Truck":     int(payload.get("Truck", 0)),
                            "Bus":       int(payload.get("Bus", 0)),
                        } if payload else {"Car": 0, "Motorbike": 0, "Truck": 0, "Bus": 0}
                    else:
                        cdz[zid] = {"Car": 0, "Motorbike": 0, "Truck": 0, "Bus": 0}
                else:
                    cdz[zid] = {"Car": 0, "Motorbike": 0, "Truck": 0, "Bus": 0}
        else:
            # IMPORTANTE: Ordenar zonas para garantizar reproducibilidad
            for zid in sorted(zones.keys()):
                cdz[zid] = {"Car": 0, "Motorbike": 0, "Truck": 0, "Bus": 0}

        # ==========================================
        # Scheduled relocations / reclassifications
        # ==========================================
        with timers.timeit("scheduled"):
            process_scheduled_relocations(now, zones, agents, scheduled_relocs, cfg)
            process_scheduled_reclass(now, zones, agents, scheduled_reclass, cfg)

        # ===== Leaves =====
        with timers.timeit("leaves"):
            leaves = process_leaves(now, zones, agents, departures_at, cfg)

        # ===== Arrivals =====
        # $ FLUJO AGENTE · Paso 1 – INTENTO DE ADMISIÓN DIRECTA
        # $ FLUJO AGENTE · Paso 2 – SI NO HAY CUPOS -> REEVALUAR. (DESCRITO EN FUNCIÓN)
        with timers.timeit("arrivals"):
            arrivals, enters_direct = process_arrivals_for_tick(
                now, t_idx, zones, arrivals_schedule, agents, next_id_ref, cfg,
                scheduled_relocs, departures_at, scheduled_reclass,
                exited_agents_snapshot, departures_at_snapshot
            )

        # ===== Admission from queues =====
        # $ FLUJO AGENTE · Paso 2.b – EJECUTAR ÁRBOL DE DECISIÓN (DESCRITO EN FUNCIÓN)
        with timers.timeit("queue_admission"):
            enters_from_queue = admit_from_queue(
                now,
                zones,
                agents,
                cfg,
                scheduled_relocs,
                departures_at,
                QUEUE_RELOCATE_PROB,
                pick_nearest_zone,
                scheduled_reclass,
                INTRA_RECLASS_PROB,
            )

        

        # Merge enters_direct + enters_from_queue
        for zid, n in enters_from_queue.items():
            enters_direct[zid] += n
        enters_total = enters_direct

        # Occupancy pct (si se usa zone.capacity/occupied globales)
        for z in zones.values():
            if getattr(z, "capacity", 0) > 0 and getattr(z, "occupied", 0) is not None:
                z.occ_pct = z.occupied / z.capacity
            else:
                z.occ_pct = 0.0

        # ===== Metrics snapshot =====
        with timers.timeit("snapshot"):
            snapshot(now, zones, metrics, arrivals, enters_total, leaves, veh_types, classes)
        exits_removed_total = 0
        # =========================
        # TRACE: tick (global)
        # =========================
        tracer.write_tick(
            now=now,
            tick_idx=t_idx,
            zones=zones,
            agents=agents,
            agents_total_start=agents_total_start,
            arrivals_by_zone=arrivals,
            enters_total_by_zone=enters_total,
            leaves_by_zone=leaves,
            exits_removed_total=exits_removed_total,
            scheduled_relocs=scheduled_relocs,
            scheduled_reclass=scheduled_reclass,
            departures_at=departures_at,
            note="",
        )

        # =========================
        # TRACE: per-zone (debug)
        #   -> escribe 1 fila por zona por tick SOLO para ZONAS_DEBUG
        # =========================
        for zid in ZONAS_DEBUG:
            z = zones.get(zid)
            if z is None:
                continue

            # cola por zona (compat: queue o queues_by_group)
            if hasattr(z, "queue") and z.queue is not None:
                zone_queue_len = len(z.queue)
            elif hasattr(z, "queues_by_group") and z.queues_by_group is not None:
                zone_queue_len = sum(len(q) for q in z.queues_by_group.values())
            else:
                zone_queue_len = 0

            # ocupación / capacidad por tipología y tipo
            def _cap(cls: str, vt: str) -> int:
                return int(getattr(z, "capacity_by_class_type", {}).get(cls, {}).get(vt, 0) or 0)

            def _occ(cls: str, vt: str) -> int:
                return int(getattr(z, "occupied_by_class_type", {}).get(cls, {}).get(vt, 0) or 0)

            cap_zer_car = _cap("ZER", "Car");           occ_zer_car = _occ("ZER", "Car")
            cap_zer_moto = _cap("ZER", "Motorbike");    occ_zer_moto = _occ("ZER", "Motorbike")

            cap_lote_car = _cap("OffStreet", "Car");        occ_lote_car = _occ("OffStreet", "Car")
            cap_lote_moto = _cap("OffStreet", "Motorbike"); occ_lote_moto = _occ("OffStreet", "Motorbike")

            cap_unreg_car = _cap("Unregulated", "Car");         occ_unreg_car = _occ("Unregulated", "Car")
            cap_unreg_moto = _cap("Unregulated", "Motorbike");  occ_unreg_moto = _occ("Unregulated", "Motorbike")

            tracer.write_zone_tick(
                now=now,
                tick_idx=t_idx,
                zone_id=zid,
                # demanda del tick (si existe)
                demand_car=int(cdz.get(zid, {}).get("Car", 0)),
                demand_motorbike=int(cdz.get(zid, {}).get("Motorbike", 0)),
                demand_truck=int(cdz.get(zid, {}).get("Truck", 0)),
                demand_bus=int(cdz.get(zid, {}).get("Bus", 0)),
                # flujo por zona (a partir de dicts ya calculados)
                arrivals=int(arrivals.get(zid, 0)),
                enters=int(enters_total.get(zid, 0)),
                leaves=int(leaves.get(zid, 0)),
                # colas
                queue_len=int(zone_queue_len),
                # ocupación/capacidad clave (lo mínimo útil)
                cap_zer_car=cap_zer_car, occ_zer_car=occ_zer_car,
                cap_zer_motorbike=cap_zer_moto, occ_zer_motorbike=occ_zer_moto,
                cap_offstreet_car=cap_lote_car, occ_offstreet_car=occ_lote_car,
                cap_offstreet_motorbike=cap_lote_moto, occ_offstreet_motorbike=occ_lote_moto,
                cap_unreg_car=cap_unreg_car, occ_unreg_car=occ_unreg_car,
                cap_unreg_motorbike=cap_unreg_moto, occ_unreg_motorbike=occ_unreg_moto,
            )
    close_decision_trace()
    tracer.close()

    with timers.timeit("aggregate"):
        summary = aggregate_hour(zones, metrics)

    timers.report(header=f"[timers] SIM duration={cfg.SIM_DURATION_MIN} TICK={cfg.TICK_MIN}", cfg=cfg)
    
    # ===== NUEVO: Reporte de verificación de asignación de clusters =====
    if cfg.USE_REAL_DEMAND_WITH_CLUSTERS and hasattr(cfg, "cluster_counters") and cfg.cluster_counters:
        demanda_clusters = getattr(cfg, "demand_cluster_info", None)
        if demanda_clusters:
            total_asignado_por_cluster = {}
            total_esperado_por_cluster = {}
            inconsistencias = []
            
            # Recorrer todos los contadores usados
            for (zid, tick, tipo_veh), counter in cfg.cluster_counters.items():
                demanda_original = demanda_clusters.get(zid, {}).get(tick, {}).get(tipo_veh, {})
                
                for cluster_id, cantidad_restante in counter.items():
                    cantidad_original = demanda_original.get(cluster_id, 0)
                    cantidad_asignada = cantidad_original - cantidad_restante
                    
                    if cluster_id not in total_asignado_por_cluster:
                        total_asignado_por_cluster[cluster_id] = 0
                    if cluster_id not in total_esperado_por_cluster:
                        total_esperado_por_cluster[cluster_id] = 0
                    
                    total_asignado_por_cluster[cluster_id] += cantidad_asignada
                    total_esperado_por_cluster[cluster_id] += cantidad_original
                    
                    # Verificar que no se excedió la demanda
                    if cantidad_asignada > cantidad_original:
                        inconsistencias.append(f"Zona {zid}, tick {tick}, tipo {tipo_veh}, cluster {cluster_id}: asignado {cantidad_asignada} > esperado {cantidad_original}")
            
            # Mostrar resumen solo si hay inconsistencias
            if inconsistencias:
                log_warn(f"\n{len(inconsistencias)} inconsistencias detectadas", cfg)
                for inc in inconsistencias[:5]:  # Solo primeras 5
                    log_warn(f"  - {inc}", cfg)
                if len(inconsistencias) > 5:
                    log_warn(f"  ... y {len(inconsistencias) - 5} más", cfg)
            else:
                log_validate(f"Verificación OK: {len(total_esperado_por_cluster)} clusters", cfg)
    
    # ===== DEBUG TEMPORAL: Verificación de eventos de migración (INCIDENTE #002) =====
    # Verificar eventos del agente 0 (caso de prueba)
    eventos_agente_0 = [e for e in agent_events if e.get('agent_id') == 0]
    if eventos_agente_0:
        log_sim_agent(f"\nEventos del agente 0: {len(eventos_agente_0)} eventos", cfg)
        for evento in eventos_agente_0:
            log_sim_agent(f"  - Tick {evento['time_min']}: {evento['event']} | state={evento['state']} | zona={evento['zone']} | origin={evento.get('origin_zone')} | new={evento.get('new_zone')}", cfg)
        
        # Verificar si hubo migración o salida
        migraciones = [e for e in eventos_agente_0 if e['event'] == 'MIGRATE_IMMEDIATE']
        salidas = [e for e in eventos_agente_0 if e['event'] == 'EXIT']
        if migraciones:
            log_sim_agent(f"Agente 0 migró {len(migraciones)} vez(es)", cfg)
        elif salidas:
            log_warn(f"Agente 0 salió del sistema: {salidas[0].get('state')}", cfg)
        else:
            log_warn(f"Agente 0 no tiene eventos de migración ni salida", cfg)
    else:
        log_warn(f"\nNo se encontraron eventos para el agente 0", cfg)
    
    # Verificar scheduled_relocs para agente 0 (al final de la simulación)
    relocs_agente_0 = []
    for tick, relocs in scheduled_relocs.items():
        for (aid, dest, orig) in relocs:
            if aid == 0:
                relocs_agente_0.append((tick, dest, orig))
    if relocs_agente_0:
        log_sim_agent(f"Agente 0 programado en scheduled_relocs:", cfg)
        for tick, dest, orig in relocs_agente_0:
            log_sim_agent(f"  - Tick {tick}: {orig}->{dest}", cfg)
    else:
        log_warn(f"Agente 0 NO está programado en scheduled_relocs", cfg)
    
    # ===== EXPORTACIÓN CONDICIONAL PARA PRUEBAS (TEST_MODE=1) =====
    # Exportar agents y scheduled_relocs cuando TEST_MODE=1
    # Esto permite que los validadores accedan a estos datos sin modificar el flujo normal
    if os.getenv("TEST_MODE") == "1":
        import pickle
        from pathlib import Path
        
        # Preparar datos de agentes para exportación (solo lo necesario)
        # ALTERNATIVA 2: Combinar agentes actuales con agentes "exiting" capturados
        # antes de que process_leaves() los eliminara
        agents_final = {}
        # IMPORTANTE: Ordenar por ID para garantizar reproducibilidad
        # Primero, agregar agentes que aún están en agents (ordenados por ID)
        for aid in sorted(agents.keys()):
            agent = agents[aid]
            agents_final[aid] = {
                "state": agent.state,
                "parking_class": agent.parking_class,
                "vehicle_type": agent.vehicle_type,
                "exit_reason": getattr(agent, "exit_reason", None),
                "origin_zone": getattr(agent, "origin_zone", None),
                "target_zone": getattr(agent, "target_zone", None),
            }
        # Luego, agregar agentes "exiting" que fueron eliminados por process_leaves()
        # (exited_agents_snapshot se llenó cuando se marcaron como "exiting")
        # IMPORTANTE: Ordenar por ID para garantizar reproducibilidad
        for aid in sorted(exited_agents_snapshot.keys()):
            agents_final[aid] = exited_agents_snapshot[aid]
        
        # Exportar a archivo temporal
        test_results_path = Path("test_results_temp.pkl")
        
        # Cargar resultados existentes si hay, o crear nuevo
        test_results = {}
        if test_results_path.exists():
            try:
                with open(test_results_path, "rb") as f:
                    test_results = pickle.load(f)
            except:
                pass
        
        # Preparar datos de zonas para exportación
        zones_final = {}
        for zid, zone in zones.items():
            zones_final[zid] = {
                "queue": list(zone.queue) if hasattr(zone, "queue") else [],
                "occupancy": getattr(zone, "occupancy", {}),
            }
        
        # Agregar datos de engine
        test_results["agents_final"] = agents_final
        test_results["scheduled_relocs"] = dict(scheduled_relocs)  # Copia del dict
        # ALTERNATIVA 2: Usar snapshot de departures_at capturado antes de que se consumiera
        # Si departures_at_snapshot tiene datos, usarlo; si no, usar departures_at actual
        # IMPORTANTE: Ordenar por tick para garantizar reproducibilidad
        if departures_at_snapshot:
            # Crear dict ordenado por tick para garantizar reproducibilidad
            test_results["departures_at"] = {tick: departures_at_snapshot[tick] 
                                             for tick in sorted(departures_at_snapshot.keys())}
        else:
            # Crear dict ordenado por tick para garantizar reproducibilidad
            test_results["departures_at"] = {tick: departures_at[tick] 
                                             for tick in sorted(departures_at.keys())}
        test_results["zones_final"] = zones_final
        
        # Guardar
        with open(test_results_path, "wb") as f:
            pickle.dump(test_results, f)
        
        log_init(f"[TEST_MODE] Datos de engine exportados: {len(agents_final)} agentes, {len(scheduled_relocs)} ticks con relocs, {len(zones_final)} zonas", cfg)
    
    return metrics, summary, ticks