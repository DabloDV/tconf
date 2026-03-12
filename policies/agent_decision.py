from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
import csv
import math
import os
import random

from config import Config, Zone, Agent
from core.utils import walking_distance, occupancy_pct
from inout.demand_preload import PARAMS

# ---------------------
# Debug CSV
# ---------------------
DEBUG_ZONES = {816, 1172, 1179}
_DEBUG_LOG_PATH: Optional[str] = None


# ---------------------
# Tariff sanity + cache
# ---------------------
_TARIFF_CACHE: Dict[Tuple[int, str, str, str], float] = {}
_TARIFF_MAX_COP = 200_000.0  # 200K COP/hora


def _coerce_tariff_cop(raw: Any) -> Optional[float]:
    """
    Convierte a COP (float) y descarta basura (timestamps, ints gigantes, NaN, etc).
    Retorna None si no es usable.   
    """
    if raw is None:
        return None


    if isinstance(raw, bool):
        return None

    # Números directos
    if isinstance(raw, (int, float)):
        x = float(raw)
        if not math.isfinite(x):
            return None
        if x < 0 or x > _TARIFF_MAX_COP:
            return None
        return x

    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None
        # normalización. Quita separadores de miles
        s = s.replace(" ", "")
        s = s.replace(".", "")
        s = s.replace(",", "")
        if not s.isdigit():
            return None
        x = float(s)
        if x < 0 or x > _TARIFF_MAX_COP:
            return None
        return x

    # Otros tipos (datetime, numpy, objetos raros)
    return None


def _get_zone_debug_csv_path() -> str:
    """
    Un archivo por corrida (timestamp). No se sobreescribe.
    """
    global _DEBUG_LOG_PATH
    if _DEBUG_LOG_PATH:
        return _DEBUG_LOG_PATH

    log_dir = os.path.join(os.getcwd(), "logs")
    os.makedirs(log_dir, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    _DEBUG_LOG_PATH = os.path.join(log_dir, f"zone_debug_{ts}.csv")
    return _DEBUG_LOG_PATH


def _append_zone_debug_row(
    *,
    zid: int,
    vehicle_type: str,
    best_legal_cost: float,
    free_zer: int,
    free_lote: int,
    zer_tar: float,
    lote_tar: float,
    candidates_total: int,
    candidates_sample: str,
    p_illegal: float,
    prob_migrar: float,
    tar_i: float,
    occ_i: float,
    legal_cost: float,
    control_prob: float,
    fine: float,
    now: Optional[int] = None,
    agent_id: Optional[int] = None,
) -> None:
    """
    CSV simple. Si falla, no rompe simulación.
    """
    try:
        path = _get_zone_debug_csv_path()
        file_exists = os.path.exists(path)

        headers = [
            "timestamp", "now", "agent_id", "zid", "vehicle_type",
            "best_legal_cost",
            "free_zer", "free_lote",
            "zer_tar", "lote_tar",
            "candidates_total", "candidates_sample",
            "p_illegal", "prob_migrar", "tar_i",
            "occ_i", "legal_cost", "control_prob", "fine",
        ]

        row = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "now": now if now is not None else "",
            "agent_id": agent_id if agent_id is not None else "",
            "zid": zid,
            "vehicle_type": vehicle_type,
            "best_legal_cost": float(best_legal_cost),
            "free_zer": int(free_zer),
            "free_lote": int(free_lote),
            "zer_tar": float(zer_tar),
            "lote_tar": float(lote_tar),
            "candidates_total": int(candidates_total),
            "candidates_sample": candidates_sample,
            "p_illegal": float(p_illegal),
            "prob_migrar": float(prob_migrar),
            "tar_i": float(tar_i),
            "occ_i": float(occ_i),
            "legal_cost": float(legal_cost),
            "control_prob": float(control_prob),
            "fine": float(fine),
        }

        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=headers)
            if not file_exists:
                w.writeheader()
            w.writerow(row)

    except Exception:
        pass


def _now_to_franja_hhmm(now_min: int) -> str:
    h = int(now_min // 60) % 24
    m = int(now_min % 60)
    return f"{h:02d}{m:02d}"


def get_enforcement_for_zone(cfg: Config, zid: int, vehicle_type: str, now_min: int) -> tuple[float, float]:
    controles = getattr(cfg, "controles_multa", {}) or {}
    zmap = controles.get(int(zid), {}) or {}
    vmap = zmap.get(str(vehicle_type), {}) or {}

    franja = _now_to_franja_hhmm(int(now_min))
    rec = vmap.get(franja)
    if not rec:
        return 0.0, 0.0

    p = float(rec.get("prob_multa", 0.0))
    if p < 0.0:
        p = 0.0
    elif p > 1.0:
        p = 1.0

    f = float(rec.get("valor_multa", 0.0))
    return p, f


# --------------------------------------------------------------------------
# Logistic
# --------------------------------------------------------------------------
def _clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else hi if x > hi else x


def logistic(x: float) -> float:
    x = _clamp(x, -60.0, 60.0)
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


# --------------------------------------------------------------------------
# Migration params
# --------------------------------------------------------------------------
def _vehicle_key_for_params(vehicle_type: str) -> Optional[str]:
    if vehicle_type == "Car":
        return "Auto"
    if vehicle_type == "Motorbike":
        return "Moto"
    return None


def _legal_type_to_class_key(t: str) -> str:
    t = (t or "").strip()
    tl = t.lower()
    if tl == "zer":
        return "ZER"
    if tl == "lote":
        return "OffStreet"
    if tl == "illegal":
        return "Unregulated"
    return t


def get_params_migration(vehicle_type: str, cluster_id: str, params_model: Dict) -> Dict[str, float]:
    params_key = _vehicle_key_for_params(vehicle_type)
    if params_key is None:
        raise ValueError("vehicle_type must be 'Car' or 'Motorbike' for migration model")

    veh = params_model[params_key]

    a_0 = float(veh["a_0"])
    a_1 = float(veh["a_1"])
    a_2 = float(veh["a_2"])
    WTP_k = float(veh["WTP_k"][cluster_id])

    alpha = float(veh["alpha"])
    beta = float(veh["beta"][cluster_id])
    gamma = float(veh["gamma"])

    return {
        "a_0": a_0,
        "a_1": a_1,
        "a_2": a_2,
        "WTP_k": WTP_k,
        "alpha": alpha,
        "beta": beta,
        "gamma": gamma,
    }


# --------------------------------------------------------------------------
# Tariff lookup (optimizado: evita sort() en cada call)
# --------------------------------------------------------------------------
def _pick_last_known_slot(d: Dict[str, Any], franja: str) -> Optional[str]:
    """
    Devuelve la key "HHMM" más cercana hacia atrás (<= franja). Si no hay, devuelve la menor.
    Asume keys tipo "700", "0700", "1600", etc.
    """
    best_leq: Optional[str] = None
    min_key: Optional[str] = None

    for k in d.keys():
        ks = str(k).zfill(4)
        if not ks.isdigit():
            continue

        if min_key is None or ks < min_key:
            min_key = ks

        if ks <= franja and (best_leq is None or ks > best_leq):
            best_leq = ks

    return best_leq if best_leq is not None else min_key

def _pick_timeslot_value(d: Dict[str, Any], franja: str) -> Any:
    """
    d: mapping { "HHMM": value }
    Devuelve el valor del último slot <= franja; si no hay, el primero.
    """
    keys = [str(k).zfill(4) for k in d.keys() if str(k).zfill(4).isdigit()]
    if not keys:
        return None
    keys.sort()
    picked = None
    for k in keys:
        if k <= franja:
            picked = k
        else:
            break
    if picked is None:
        picked = keys[0]
    return d.get(picked)


def _tariff_thousands_from_cfg(cfg: Config, zid: int, tipologia: str, vt: str, now_min: int) -> float:
    franja = _now_to_franja_hhmm(int(now_min))

    cache_key = (int(zid), str(tipologia), str(vt), str(franja))
    cached = _TARIFF_CACHE.get(cache_key)
    if cached is not None:
        return cached

    # 1) Por tipología
    tbt = getattr(cfg, "tarifas_by_tipologia", None) or {}
    zt = tbt.get(int(zid), {}) or {}
    tt = zt.get(str(tipologia), {}) or {}
    tv = tt.get(str(vt), {}) or {}
    if isinstance(tv, dict):
        raw = _pick_timeslot_value(tv, franja)
        cop = _coerce_tariff_cop(raw)
        if cop is not None:
            out = cop / 1000.0
            _TARIFF_CACHE[cache_key] = out
            return out

    # 2) Agregada por zona
    tag = getattr(cfg, "tarifas_agregadas", None) or {}
    za = tag.get(int(zid), {}) or {}
    av = za.get(str(vt), {}) or {}
    if isinstance(av, dict):
        raw = _pick_timeslot_value(av, franja)
        cop = _coerce_tariff_cop(raw)
        if cop is not None:
            out = cop / 1000.0
            _TARIFF_CACHE[cache_key] = out
            return out

    # 3) Global agregada
    tgg = getattr(cfg, "tarifas_globales_agregadas", None) or {}
    gv = tgg.get(str(vt), {}) or {}
    if isinstance(gv, dict):
        raw = _pick_timeslot_value(gv, franja)
        cop = _coerce_tariff_cop(raw)
        if cop is not None:
            out = cop / 1000.0
            _TARIFF_CACHE[cache_key] = out
            return out

    _TARIFF_CACHE[cache_key] = 0.0
    return 0.0



# --------------------------------------------------------------------------
# prob_migrate: acepta tar_i opcional (cacheable)
# --------------------------------------------------------------------------
def prob_migrate(
    agent: Agent,
    params_model: Dict,
    cfg: Config,
    now_min: int,
    occ_full_threshold: float = 0.99,
    tar_i: Optional[float] = None,
    occ_i: Optional[float] = None,  
) -> float:
    if agent.profile_label is None:
        return 0.0

    params_key = _vehicle_key_for_params(agent.vehicle_type)
    if params_key is None:
        return 0.0

    current_zone = agent.current_zone
    if not isinstance(current_zone, Zone):
        return 0.0

    p = get_params_migration(agent.vehicle_type, agent.profile_label, params_model)

    if occ_i is None:
        occ_i = occupancy_pct(current_zone)

    if occ_i >= occ_full_threshold:
        return 1.0

    if tar_i is None:
        tipologia = _legal_type_to_class_key(str(getattr(agent, "parking_class", "") or ""))
        tar_i = _tariff_thousands_from_cfg(cfg, current_zone.id, tipologia, agent.vehicle_type, now_min)

    rel_tariff = float(tar_i) / max(p["WTP_k"], 1e-6)
    arg = p["a_0"] + p["a_1"] * float(occ_i) + p["a_2"] * rel_tariff
    return logistic(arg)


def decide_migrate(
    agent: Agent,
    params_model: Dict,
    cfg: Config,
    now_min: int,
    rng: Optional[random.Random] = None,
    q_migrate: Optional[float] = None,
) -> bool:
    if rng is None:
        rng = random

    q = float(q_migrate) if q_migrate is not None else prob_migrate(agent, params_model, cfg, now_min)
    if q <= 0.0:
        return False
    if q >= 1.0:
        return True
    return rng.random() < q


# --------------------------------------------------------------------------
# attraction_weight
# --------------------------------------------------------------------------
def attraction_weight(
    agent: Agent,
    neighbor: Zone,
    params_model: Dict,
    cfg: Config,
    now_min: int,
    occ_full_threshold: float = 0.99,
) -> float:
    if agent.profile_label is None:
        return 0.0

    params_key = _vehicle_key_for_params(agent.vehicle_type)
    if params_key is None:
        return 0.0

    p = get_params_migration(agent.vehicle_type, agent.profile_label, params_model)

    origin_id = getattr(agent, "origin_zone", None)
    if origin_id is None:
        origin_zone = agent.current_zone
        if isinstance(origin_zone, Zone):
            origin_id = origin_zone.id
        else:
            origin_id = getattr(agent, "target_zone", None)

    if origin_id is None:
        return 0.0

    d_ij = walking_distance(origin_id, neighbor.id, cfg)

    tipologia = _legal_type_to_class_key(str(getattr(agent, "parking_class", "") or ""))
    tar_j = _tariff_thousands_from_cfg(cfg, neighbor.id, tipologia, agent.vehicle_type, now_min)
    occ_j = occupancy_pct(neighbor)

    if occ_j >= occ_full_threshold:
        return 0.0

    expo = -p["alpha"] * d_ij - p["beta"] * tar_j - p["gamma"] * occ_j
    try:
        return math.exp(expo)
    except OverflowError:
        return 0.0


def choose_destination(
    agent: Agent,
    neighbors: List[Zone],
    params_model: Dict,
    cfg: Config,
    now_min: int,
    rng: Optional[random.Random] = None,
) -> Zone:
    if rng is None:
        rng = random
    if not neighbors:
        raise ValueError("neighbors list cannot be empty")

    weights = [attraction_weight(agent, z, params_model, cfg, now_min) for z in neighbors]
    if sum(weights) <= 0.0:
        return rng.choice(neighbors)
    return rng.choices(population=neighbors, weights=weights, k=1)[0]


# --------------------------------------------------------------------------
# phase2_migration: acepta q_migrate opcional para evitar recomputar
# --------------------------------------------------------------------------
def phase2_migration(
    agent: Agent,
    neighbors: List[Zone],
    params_model: Dict,
    cfg: Config,
    now_min: int,
    rng: Optional[random.Random] = None,
    q_migrate: Optional[float] = None,
) -> Tuple[Zone, bool]:
    if rng is None:
        rng = random

    current_zone = agent.current_zone
    if not isinstance(current_zone, Zone):
        if not neighbors:
            raise ValueError("phase2_migration requires at least one neighbor")
        current_zone = neighbors[0]

    if not decide_migrate(agent, params_model, cfg, now_min, rng, q_migrate=q_migrate):
        return current_zone, False

    dest_zone = choose_destination(agent, neighbors, params_model, cfg, now_min, rng)
    return dest_zone, True


# --------------------------------------------------------------------------
# Phase 3 - illegal choice
# --------------------------------------------------------------------------
def get_thetas(vehicle_type: str, cluster_id: str, params_model: Dict) -> Tuple[float, float, float]:
    params_key = _vehicle_key_for_params(vehicle_type)
    if params_key is None:
        raise ValueError("vehicle_type must be 'Car' or 'Motorbike' for illegal-choice model")

    veh = params_model[params_key]
    theta_0 = float(veh["theta_0"][cluster_id])
    theta_1 = float(veh["theta_1"]["miles"][cluster_id])
    theta_2 = float(veh["theta_2"]["miles"][cluster_id])
    return theta_0, theta_1, theta_2


def calculate_savings_and_risk(
    best_legal_cost: float,
    illegal_cost: float,
    control_prob: float,
    fine: float,
    usage_hours: float = 1.0,
) -> Tuple[float, float]:
    savings = best_legal_cost - illegal_cost
    risk = (control_prob * fine) / max(usage_hours, 1e-6)
    return savings, risk


def V_illegal(savings: float, risk: float, theta_0: float, theta_1: float, theta_2: float) -> float:
    return theta_0 + theta_1 * savings - theta_2 * risk


def prob_illegal_agent(
    agent: Agent,
    best_legal_cost: float,
    illegal_cost: float,
    control_prob: float,
    fine: float,
    usage_hours: float,
    params_model: Dict,
) -> float:
    cluster_id = getattr(agent, "profile_label", None)
    if cluster_id is None:
        return 0.0

    theta_0, theta_1, theta_2 = get_thetas(agent.vehicle_type, cluster_id, params_model)
    savings, risk = calculate_savings_and_risk(best_legal_cost, illegal_cost, control_prob, fine, usage_hours)
    V = V_illegal(savings, risk, theta_0, theta_1, theta_2)
    return logistic(V)


def phase3_stage1_legal_vs_illegal(
    agent: Agent,
    best_legal_cost: float,
    illegal_cost: float,
    control_prob: float,
    fine: float,
    usage_hours: float,
    params_model: Dict,
    rng: Optional[random.Random] = None,
    p_illegal: Optional[float] = None,
) -> bool:
    if rng is None:
        rng = random

    p = float(p_illegal) if p_illegal is not None else prob_illegal_agent(
        agent=agent,
        best_legal_cost=best_legal_cost,
        illegal_cost=illegal_cost,
        control_prob=control_prob,
        fine=fine,
        usage_hours=usage_hours,
        params_model=params_model,
    )
    return rng.random() < p


# --------------------------------------------------------------------------
# Phase 3 - legal choice
# --------------------------------------------------------------------------
@dataclass
class LegalOption:
    type: str
    tar: float
    occ: float
    available_slots: int


def get_free_capacity_fast(zone: Zone, parking_class: str, vehicle_type: str) -> int:
    cap = zone.capacity_by_class_type.get(parking_class, {}).get(vehicle_type, 0)
    occ = zone.occupied_by_class_type.get(parking_class, {}).get(vehicle_type, 0)
    return max(int(cap) - int(occ), 0)


def get_capacity_summary(zone: Zone, vehicle_type: str) -> Dict[str, int]:
    return {
        "illegal": get_free_capacity_fast(zone, "Unregulated", vehicle_type),
        "zer": get_free_capacity_fast(zone, "ZER", vehicle_type),
        "offstreet": get_free_capacity_fast(zone, "OffStreet", vehicle_type),
    }


def _aggregate_typology_stats(z: Zone, class_keys: List[str]) -> Tuple[float, int, int]:
    total_cap = 0
    total_occ = 0

    for cls in class_keys:
        cap_map = z.capacity_by_class_type.get(cls, {})
        occ_map = z.occupied_by_class_type.get(cls, {})
        for vt, cap in cap_map.items():
            cap_i = max(int(cap), 0)
            occ_i = max(int(occ_map.get(vt, 0)), 0)
            total_cap += cap_i
            total_occ += occ_i

    free_slots = max(total_cap - total_occ, 0)
    occ_ratio = (total_occ / total_cap) if total_cap > 0 else 0.0
    return occ_ratio, total_cap, free_slots


def get_legal_parameters(vehicle_type: str, cluster_id: str, option: LegalOption, params_model: Dict) -> Dict[str, float]:
    params_key = _vehicle_key_for_params(vehicle_type)
    if params_key is None:
        raise ValueError("vehicle_type must be 'Car' or 'Motorbike' for legal typology model")

    veh = params_model[params_key]
    return {
        "tau": float(veh["tau"][option.type.lower()][cluster_id]),
        "beta_tar": float(veh["beta_tar"]["miles"]),
        "beta_occ": float(veh["beta_occ"]["miles"]),
    }


def legal_util(option: LegalOption, params: Dict[str, float]) -> float:
    return params["tau"] + params["beta_tar"] * option.tar + params["beta_occ"] * option.occ


def phase3_stage2_choose_legal_typology(
    agent: Agent,
    legal_options: List[LegalOption],
    params_model: Dict,
    rng: Optional[random.Random] = None,
) -> str:
    if rng is None:
        rng = random

    valid_options = [op for op in legal_options if op.available_slots > 0]
    if not valid_options:
        raise RuntimeError("Sin cupos legales disponibles en el hexágono.")

    if len(valid_options) == 1:
        return valid_options[0].type

    if agent.vehicle_type not in ("Car", "Motorbike"):
        return min(valid_options, key=lambda op: op.tar).type

    valid_options = sorted(valid_options, key=lambda op: op.type)
    cluster_id = getattr(agent, "profile_label", None)
    if cluster_id is None:
        return min(valid_options, key=lambda op: op.tar).type

    utils: List[float] = []
    option_types: List[str] = []
    for op in valid_options:
        params = get_legal_parameters(agent.vehicle_type, cluster_id, op, params_model)
        utils.append(legal_util(op, params))
        option_types.append(op.type)

    max_u = max(utils)
    exp_utils = [math.exp(u - max_u) for u in utils]
    return rng.choices(population=option_types, weights=exp_utils, k=1)[0]


# --------------------------------------------------------------------------
# Context build: ahora incluye occ_i / legal_cost / control_prob / fine (y reuso)
# --------------------------------------------------------------------------
def build_phase3_context(
    agent: Agent,
    zone: Zone,
    cfg: Config,
    params_model: Dict,
    now: int,
) -> Dict[str, Any]:
    zid = int(zone.id)
    vt = str(agent.vehicle_type)

    occ_i = float(occupancy_pct(zone))

    control_prob, fine = get_enforcement_for_zone(cfg, zid, vt, now)

    st_min = getattr(agent, "stay_time", None)
    if st_min is None or float(st_min) <= 0:
        st_min = float(getattr(cfg, "STAY_TIME_DEFAULT", 60) or 60)
    usage_hours = max(float(st_min) / 60.0, 1e-6)

    # Oferta
    occ_zer, _, free_zer = _aggregate_typology_stats(zone, ["ZER"])
    occ_lote, _, free_lote = _aggregate_typology_stats(zone, ["OffStreet"])
    occ_illegal, _, free_illegal = _aggregate_typology_stats(zone, ["Unregulated"])

    illegal_slots_available = free_illegal > 0

    zer_tar = _tariff_thousands_from_cfg(cfg, zid, "ZER", vt, now) if free_zer > 0 else 0.0
    lote_tar = _tariff_thousands_from_cfg(cfg, zid, "OffStreet", vt, now) if free_lote > 0 else 0.0

    illegal_tar = 0.0
    illegal_cost = illegal_tar

    legal_candidates: List[Tuple[str, float, int]] = []
    if free_zer > 0:
        legal_candidates.append(("zer", float(zer_tar), int(free_zer)))
    if free_lote > 0:
        legal_candidates.append(("lote", float(lote_tar), int(free_lote)))

    best_legal_cost = min((c[1] for c in legal_candidates), default=0.0)

    legal_cost = float(best_legal_cost)

    # Tarifa i
    tipologia_i = _legal_type_to_class_key(str(getattr(agent, "parking_class", "") or ""))
    tar_i = float(_tariff_thousands_from_cfg(cfg, zid, tipologia_i, vt, now))

    # Prob migrar (reusa occ_i y tar_i)
    prob_migrar = float(prob_migrate(agent, params_model, cfg, now, tar_i=tar_i, occ_i=occ_i))

    # p_illegal (solo si aplica)
    if agent.vehicle_type in ("Car", "Motorbike") and getattr(agent, "profile_label", None) is not None:
        p_illegal = float(prob_illegal_agent(
            agent=agent,
            best_legal_cost=float(best_legal_cost),
            illegal_cost=float(illegal_cost),
            control_prob=float(control_prob),
            fine=float(fine),
            usage_hours=float(usage_hours),
            params_model=params_model,
        ))
    else:
        p_illegal = 0.0

    # Debug I/O: solo aquí
    if zid in DEBUG_ZONES:
        candidates_total = len(legal_candidates)
        candidates_sample = str(legal_candidates[:5]) if legal_candidates else "[]"
        _append_zone_debug_row(
            zid=zid,
            vehicle_type=vt,
            best_legal_cost=float(best_legal_cost),
            free_zer=int(free_zer),
            free_lote=int(free_lote),
            zer_tar=float(zer_tar),
            lote_tar=float(lote_tar),
            candidates_total=int(candidates_total),
            candidates_sample=candidates_sample,
            p_illegal=float(p_illegal),
            prob_migrar=float(prob_migrar),
            tar_i=float(tar_i),
            occ_i=float(occ_i),
            legal_cost=float(legal_cost),
            control_prob=float(control_prob),
            fine=float(fine),
            now=now,
            agent_id=getattr(agent, "id", None),
        )

    legal_options: List[LegalOption] = []
    if free_zer > 0:
        legal_options.append(LegalOption(type="zer", tar=float(zer_tar), occ=float(occ_zer), available_slots=int(free_zer)))
    if free_lote > 0:
        legal_options.append(LegalOption(type="lote", tar=float(lote_tar), occ=float(occ_lote), available_slots=int(free_lote)))

    return {
        "illegal_slots_available": bool(illegal_slots_available),
        "best_legal_cost": float(best_legal_cost),
        "legal_cost": float(legal_cost),
        "illegal_cost": float(illegal_cost),
        "control_prob": float(control_prob),  
        "fine": float(fine),
        "usage_hours": float(usage_hours),
        "legal_options": legal_options,
        "occ_illegal": float(occ_illegal),
        "occ_i": float(occ_i),
        "tar_i": float(tar_i),
        "prob_migrar": float(prob_migrar),
        "p_illegal": float(p_illegal),
    }


# --------------------------------------------------------------------------
# Decision outcome
# --------------------------------------------------------------------------
@dataclass
class DecisionOutcome:
    migrated: bool
    dest_zone_id: Optional[int] = None
    choose_illegal: Optional[bool] = None
    chosen_legal_type: Optional[str] = None


def _has_any_free_capacity_for_vehicle(zone: Zone, vt: str) -> bool:
    """
    Micro-opt: corta rápido al ver cualquier clase con cupo para vt.
    """
    cap_by = zone.capacity_by_class_type
    occ_by = zone.occupied_by_class_type
    for cls, vt_map in cap_by.items():
        cap = int(vt_map.get(vt, 0) or 0)
        if cap <= 0:
            continue
        occ = int((occ_by.get(cls, {}) or {}).get(vt, 0) or 0)
        if cap - occ > 0:
            return True
    return False


def decision_tree_tick(
    agent: Agent,
    current_zone: Zone,
    neighbor_zones: list[Zone],
    cfg: Config,
    params_model: dict,
    now: int,
    rng: Optional[random.Random] = None,
) -> DecisionOutcome:
    if rng is None:
        rng = random

    ctx_box: Dict[str, Optional[Dict[str, Any]]] = {"ctx": None}

    def get_ctx() -> Dict[str, Any]:
        if ctx_box["ctx"] is None:
            ctx_box["ctx"] = build_phase3_context(agent, current_zone, cfg, params_model, now)
        return ctx_box["ctx"]

    vt = str(agent.vehicle_type)

    valid_neighbors: List[Zone] = []
    for nz in neighbor_zones:
        if _has_any_free_capacity_for_vehicle(nz, vt):
            valid_neighbors.append(nz)

    # Reusar prob_migrar SOLO si esa zona es debug
    q_migrate: Optional[float] = None
    if current_zone.id in DEBUG_ZONES:
        q_migrate = float(get_ctx()["prob_migrar"])

    if valid_neighbors:
        dest_zone, migrated = phase2_migration(
            agent=agent,
            neighbors=valid_neighbors,
            params_model=params_model,
            cfg=cfg,
            now_min=now,
            rng=rng,
            q_migrate=q_migrate,
        )
    else:
        migrated = False
        dest_zone = None

    if migrated and isinstance(dest_zone, Zone):
        agent.last_decision_tick = now
        return DecisionOutcome(migrated=True, dest_zone_id=dest_zone.id)

    ctx = get_ctx()

    # Optimización: illegal availability
    illegal_slots_available = get_free_capacity_fast(current_zone, "Unregulated", vt) > 0

    if vt not in ("Car", "Motorbike") or not illegal_slots_available:
        choose_illegal = False
    else:
        choose_illegal = phase3_stage1_legal_vs_illegal(
            agent=agent,
            best_legal_cost=float(ctx["best_legal_cost"]),
            illegal_cost=float(ctx["illegal_cost"]),
            control_prob=float(ctx["control_prob"]),
            fine=float(ctx["fine"]),
            usage_hours=float(ctx["usage_hours"]),
            params_model=params_model,
            rng=rng,
            p_illegal=float(ctx["p_illegal"]),  # reuso real
        )

    if choose_illegal:
        agent.last_decision_tick = now
        return DecisionOutcome(migrated=False, dest_zone_id=current_zone.id, choose_illegal=True)

    # Optimización: free legal con helper
    legal_options: List[LegalOption] = []
    for opt in ctx["legal_options"]:
        cls = _legal_type_to_class_key(opt.type)
        if get_free_capacity_fast(current_zone, cls, vt) > 0:
            legal_options.append(opt)

    if not legal_options:
        agent.last_decision_tick = now
        return DecisionOutcome(migrated=True, dest_zone_id=None)

    legal_type = phase3_stage2_choose_legal_typology(
        agent=agent,
        legal_options=legal_options,
        params_model=params_model,
        rng=rng,
    )

    agent.last_decision_tick = now
    return DecisionOutcome(
        migrated=False,
        dest_zone_id=current_zone.id,
        choose_illegal=False,
        chosen_legal_type=legal_type,
    )


def decision_tree_tick_optimized(
    agent: Agent,
    current_zone: Zone,
    neighbor_zones: list[Zone],
    cfg: Config,
    params_model: dict,
    now: int,
    rng: Optional[random.Random] = None,
) -> DecisionOutcome:
    if rng is None:
        rng = random

    ctx_box: Dict[str, Optional[Dict[str, Any]]] = {"ctx": None}

    def get_ctx() -> Dict[str, Any]:
        if ctx_box["ctx"] is None:
            ctx_box["ctx"] = build_phase3_context(agent, current_zone, cfg, params_model, now)
        return ctx_box["ctx"]

    vt = str(agent.vehicle_type)

    valid_neighbors: List[Zone] = []
    for nz in neighbor_zones:
        if _has_any_free_capacity_for_vehicle(nz, vt):
            valid_neighbors.append(nz)

    # Reusar prob_migrar solo si esa zona es debug
    q_migrate: Optional[float] = None
    if current_zone.id in DEBUG_ZONES:
        q_migrate = float(get_ctx()["prob_migrar"])

    if valid_neighbors:
        dest_zone, migrated = phase2_migration(
            agent=agent,
            neighbors=valid_neighbors,
            params_model=params_model,
            cfg=cfg,
            now_min=now,
            rng=rng,
            q_migrate=q_migrate,
        )
    else:
        migrated = False
        dest_zone = None

    if migrated and isinstance(dest_zone, Zone):
        agent.last_decision_tick = now
        return DecisionOutcome(migrated=True, dest_zone_id=dest_zone.id)

    cap_summary = get_capacity_summary(current_zone, vt)
    illegal_cap = cap_summary["illegal"]
    zer_cap = cap_summary["zer"]
    off_cap = cap_summary["offstreet"]
    legal_options_count = int(zer_cap > 0) + int(off_cap > 0)

    if illegal_cap == 0 and legal_options_count == 0:
        agent.last_decision_tick = now
        return DecisionOutcome(migrated=True, dest_zone_id=None)

    if illegal_cap == 0:
        if legal_options_count == 1:
            agent.last_decision_tick = now
            return DecisionOutcome(
                migrated=False,
                dest_zone_id=current_zone.id,
                choose_illegal=False,
                chosen_legal_type="zer" if zer_cap > 0 else "lote",
            )

        ctx = get_ctx()
        legal_options: List[LegalOption] = []
        for opt in ctx["legal_options"]:
            cls = _legal_type_to_class_key(opt.type)
            if get_free_capacity_fast(current_zone, cls, vt) > 0:
                legal_options.append(opt)

        if not legal_options:
            agent.last_decision_tick = now
            return DecisionOutcome(migrated=True, dest_zone_id=None)

        legal_type = phase3_stage2_choose_legal_typology(
            agent=agent,
            legal_options=legal_options,
            params_model=params_model,
            rng=rng,
        )
        agent.last_decision_tick = now
        return DecisionOutcome(
            migrated=False,
            dest_zone_id=current_zone.id,
            choose_illegal=False,
            chosen_legal_type=legal_type,
        )

    ctx = get_ctx()

    if vt not in ("Car", "Motorbike"):
        choose_illegal = False
    else:
        choose_illegal = phase3_stage1_legal_vs_illegal(
            agent=agent,
            best_legal_cost=float(ctx["best_legal_cost"]),
            illegal_cost=float(ctx["illegal_cost"]),
            control_prob=float(ctx["control_prob"]),
            fine=float(ctx["fine"]),
            usage_hours=float(ctx["usage_hours"]),
            params_model=params_model,
            rng=rng,
            p_illegal=float(ctx["p_illegal"]),  # reuso real
        )

    if choose_illegal:
        agent.last_decision_tick = now
        return DecisionOutcome(migrated=False, dest_zone_id=current_zone.id, choose_illegal=True)

    legal_options: List[LegalOption] = []
    for opt in ctx["legal_options"]:
        cls = _legal_type_to_class_key(opt.type)
        if get_free_capacity_fast(current_zone, cls, vt) > 0:
            legal_options.append(opt)

    if not legal_options:
        agent.last_decision_tick = now
        return DecisionOutcome(migrated=True, dest_zone_id=None)

    if len(legal_options) == 1:
        agent.last_decision_tick = now
        return DecisionOutcome(
            migrated=False,
            dest_zone_id=current_zone.id,
            choose_illegal=False,
            chosen_legal_type=legal_options[0].type,
        )

    legal_type = phase3_stage2_choose_legal_typology(
        agent=agent,
        legal_options=legal_options,
        params_model=params_model,
        rng=rng,
    )
    agent.last_decision_tick = now
    return DecisionOutcome(
        migrated=False,
        dest_zone_id=current_zone.id,
        choose_illegal=False,
        chosen_legal_type=legal_type,
    )


# --------------------------------------------------------------------------
# Compatibilidad: decision_in_t (wrapper)
# --------------------------------------------------------------------------
def decision_in_t(
    agent: Agent,
    zones: Dict[int, Zone],
    cfg: Config,
    now: int,
    rng: Optional[random.Random] = None,
) -> int:
    if rng is None:
        rng = random

    from policies.relocation import nearest_candidates

    current_zone = agent.current_zone
    if isinstance(current_zone, Zone):
        origin_zid = current_zone.id
    else:
        origin_zid = getattr(agent, "target_zone", None)

    if origin_zid is None or origin_zid not in zones:
        return 0

    neighbor_ids = nearest_candidates(cfg, origin_zid)
    neighbors: List[Zone] = [zones[zid] for zid in neighbor_ids if zid in zones]
    if not neighbors:
        return 0

    dest_zone, migrated = phase2_migration(
        agent=agent,
        neighbors=neighbors,
        params_model=PARAMS,
        cfg=cfg,
        now_min=now,
        rng=rng,
        q_migrate=None,
    )
    if not migrated:
        return 0
    return dest_zone.id