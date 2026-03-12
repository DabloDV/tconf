from typing import Optional
from config import Config, Zone, Agent
from core.state import minutes_to_hhmm



def walking_distance(origin_zone: int, dest_zone: int, cfg: Config) -> float:
    """
    Distancia a pie origin -> dest.
    Usa la matriz OD que ya carga load_travel_cost_csv_or_cache.
    """
    #Intenta travel_cost
    od = getattr(cfg, "travel_cost", None)
    if od is not None:
        try:
            return od[origin_zone][dest_zone]
        except Exception:
            return 999999.0 #número alto para que marque 0

    #Por si se decide renombrar a dist_walk
    dist_walk = getattr(cfg, "dist_walk", None)
    if dist_walk is not None:
        try:
            return dist_walk[origin_zone][dest_zone]
        except Exception:
            return 999999.0

    #Si no hay nada definido, penalizar para marcar 0
    return 999999.0


def tariff_thousands(zone: Zone, parking_class: str) -> float:
    """
    Tarifa por clase en miles de pesos. Ej 5000 COP -> 5.0.
    Si no existe retorna 0.0.
    """
    try:
        tar = zone.tariff_by_class.get(parking_class, 0.0)
        return tar / 1000.0
    except Exception:
        return 0.0


def occupancy_pct(zone: Zone) -> float:
    """
    Retorna zona.occ_pct ya calculado
    """
    return getattr(zone, "occ_pct", 0.0)


#////////////////////

def _franja_hhmm_compact_from_now(now_min: int, cfg: Config) -> str:
    """
    Convierte now (minutos desde medianoche) a la franja HHMM (compacta) que usan los CSV.

    - minutes_to_hhmm(305) -> "05:05"
    - franja compacta -> "0505"

    Además redondea hacia abajo al tick (ej. cada 5 min) para coincidir con el CSV.
    """
    tick_min = int(getattr(cfg, "TICK_MIN", 5) or 5)
    tick_min = max(1, tick_min)

    aligned = (int(now_min) // tick_min) * tick_min

    hhmm = minutes_to_hhmm(aligned)      # "HH:MM"
    return hhmm.replace(":", "")         # "HHMM"


def _resolve_franja(desired_key: str, franjas_map: dict[str, float]) -> Optional[str]:
    """
    Busca franja exacta. Si no existe, elige la franja <= deseada más cercana.
    Si no hay ninguna <=, usa la menor disponible.
    """
    if not franjas_map:
        return None

    if desired_key in franjas_map:
        return desired_key

    keys_int = []
    for k in franjas_map.keys():
        try:
            keys_int.append(int(k))
        except Exception:
            continue

    if not keys_int:
        return None

    desired_int = int(desired_key)
    leq = [k for k in keys_int if k <= desired_int]
    chosen_int = max(leq) if leq else min(keys_int)
    return str(chosen_int).zfill(4)


def parking_time_minutes_for_agent(
    now: int,
    z: Zone,
    a: Agent,
    cfg: Config,
) -> int:
    """
    Obtiene el tiempo de parqueo (minutos) para (zona, tipología, vehiculo, franja HHMM).

    Estructura del loader:
      cfg.tiempos_parqueo[zid][tipologia][tipo_vehiculo][franja] = tiempo

    - tipologia: "ZER" / "OffStreet" / "Unregulated" (se usa a.parking_class)
    - tipo_vehiculo: "Car" / "Motorbike" / ...
    - franja: "HHMM" (p.ej. "0505")
    """
    default_stay = int(getattr(cfg, "STAY_TIME_DEFAULT", 60) or 60)
    default_stay = max(1, default_stay)

    if not bool(getattr(cfg, "USE_REAL_PARKING_TIMES", False)):
        return default_stay

    tiempos = getattr(cfg, "tiempos_parqueo", None)
    if not isinstance(tiempos, dict) or not tiempos:
        return default_stay

    zid = int(getattr(z, "id", -1))
    tipologia = str(getattr(a, "parking_class", ""))  # "ZER"/"OffStreet"/"Unregulated"
    vt = str(getattr(a, "vehicle_type", ""))

    z_map = tiempos.get(zid)
    if not isinstance(z_map, dict):
        return default_stay

    t_map = z_map.get(tipologia)
    if not isinstance(t_map, dict):
        return default_stay

    vt_map = t_map.get(vt)
    if not isinstance(vt_map, dict) or not vt_map:
        return default_stay

    desired = _franja_hhmm_compact_from_now(int(now), cfg)  # "HHMM"
    key = _resolve_franja(desired, vt_map)
    if key is None:
        return default_stay

    try:
        stay = int(round(float(vt_map.get(key, default_stay))))
    except Exception:
        stay = default_stay

    return stay if stay >= 1 else default_stay