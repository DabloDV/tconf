from __future__ import annotations
from config import Config
from collections import defaultdict, deque
from typing import Dict, List, Optional, Tuple, Any
from bisect import bisect_right

from config import Config, Zone, Agent
from log.events import log_agent_event

from policies.relocation import (
    travel_delay_between,
    ceil_to_tick,
    nearest_candidates,          
)

from policies.agent_decision import (
    decision_tree_tick as decision_tree_tick_v2,
    DecisionOutcome,
)

from inout.demand_preload import PARAMS

from core.state import minutes_to_hhmm  # ya existe: "HH:MM"
from core.utils import parking_time_minutes_for_agent
from log.simple_logger import log_sim_agent

from debug.trace_csv import trace_decision, avg_zone_tariff_thousands, avg_zone_occupancy_pct


# cache: id(dict) -> (keys_sorted_int, vals)
_TARIFF_SERIES_CACHE: dict[int, tuple[list[int], list[float]]] = {}

# ============================================================
# Helpers: contexto (snapshot) + triggers de re-evaluación
# ============================================================
def _build_series(franjas_map: dict) -> tuple[list[int], list[float]]:
    items = []
    for k, v in franjas_map.items():
        try:
            kk = int(str(k).zfill(4))
            vv = float(v)
        except Exception:
            continue
        items.append((kk, vv))
    if not items:
        return [], []
    items.sort(key=lambda x: x[0])
    keys = [k for k, _ in items]
    vals = [v for _, v in items]
    return keys, vals


# ------------------------------------------------------------
# Tiempo: now (minutos) -> franja "HHMM"
# ------------------------------------------------------------
def _minutes_to_franja_hhmm(now_min: int) -> str:
    """
    Convierte minutos desde medianoche a 'HHMM' (sin ':').
    Usa core.state.minutes_to_hhmm (que retorna 'HH:MM').
    """
    hhmm_colon = minutes_to_hhmm(int(now_min))  # "HH:MM"
    return hhmm_colon.replace(":", "")          # "HHMM"


def _pick_franja_last_known(franjas: List[str], franja_now: str) -> Optional[str]:
    """
    Dada una lista de franjas 'HHMM', elige:
    - la más cercana hacia atrás <= franja_now
    - si no existe, la primera (mínima)
    Devuelve None si franjas está vacía.
    """
    if not franjas:
        return None

    # Normaliza: asegurar 4 dígitos
    fn = str(franja_now).zfill(4)

    # Filtra solo franjas válidas (4 dígitos)
    cleaned = []
    for f in franjas:
        fs = str(f).zfill(4)
        if len(fs) == 4 and fs.isdigit():
            cleaned.append(fs)

    if not cleaned:
        return None

    cleaned.sort()
    # Buscar la mayor <= fn
    last = None
    for f in cleaned:
        if f <= fn:
            last = f
        else:
            break
    return last if last is not None else cleaned[0]


# ------------------------------------------------------------
# Ocupación panorama
# ------------------------------------------------------------
def _zone_occupancy_panorama_pct(zone: Zone) -> float:
    """
    Ocupación panorama = promedio simple de ocupación% por tipología relevante,
    donde cada tipología aporta como el promedio simple de sus (vt) con cap>0.
    No pondera por capacidad para no sesgar por la tipología/VT dominante.
    """
    cap_by_cls = getattr(zone, "capacity_by_class_type", None) or {}
    occ_by_cls = getattr(zone, "occupied_by_class_type", None) or {}

    classes = ("ZER", "OffStreet", "Unregulated")

    per_class_avgs: List[float] = []

    for cls in classes:
        vt_caps = cap_by_cls.get(cls, {}) or {}
        vt_occs = occ_by_cls.get(cls, {}) or {}

        vt_pcts: List[float] = []
        for vt, cap in vt_caps.items():
            c = int(cap or 0)
            if c <= 0:
                continue
            o = int(vt_occs.get(vt, 0) or 0)
            # Evitar negativos por bugs temporales
            if o < 0:
                o = 0
            if o > c:
                # si hay sobre-ocupación por error, no usar
                o = c
            vt_pcts.append(o / float(c))

        if vt_pcts:
            per_class_avgs.append(sum(vt_pcts) / float(len(vt_pcts)))

    if not per_class_avgs:
        # fallback: usar occ_pct global si está
        return float(getattr(zone, "occ_pct", 0.0) or 0.0)

    return float(sum(per_class_avgs) / float(len(per_class_avgs)))


# ------------------------------------------------------------
# Tarifa panorama (promedios, last-known franja, fallbacks)
# ------------------------------------------------------------
def _get_tariff_map_for_zone(
    zone: Zone,
    cfg: Config,
) -> tuple[dict, dict, dict]:
    """
    Devuelve (tarifas_by_tipologia, tarifa_agregada_zone, tarifas_globales_agregadas)
    """
    tbt = getattr(zone, "tarifas_by_tipologia", None) or {}
    tag = getattr(zone, "tarifa_agregada", None) or {}

    # global fallback puede estar en zone o en cfg
    tglob = getattr(zone, "tarifas_globales_agregadas", None)
    if not tglob:
        tglob = getattr(cfg, "tarifas_globales_agregadas", None) or {}

    return tbt, tag, tglob

def _lookup_tariff_last_known_fast(franja_now: str, franjas_map: dict) -> float | None:
    if not franjas_map:
        return None
    did = id(franjas_map)
    series = _TARIFF_SERIES_CACHE.get(did)
    if series is None:
        series = _build_series(franjas_map)
        _TARIFF_SERIES_CACHE[did] = series

    keys, vals = series
    if not keys:
        return None

    try:
        fn = int(str(franja_now).zfill(4))
    except Exception:
        return None

    idx = bisect_right(keys, fn) - 1
    if idx < 0:
        idx = 0
    return vals[idx]

def _lookup_tariff_last_known(
    franja_now: str,
    franjas_map: dict[str, float],
) -> Optional[float]:
    """
    Dado un dict {franja:'HHMM' -> tarifa}, usa franja last-known.
    """
    if not franjas_map:
        return None

    franjas = list(franjas_map.keys())
    picked = _pick_franja_last_known(franjas, franja_now)
    if picked is None:
        return None

    val = franjas_map.get(picked, None)
    if val is None:
        return None

    try:
        return float(val)
    except Exception:
        return None


def _zone_tariff_panorama(
    zone: Zone,
    cfg: Config,
    vehicle_type: str,
    now_min: int,
) -> float:
    """
    Tarifa panorama = promedio simple de tarifas disponibles para el vehicle_type
    mirando (idealmente) ZER y OffStreet por tipología.
    Fallbacks:
      1) zone.tarifas_by_tipologia[ZER/OffStreet][vt][franja]
      2) zone.tarifa_agregada[vt][franja]
      3) tarifas_globales_agregadas[vt][franja]
      4) 0.0
    """
    vt = str(vehicle_type)
    franja_now = _minutes_to_franja_hhmm(now_min)

    tarifas_by_tipologia, tarifa_agregada, tarifas_globales = _get_tariff_map_for_zone(zone, cfg)

    candidates: List[float] = []

    # 1) Por tipología: ZER y OffStreet
    for cls in ("ZER", "OffStreet"):
        cls_map = tarifas_by_tipologia.get(cls, {}) or {}
        vt_map = cls_map.get(vt, {}) or {}
        t = _lookup_tariff_last_known_fast(franja_now, vt_map)
        if t is not None and t >= 0:
            candidates.append(t)

    # 2) Agregada zona: {vt: {franja: tarifa}}
    if not candidates:
        vt_map = tarifa_agregada.get(vt, {}) or {}
        t = _lookup_tariff_last_known_fast(franja_now, vt_map)
        if t is not None and t >= 0:
            candidates.append(t)

    # 3) Global agregada fallback
    if not candidates:
        vt_map = tarifas_globales.get(vt, {}) or {}
        t = _lookup_tariff_last_known_fast(franja_now, vt_map)
        if t is not None and t >= 0:
            candidates.append(t)

    if not candidates:
        return 0.0

    # promedio simple, no ponderado
    return float(sum(candidates) / float(len(candidates)))

def _safe_float(x: Any, default: float = 0.0) -> float:
    try:
        return float(x)
    except Exception:
        return default


def _get_zone_tariff_for_class(zone: Zone, parking_class: str, cfg: Config) -> float:
    """
    Tarifa por tipología/clase para la zona actual.
    - Prioriza zone.tariff_by_class si existe.
    - Fallback a tarifa_agregada / tarifas_by_tipologia si Zone las trae
    - Si no hay data, 0.0 (para que no dispare re-evaluación por tarifa).
    """
    # Caso principal
    if hasattr(zone, "tariff_by_class") and zone.tariff_by_class:
        return _safe_float(zone.tariff_by_class.get(parking_class, 0.0), 0.0)

    # Fallbacks
    if parking_class == "ZER":
        if hasattr(zone, "tarifa_agregada") and zone.tarifa_agregada is not None:
            return _safe_float(zone.tarifa_agregada, 0.0)
        if hasattr(zone, "tarifas_agregadas") and zone.tarifas_agregadas:
            return _safe_float(zone.tarifas_agregadas.get("ZER", 0.0), 0.0)

    if hasattr(zone, "tarifas_by_tipologia") and zone.tarifas_by_tipologia:
        # intentar mapear por nombre de clase directamente
        return _safe_float(zone.tarifas_by_tipologia.get(parking_class, 0.0), 0.0)

    return 0.0


def _occ_ratio(zone: Zone, parking_class: str, vehicle_type: str) -> float:
    """
    Ocupación relativa para (clase, tipo) en la zona.
    - Usa capacity_by_class_type y occupied_by_class_type.
    """
    cap = _safe_float(getattr(zone, "capacity_by_class_type", {}).get(parking_class, {}).get(vehicle_type, 0), 0.0)
    if cap <= 0:
        return 0.0
    occ = _safe_float(getattr(zone, "occupied_by_class_type", {}).get(parking_class, {}).get(vehicle_type, 0), 0.0)
    return max(0.0, min(1.0, occ / cap))


def _get_enforcement_ctx(zone: Zone, vehicle_type: str, cfg: Config) -> tuple[float, float]:
    """
    Devuelve (control_prob, fine) para el tipo de vehículo.
    Si no hay info: (0.0, 0.0) para no disparar re-eval por enforcement.
    """
    control_prob = 0.0
    fine = 0.0

    # fallbacks
    if hasattr(zone, "controles_multa") and zone.controles_multa:
        info = zone.controles_multa.get(vehicle_type)
        if isinstance(info, dict):
            control_prob = _safe_float(info.get("control_prob", 0.0), 0.0)
            fine = _safe_float(info.get("fine", 0.0), 0.0)
        else:
            control_prob = _safe_float(info, 0.0)

    if hasattr(cfg, "controles_multa") and cfg.controles_multa:
        zinfo = cfg.controles_multa.get(getattr(zone, "id", None))
        if isinstance(zinfo, dict):
            vinf = zinfo.get(vehicle_type)
            if isinstance(vinf, dict):
                control_prob = _safe_float(vinf.get("control_prob", control_prob), control_prob)
                fine = _safe_float(vinf.get("fine", fine), fine)

    return control_prob, fine


def _get_agent_ctx_snapshot(agent: Agent, zone: Zone, cfg: Config) -> dict[str, float]:
    """
    Snapshot mínimo de contexto relevante para re-evaluación.
    Se guarda en agent.last_ctx_snapshot (dict con floats).
    """
    vt = agent.vehicle_type

    # Ocupación por tipología relevante (ZER y OffStreet)
    occ_zer = _occ_ratio(zone, "ZER", vt)
    occ_lote = _occ_ratio(zone, "OffStreet", vt)

    # Tarifas por tipología
    tar_zer = _get_zone_tariff_for_class(zone, "ZER", cfg)
    tar_lote = _get_zone_tariff_for_class(zone, "OffStreet", cfg)

    # Enforcement / fine
    control_prob, fine = _get_enforcement_ctx(zone, vt, cfg)

    return {
        "occ_zer": occ_zer,
        "occ_lote": occ_lote,
        "tar_zer": tar_zer,
        "tar_lote": tar_lote,
        "control_prob": control_prob,
        "fine": fine,
    }


def _ctx_changed(
    prev: dict[str, float],
    cur: dict[str, float],
    cfg: Config,
) -> bool:
    """
    Detecta si cambió el contexto lo suficiente para justificar re-evaluación.
    Umbrales configurables
    """
    occ_delta = float(getattr(cfg, "REEVAL_OCC_DELTA", 0.10))
    tar_delta = float(getattr(cfg, "REEVAL_TAR_DELTA", 0.05))
    ctrl_delta = float(getattr(cfg, "REEVAL_CTRL_DELTA", 0.05))
    fine_delta = float(getattr(cfg, "REEVAL_FINE_DELTA", 0.10))

    if abs(cur.get("occ_zer", 0.0) - prev.get("occ_zer", 0.0)) > occ_delta:
        return True
    if abs(cur.get("occ_lote", 0.0) - prev.get("occ_lote", 0.0)) > occ_delta:
        return True

    if abs(cur.get("tar_zer", 0.0) - prev.get("tar_zer", 0.0)) > tar_delta:
        return True
    if abs(cur.get("tar_lote", 0.0) - prev.get("tar_lote", 0.0)) > tar_delta:
        return True

    if abs(cur.get("control_prob", 0.0) - prev.get("control_prob", 0.0)) > ctrl_delta:
        return True

    prev_fine = prev.get("fine", 0.0)
    cur_fine = cur.get("fine", 0.0)
    if prev_fine > 0:
        if abs(cur_fine - prev_fine) / prev_fine > fine_delta:
            return True

    return False


def _should_reevaluate_agent(now: int, a: Agent, z: Zone, cfg: Config) -> bool:
    """
    Decide si un agente debe re-evaluar:
      1) por intervalo desde última decisión
      2) por max wait
      3) por cambio de contexto (ocupación panorama / tarifa panorama)

    Nota: now está en minutos, no en idx. Por eso convertimos tick interval a minutos.
    """
    # -------------------------
    # 1) Intervalo de reevaluación
    # -------------------------
    reeval_every_ticks = int(getattr(cfg, "REEVALUATE_INTERVAL_TICKS", 5) or 5)
    reeval_every_ticks = max(1, reeval_every_ticks)
    reeval_every_min = reeval_every_ticks * int(cfg.TICK_MIN)

    last_decision = getattr(a, "last_decision_tick", None)
    if last_decision is None:
        # nunca decidió en cola -> reevaluar
        return True

    try:
        if (int(now) - int(last_decision)) >= reeval_every_min:
            return True
    except Exception:
        return True

    # -------------------------
    # 2) Max wait
    # -------------------------
    arrival_time = getattr(a, "arrival_time", None)
    if arrival_time is None:
        # debug: esto no debería pasar
        from log.simple_logger import log_warn
        log_warn(f"Agent {getattr(a,'id','?')} sin arrival_time. Asumiendo arrival_time=now.", cfg)
        arrival_time = now
        setattr(a, "arrival_time", arrival_time)

    max_wait_ticks = getattr(a, "max_wait_ticks", None)
    if max_wait_ticks is None:
        # fallback: MAX_WAIT_MIN puede ser None, así que defensivo
        mw_min = getattr(cfg, "MAX_WAIT_MIN", None)
        if mw_min is None:
            # si no hay MAX_WAIT_MIN, usa 0 para no crashear; no fuerza reevaluación por esta vía
            max_wait_ticks = 0
        else:
            max_wait_ticks = int(mw_min) // int(cfg.TICK_MIN)

    try:
        max_wait_min = int(max_wait_ticks) * int(cfg.TICK_MIN)
        waiting_min = int(now) - int(arrival_time)
        if max_wait_min > 0 and waiting_min >= max_wait_min:
            return True
    except Exception:
        # si algo raro pasa, mejor permitir reevaluación
        return True

    # -------------------------
    # 3) Cambio de contexto (panorama)
    # -------------------------
    # Valores previos guardados en el agente (si existen)
    last_occ = getattr(a, "_ctx_last_occ_panorama", None)
    last_tar = getattr(a, "_ctx_last_tar_panorama", None)

    # Calcula panorama actual
    current_occ = _zone_occupancy_panorama_pct(z)
    current_tar = _zone_tariff_panorama(z, cfg, a.vehicle_type, now)

    # Si no hay baseline aún, la fijamos y no dispararmos reevaluación solo por inicialización
    if last_occ is None or last_tar is None:
        setattr(a, "_ctx_last_occ_panorama", float(current_occ))
        setattr(a, "_ctx_last_tar_panorama", float(current_tar))
        setattr(a, "_ctx_last_franja_used", _minutes_to_franja_hhmm(now))
        return False

    # Umbrales (absolutos)
    try:
        if abs(float(current_occ) - float(last_occ)) > 0.10:
            return True
        if abs(float(current_tar) - float(last_tar)) > 0.05:
            return True
    except Exception:
        return True

    return False



# ============================================================
# Core ops: park / leaves / direct admission / tree pass
# ============================================================

def process_leaves(
    now: int,
    zones: dict[int, Zone],
    agents: dict[int, Agent],
    departures_at: dict[int, list[tuple[int, int]]],
    cfg: Optional["Config"] = None,
) -> dict[int, int]:
    leaves_by_zone = defaultdict(int)

    from core.engine import ZONAS_DEBUG, AGENTES_DEBUG_FLUJO

    for aid, zid in departures_at.pop(now, []):
        a = agents.get(aid)
        if not a:
            continue

        # DEBUG: agentes que salen del sistema
        if a.state == "exiting":
            if zid in ZONAS_DEBUG or aid in AGENTES_DEBUG_FLUJO:
                log_sim_agent(f"A{aid}: sale del sistema (zona {zid}, {getattr(a, 'exit_reason', '')})", cfg)
            if aid in agents:
                del agents[aid]
            continue

        if a.state != "parked":
            continue

        z = zones[zid]
        vt = a.vehicle_type
        cls = a.parking_class

        z.occupied_by_class_type[cls][vt] -= 1
        z._invalidate_p_unoc(cls, vt)

        a.state = "done"
        leaves_by_zone[zid] += 1

        log_agent_event(now, aid, zid, "done", "LEAVE", vt, cls)

    return leaves_by_zone


def park(
    agent_id: int,
    z: Zone,
    now: int,
    agents: dict[int, Agent],
          stay_time_default: int,
    departures_at: dict[int, list[tuple[int, int]]],
    cfg: Config
) -> bool:
    a = agents[agent_id]
    vt = a.vehicle_type
    cls = a.parking_class

    free = z.capacity_by_class_type.get(cls, {}).get(vt, 0) - z.occupied_by_class_type.get(cls, {}).get(vt, 0)
    if free <= 0:
        return False

    a.enter_time = now

# $ TIEMPO DE PARQUEO REAL POR ZONA / FRANJA

    a.stay_time = parking_time_minutes_for_agent(
        now=now,
        z=z,
        a=a,
        cfg=cfg,
    )

    a.leave_time = now + a.stay_time
    # Redondear al siguiente múltiplo de TICK_MIN
    tick_min = int(getattr(cfg, "TICK_MIN", 5))
    a.leave_time = ((a.leave_time + tick_min - 1) // tick_min) * tick_min
    a.state = "parked"

    z.occupied_by_class_type[cls][vt] += 1
    departures_at.setdefault(a.leave_time, []).append((agent_id, z.id))
    return True


def _attempt_direct_admission(
    now: int,
    z: Zone,
                   agents: dict[int, Agent],
    cfg: Config,
                     departures_at: dict[int, list[tuple[int, int]]],
    enters_by_zone: dict[int, int],
) -> int:
    """
    Intenta parquear desde la cola actual de z. Devuelve cuántos entraron.
    """
    if not z.queue:
        return 0

    qlen = len(z.queue)
    if qlen == 0:
        return 0

    snapshot_ids = list(z.queue)

    cap_by_cls = z.capacity_by_class_type
    occ_by_cls = z.occupied_by_class_type

    free_map: dict[tuple[str, str], int] = {}
    for cls, vt_map in cap_by_cls.items():
        occ_map = occ_by_cls.get(cls, {})
        for vt, cap in vt_map.items():
            free_map[(cls, vt)] = max(int(cap) - int(occ_map.get(vt, 0)), 0)

    present = set((agents[aid].parking_class, agents[aid].vehicle_type) for aid in snapshot_ids if aid in agents)
    any_free_for_present = any(free_map.get(key, 0) > 0 for key in present)
    if not any_free_for_present:
        return 0

    progressed = 0
    next_queue = deque()

    for _ in range(qlen):
        aid = z.queue.popleft()
        a = agents.get(aid)
        if not a:
            continue

        vt = a.vehicle_type
        cls = a.parking_class
        key = (cls, vt)

        if free_map.get(key, 0) > 0:
            if park(aid, z, now, agents, cfg.STAY_TIME_DEFAULT, departures_at, cfg):
                enters_by_zone[z.id] += 1
                log_agent_event(now, aid, z.id, "parked", "ENTER", vt, cls)
                free_map[key] -= 1
                progressed += 1
                continue

        next_queue.append(aid)

    z.queue = next_queue
    return progressed


def _reevaluate_queue_decisions(
    now: int,
    z: Zone,
    zones: dict[int, Zone],
    agents: dict[int, Agent],
    cfg: Config,
    scheduled_relocs: dict[int, list[tuple[int, int, int]]],
) -> bool:
    """
    Aplica el árbol V2 a agentes elegibles para re-evaluación.
    Devuelve True si hubo progreso (migró alguien o cambió clase).
    """
    if not z.queue:
        return False

    progressed = False
    N = len(z.queue)
    next_queue = deque()

    # vecinos para fase 2 (por pass; consistente y barato)
    neighbor_ids = nearest_candidates(cfg, z.id)
    neighbor_zones = [zones[nz] for nz in neighbor_ids if nz in zones]

    for _ in range(N):
        aid = z.queue.popleft()
        a = agents.get(aid)
        if not a:
            continue

        # Inicializa snapshot si no existe (baseline para "cambio de contexto")
        if not hasattr(a, "last_ctx_snapshot") or not isinstance(getattr(a, "last_ctx_snapshot", None), dict):
            a.last_ctx_snapshot = _get_agent_ctx_snapshot(a, z, cfg)

        # No hacer cambios si no hay necesidad de reevaluar
        if not _should_reevaluate_agent(now=now, a=a, z=z, cfg=cfg):
            next_queue.append(aid)
            continue

        # Marcadores (importante: separar "reeval" de "decision")
        a.last_reeval_tick = now

        # zona actual para el árbol
        a.current_zone = z

        outcome: DecisionOutcome = decision_tree_tick_v2(
            now=now,
            agent=a,
            current_zone=z,
            neighbor_zones=neighbor_zones,
            cfg=cfg,
            params_model=PARAMS,
        )

        avg_occ = avg_zone_occupancy_pct(z)
        avg_tariff = avg_zone_tariff_thousands(z, a.vehicle_type, now, cfg)


        trace_decision(
            now=now, agent_id=aid, zone_id=z.id, vehicle_type=a.vehicle_type,
            cluster_id=getattr(a, "profile_label", None), outcome=outcome,
            occ_pct=float(getattr(z, "occ_pct", 0.0)), avg_tariff=float(avg_tariff),
            queue_len=int(len(z.queue)))
        # Actualiza baseline de contexto después de ejecutar el árbol
        # (para que el "cambio de contexto" se compare contra el último estado observado)
        setattr(a, "_ctx_last_occ_panorama", float(_zone_occupancy_panorama_pct(z)))
        setattr(a, "_ctx_last_tar_panorama", float(_zone_tariff_panorama(z, cfg, a.vehicle_type, now)))
        setattr(a, "_ctx_last_franja_used", _minutes_to_franja_hhmm(now))

        moved = False

        # ------------------------------------------------------------
        # $ PASO 2.2: FASE 2: MIGRAR -> programar relocalización
        # ------------------------------------------------------------
        if outcome.migrated and outcome.dest_zone_id is not None and outcome.dest_zone_id in zones:
            new_zid = int(outcome.dest_zone_id)

            a.state = "moving"
            a.reloc_hops = 1

            log_agent_event(
                now,
                aid,
                z.id,
                "moving",
                "RELOCATE_FROM_QUEUE_V2",
                a.vehicle_type,
                a.parking_class,
                origin_zone=z.id,
                new_zone=new_zid,
            )

            delay = travel_delay_between(z.id, new_zid, cfg)
            arrival_time_next = ceil_to_tick(now, delay, cfg.TICK_MIN)
            scheduled_relocs.setdefault(arrival_time_next, []).append((aid, new_zid, z.id))

            progressed = True
            moved = True

        # ------------------------------------------------------------
        # $ PASO 2.3: FASE 3: PERMANECE -> ilegal/legal -> cambiar clase
        # ------------------------------------------------------------
        if (not moved) and (not outcome.migrated):
            # ILEGAL
            if outcome.choose_illegal:
                a.parking_class = "Unregulated"
                a.state = "waiting"

                log_agent_event(
                    now,
                    aid,
                    z.id,
                    "waiting",
                    "DECISION_TREE_ILLEGAL",
                    a.vehicle_type,
                    a.parking_class,
                    origin_zone=z.id,
                    new_zone=z.id,
                )

                next_queue.append(aid)
                progressed = True
                moved = True

            # LEGAL: ZER / Lote
            elif outcome.chosen_legal_type in ("zer", "lote"):
                a.parking_class = "ZER" if outcome.chosen_legal_type == "zer" else "OffStreet"
                a.state = "waiting"

                log_agent_event(
                    now,
                    aid,
                    z.id,
                    "waiting",
                    "DECISION_TREE_LEGAL",
                    a.vehicle_type,
                    a.parking_class,
                    origin_zone=z.id,
                    new_zone=z.id,
                )

                next_queue.append(aid)
                progressed = True
                moved = True

        # Snapshot post-decision: solo si la decisión fue evaluada.
        # Esto es lo que hace que "cambio de contexto" tenga baseline real.
        if moved:
            a.last_ctx_snapshot = _get_agent_ctx_snapshot(a, z, cfg)

        if not moved:
            next_queue.append(aid)

    z.queue = next_queue
    return progressed


# ============================================================
# Public API: admit_from_queue
# ============================================================

def admit_from_queue(
    now: int,
    zones: dict[int, Zone],
    agents: dict[int, Agent],
    cfg: Config,
    scheduled_relocs: dict[int, list[tuple[int, int, int]]],
    departures_at: dict[int, list[tuple[int, int]]],
    QUEUE_RELOCATE_PROB: float,   # legacy (no usado en V2)
    pick_nearest_zone,            # legacy (no usado en V2)
    scheduled_reclass: dict[int, List[tuple[int, int, str]]],  # legacy (no usado en V2)
    intra_reclass_prob: float,    # legacy (no usado en V2)
) -> dict[int, int]:
    """
    Bucle de admisión V2 (con re-evaluación + cambio de contexto):

    En el MISMO tick:
      1) Intento de admisión directa por lotes (batch park).
      2) Si la cola sigue atascada, re-evaluación (gate + árbol V2).
      3) Repite hasta que no haya progreso.

    Bound para evitar loops infinitos por flips de clase/decisión.
    """
    enters_by_zone = defaultdict(int)

    USE_STRUCTURED_QUEUE_FLOW = bool(getattr(cfg, "USE_STRUCTURED_QUEUE_FLOW", True))

    max_passes = int(getattr(cfg, "MAX_QUEUE_PASSES_PER_TICK", 10))
    max_passes = max(1, max_passes)

    for z in zones.values():
        if not getattr(z, "queue", None):
            continue

        passes = 0
        made_progress = True

        while made_progress and z.queue and passes < max_passes:
            passes += 1
            made_progress = False

            # ============================================================
            # $ PASO 1. INTENTO DE ADMISIÓN DIRECTA
            # ============================================================
            entered = _attempt_direct_admission(
                now=now,
                z=z,
                agents=agents,
                cfg=cfg,
                departures_at=departures_at,
                enters_by_zone=enters_by_zone,
            )
            if entered > 0:
                made_progress = True
                continue  # intenta de nuevo en el mismo tick (puede quedar cupo para otros)

            if not z.queue:
                break

            # ============================================================
            # $ PASO 2. SI NO HAY CUPOS -> EVALUAR RE-EVALUACIÓN + ÁRBOL
            # ============================================================
            if USE_STRUCTURED_QUEUE_FLOW:
                progressed_reeval = _reevaluate_queue_decisions(
                    now=now,
                    z=z,
                    zones=zones,
                    agents=agents,
                    cfg=cfg,
                    scheduled_relocs=scheduled_relocs,
                )
                if progressed_reeval:
                    made_progress = True
                    continue

            # ============================================================
            # $ PASO 3. ACTUALIZAR COLA Y CONTINUAR (sin progreso -> stop)
            # ============================================================
            break

    return enters_by_zone
