from typing import Dict, List, Tuple, Optional
import random, math
from math import ceil
from config import Config, Zone, Agent, RECLASS_MAX_ATTEMPTS, PARKING_CLASSES
from log.events import log_agent_event
from policies.numba_accel import weighted_choice_numba, numba_available
from policies.agent_decision import phase2_migration
from inout.demand_preload import PARAMS


def check_zone_has_capacity_for_vehicle_type(zone: Zone, vehicle_type: str, cfg: Optional["Config"] = None) -> bool:
    """
    Verifica si una zona tiene capacidad para un tipo de vehículo.
    
    Una zona tiene capacidad si:
    1. Tiene capacidad > 0 en ZER o OffStreet para ese tipo de vehículo, O
    2. Tiene capacidad > 0 en Unregulated (verificando capacity_by_class_type, no solo existencia en unregulated_equivalents)
    
    Si no cumple ninguna de estas condiciones, NO tiene capacidad y el agente debe migrar.
    
    CORRECCIÓN (2025-12-17): Se corrigió la verificación de Unregulated para que verifique
    el valor real de capacidad (> 0) en lugar de solo la existencia de la entrada.
    """
    # Calcular todos los valores primero (antes de cualquier return)
    has_zer_offstreet = False
    for tipologia in ["ZER", "OffStreet"]:
        if tipologia in zone.capacity_by_class_type:
            tipos_dict = zone.capacity_by_class_type[tipologia]
            if vehicle_type in tipos_dict and tipos_dict[vehicle_type] > 0:
                has_zer_offstreet = True
                break
    
    # CORRECCIÓN: Verificar capacidad real en Unregulated, no solo existencia de entrada
    has_unregulated = False
    if cfg and cfg.USE_REAL_CAPACITIES:
        # Verificar directamente en capacity_by_class_type que ya tiene los valores calculados
        if "Unregulated" in zone.capacity_by_class_type:
            tipos_dict = zone.capacity_by_class_type["Unregulated"]
            if vehicle_type in tipos_dict and tipos_dict[vehicle_type] > 0:
                has_unregulated = True
    
    # Calcular resultado final
    resultado = has_zer_offstreet or has_unregulated
    
    # DEBUG: Solo para zonas en lista (comentado para reducir ruido)
    # ZONAS_DEBUG = [68, 51, 581]
    # if zone.id in ZONAS_DEBUG:
    #     print(f"[CAPACIDAD] Z{zone.id} {vehicle_type}: ZER/Off={has_zer_offstreet}, Unreg={has_unregulated} → {resultado}")
    
    return resultado

def ceil_to_tick(now: int, delay_min: float, tick_min: int) -> int:
    steps = max(1, int(ceil(delay_min / tick_min)))
    return now + steps * tick_min #redondea hacia arriba

def travel_delay_between(origin_zid: int, dest_zid: int, cfg) -> float:
    """
    Calcula el tiempo de desplazamiento en vehículo entre dos zonas.
    Usa la matriz OD de distancias en vehículo (Carro.csv).
    """
    td = getattr(cfg, "travel_delay_min", None)
    if td is not None:
        return td.get(origin_zid, {}).get(dest_zid, cfg.TICK_MIN)
    # Usar matriz de distancias en vehículo (travel_cost_drive) en lugar de caminando
    tc_drive = getattr(cfg, "travel_cost_drive", None)
    if tc_drive is not None:
        tc = tc_drive.get(origin_zid, {})
    else:
        # Fallback a travel_cost si travel_cost_drive no está disponible (compatibilidad)
        tc = cfg.travel_cost.get(origin_zid, {})
    if dest_zid in tc:
        meters = float(tc[dest_zid])
        m_per_min = (cfg.AVG_TRAVEL_SPEED_KMH * 1000.0) / 60.0
        return meters / m_per_min
    return cfg.TICK_MIN

def pick_other_class_in_zone(z: Zone, current_cls: str, vehicle_type: str) -> str:
    candidates = [c for c in z.capacity_by_class_type.keys()
                   if c != current_cls and vehicle_type in z.capacity_by_class_type[c]] #el candidato se escogerá desde los cupos de una clase de estacionamiento diferente a la actual pero con el mismo tipo de vehículo
    return random.choice(candidates) if candidates else current_cls #aleatoriamente

def process_scheduled_reclass(now: int,
                              zones: dict[int, Zone],
                              agents: dict[int, Agent],
                              scheduled_reclass: dict[int, list[tuple[int, int, str]]],
                              cfg: Config) -> None:
    
    moves = scheduled_reclass.pop(now, [])
    for aid, zid, new_cls in moves: #por cada agente, trae id del agente, de zona, y la nueva clase de estacionamiento que tendrá
            a = agents.get(aid) #conseguir el id del agente
            if not a: #si no lo hay, seguir
                continue
            if a.state in ("parked", "done"):
                continue
            
            if new_cls == a.parking_class:
                a.reclass_attempts = RECLASS_MAX_ATTEMPTS
                continue

            a.parking_class= new_cls 
            a.state = "waiting"

            zones[zid].queue.append(aid) #se añade a la cola de la nueva zona (primer filtro)
            log_agent_event(now, aid, zid, "waiting", "QUEUE", a.vehicle_type, a.parking_class,
                            origin_zone=zid, new_zone=zid)

def process_scheduled_relocations(now: int,
                                  zones: dict[int, Zone],
                                  agents: dict[int, Agent],
                                  scheduled_relocs: dict[int, list[tuple[int, int, int]]],
                                  cfg: Config) -> None:
    from core.engine import ZONAS_DEBUG, AGENTES_DEBUG_FLUJO
    
    moves = scheduled_relocs.pop(now, [])

    for aid, new_zid, origin in moves:
        a = agents.get(aid)
        if not a:
            continue
        if new_zid not in zones:
            if origin in zones:
                a.state = "waiting"
                zones[origin].queue.append(aid)
                log_agent_event(now, aid, origin, "waiting", "QUEUE",
                                a.vehicle_type, a.parking_class,
                                origin_zone=origin, new_zone=origin)
            continue
        a.target_zone = new_zid
        zones[new_zid].queue.append(aid)
        a.state = "waiting"
        
        # DEBUG: Solo para agentes/zonas en lista
        if aid in AGENTES_DEBUG_FLUJO or new_zid in ZONAS_DEBUG or origin in ZONAS_DEBUG:
            from log.simple_logger import log_sim_agent
            log_sim_agent(f"A{aid}: llegó a zona {new_zid} desde {origin}", cfg)
        
        log_agent_event(now, aid, new_zid, "waiting", "RELOCATE ARRIVAL", #relocation
                        a.vehicle_type, a.parking_class,
                        origin_zone=origin, new_zone=new_zid)


def pick_nearest_zone(zones: Dict[int, "Zone"], origin_zid: int, cfg: Config) -> int:
    tc = cfg.travel_cost.get(origin_zid)
    if not tc:
        #print(f"[NEAREST] origin={origin_zid} candidates=[] chosen={origin_zid} (no OD row)")
        return origin_zid
    candidates = [(d, c) for d, c in tc.items() if d in zones and d != origin_zid and c > 0]
    if not candidates:
        #print(f"[NEAREST] origin={origin_zid} candidates=[] chosen={origin_zid} (no valid candidates)")
        return origin_zid
    top = sorted(candidates, key=lambda p: p[1])[:5]
    chosen = min(candidates, key=lambda p: p[1])[0]
    #print(f"[NEAREST] origin={origin_zid} candidates={top} chosen={chosen}")
    return chosen
    
def p_dist(distance_m: float, max_dist_m: float) -> float:
    #probabilidad de moverse según distancia. Es lineal decreciente hasta max_dist_m en metros

    if max_dist_m <= 0:
        return 0.0
    p= 1.0 - (distance_m / max_dist_m)
    return p if p > 0.0 else 0.0

def p_price(scale: float, wtp: Optional[float] = None, tariff: Optional[float] = None) -> float:
    #Probabilidad obtenida de comparar entre wtp y tarifa usando f. logistica

    if wtp is None or tariff is None:
        return 1.0
    x = (wtp - tariff) / max(scale, 1e-6)
    return 1.0 / (1.0 + math.exp(-x))

def compose_probabilities(p_unoc: float, p_dist_: float, p_price_: float,
                          alpha: float, beta: float, gamma: float) -> float:
    
    #total de tres posib. base: p_total = (p_unoc^alpha)*(p_dist^beta)*(p_price^gamma)

    pu = max(p_unoc, 0.0) ** max(alpha, 0.0)
    pd = max(p_dist_, 0.0) ** max(beta, 0.0)
    pp = max(p_price_, 0.0) ** max(gamma, 0.0)
    return pu*pd*pp

def nearest_candidates(cfg: Config, origin_zid: int) -> list[int]:
    #Devuelve los K vecinos más cercanos
    precalc = getattr(cfg, "nearest_candidates_map", None)
    if precalc is not None:
        lst = precalc.get(origin_zid)
        if lst is not None:
            return lst
    #Revisa si no hay precálculo
    od = cfg.travel_cost.get(origin_zid, {})
    if not od:
        return []
    pairs = [(dz, dist) for dz, dist in od.items() if dz != origin_zid and dist is not None]
    pairs.sort(key=lambda kv: kv[1])
    K = getattr(cfg, "NEAREST_CANDIDATES_K", 8)
    return [dz for dz, _ in pairs[:K]]


def get_valid_neighbors_with_capacity(
    cfg: Config, 
    origin_zid: int, 
    vehicle_type: str, 
    zones: dict[int, Zone]
) -> list[int]:
    """
    Obtiene vecinos válidos (con capacidad > 0 para el tipo de vehículo).
    Solo se usa cuando USE_REAL_CAPACITIES está activo.
    
    Retorna lista vacía si no hay vecinos válidos, lo que indica que el agente
    debe ser marcado para salir del sistema.
    """
    if not cfg.USE_REAL_CAPACITIES:
        # Modo tradicional: retornar todos los vecinos
        return nearest_candidates(cfg, origin_zid)
    
    # Obtener todos los vecinos candidatos
    all_candidates = nearest_candidates(cfg, origin_zid)
    
    # Filtrar solo aquellos con capacidad para este tipo de vehículo
    # (ZER/OffStreet > 0 O presencia en unregulated_equivalents)
    valid_neighbors = []
    
    # DEBUG: Filtro por zonas de prueba
    ZONAS_DEBUG_VECINOS = [68, 51, 581, 791, 963]  # IDs de zonas para debug
    debug_activo = origin_zid in ZONAS_DEBUG_VECINOS
    
    for dz in all_candidates:
        if dz not in zones:
            continue
        zone = zones[dz]
        has_cap = check_zone_has_capacity_for_vehicle_type(zone, vehicle_type, cfg)
        
        # DEBUG: Comentado para reducir ruido (descomentar si necesario)
        # if debug_activo and vehicle_type in ["Car", "Motorbike"]:
        #     print(f"[VECINOS] Z{dz}: cap={has_cap}")
        
        if has_cap:
            valid_neighbors.append(dz)
    
    # DEBUG: Comentado para reducir ruido
    # if debug_activo and vehicle_type in ["Car", "Motorbike"]:
    #     print(f"[VECINOS] Z{origin_zid} {vehicle_type}: {len(all_candidates)}→{len(valid_neighbors)}")
    
    return valid_neighbors

def choose_zone_weighted(zones: dict[int, Zone], origin_zid: int,
                         agent: Agent, cfg: Config) -> Optional[int]:
    # Primero: intentar destino basado en perfil (modelo M3).
    dest_from_profile = decide_profile_based_destination(agent, zones, cfg)
    if dest_from_profile is not None:
        return dest_from_profile
    #seleccionar destino por disponibilidad, distancia y precio
    candidates = nearest_candidates(cfg, origin_zid)
    if not candidates:
        return None
    
    od = cfg.travel_cost.get(origin_zid, {})
    
    #prep de buffers
    pu_arr: list[float] = []
    dist_arr: list[float] = []
    tariff_arr: list[float] = []

    for dz in candidates:
        d = od.get(dz, None)
        if d is None:
            #si distancia infinita entonces peso 0
            dist_arr.append(1e18)
            pu_arr.append(0.0)
            tariff_arr.append(-1.0)
            continue
        dist_arr.append(float(d))
        pu_arr.append(float(zones[dz].p_unoc_for(agent.parking_class, agent.vehicle_type)))
        t = zones[dz].tariff_by_class.get(agent.parking_class) if hasattr(zones[dz], "tariff_by_class") else None
        tariff_arr.append(float(t) if (t is not None) else -1.0)

    #Elegir índice con Numba
    use_numba = getattr(cfg, "USE_NUMBA_ACCEL", False) and numba_available()
    u = random.random()
    if use_numba:
        idx = weighted_choice_numba(
            pu_arr, dist_arr, tariff_arr,
            float(cfg.ALPHA_OCC), float(cfg.BETA_DIST), float(cfg.GAMMA_PRICE),
            float(cfg.MAX_DIST), float(cfg.PRICE_SENSITIVITY_SCALE),
            float(agent.wtp) if (agent.wtp is not None) else -1.0,
            float(u),
        )
        if idx < 0:
            return None
        return candidates[idx]

    #Fallback
    weights: list[float] = []
    for pu, dm, tar in zip(pu_arr, dist_arr, tariff_arr):
        if dm >= 1e18:
            weights.append(0.0)
            continue
        #distancia
        pd = 0.0 if cfg.MAX_DIST <= 0 else max(0.0, 1.0 - (dm / cfg.MAX_DIST))
        #precio
        if (agent.wtp is None) or (tar < 0.0):
            pp = 1.0
        else:
            x = (agent.wtp - tar) / max(cfg.PRICE_SENSITIVITY_SCALE, 1e-6)
            pp = 1.0 / (1.0 + math.exp(-x))
        w = (pu ** cfg.ALPHA_OCC) * (pd ** cfg.BETA_DIST) * (pp ** cfg.GAMMA_PRICE)
        weights.append(w)
    s = sum(weights)
    if s <= 0.0:
        return None
    acc = 0.0
    for dz, w in zip(candidates, weights):
        acc += (w / s)
        if u <= acc:
            return dz
    return candidates[-1]

def precalc_nearest_candidates(cfg: Config) -> None:
    #precalcula top de destinos por distancia y escribe el resultado en cfg.nearest_candidates_map
    K = getattr(cfg, "NEAREST_CANDIDATES_K", 8)
    out: dict[int, list[int]] = {}
    #orígenes en la OD
    for o, dests in cfg.travel_cost.items():
        pairs = [(dz, dist) for dz, dist in dests.items() if dz != o and dist is not None]
        pairs.sort(key=lambda kv: kv[1])
        out[o] = [dz for dz, _ in pairs[:K]]
    #destinos que no aparecen como origen
    all_dests = set()
    for dests in cfg.travel_cost.values():
        all_dests.update(dests.keys())
    for maybe_origin in all_dests:
        out.setdefault(maybe_origin, [])
    cfg.nearest_candidates_map = out

def decide_profile_based_destination(
    agent: Agent,
    zones: Dict[int, Zone],
    cfg: Config,
    rng: Optional[random.Random] = None,
) -> Optional[int]:
    """
Decide la zona de destino utilizando el modelo de decisión del agente (phase2_migration), si el agente tiene un perfil cargado. Si no tiene perfil, devuelve "Ninguno" para que el usuario pueda volver a la lógica anterior (pick_nearest_zone()).
    """
    if rng is None:
        rng = random

    # Si el agente no tiene perfil, conservamos el comportamiento anterior.
    if getattr(agent, "profile_label", None) is None:
        return None

    # Determina la id de zona actual
    current_zone_obj = getattr(agent, "current_zone", None)
    if isinstance(current_zone_obj, Zone):
        current_zone_id = current_zone_obj.id
    else:
        t = getattr(agent, "target_zone", None)
        if t is None or t not in zones:
            return None
        current_zone_id = int(t)

    # Construye una lista de vecinos de los candidatos más cercanos
    neighbor_ids = nearest_candidates(cfg, current_zone_id)
    neighbor_zones: List[Zone] = [zones[zid] for zid in neighbor_ids if zid in zones]

    if not neighbor_zones:
        return None

    # Corre fase 2 con el modelo completo de parámetros
    dest_zone, migrated = phase2_migration(agent, neighbor_zones, PARAMS, cfg, rng)

    # 0, misma zona o inválido = no migra
    if not migrated:
        return None
    if dest_zone.id not in zones:
        return None

    return dest_zone.id