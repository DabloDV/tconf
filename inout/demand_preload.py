from typing import Dict, Iterable, Mapping, Tuple, Optional, Union

import json

VEH_TYPES = ("Car", "Motorbike", "Truck", "Bus")

def _normalize_pairs(
    demand_pairs: Iterable[Tuple[int, Mapping[str, int]]]
) -> Dict[int, Dict[str, int]]:
    out: Dict[int, Dict[str, int]] = {}
    for minute, payload in demand_pairs:
        if not isinstance(minute, int):
            continue
        safe: Dict[str, int] = {}
        for vt in VEH_TYPES:
            v = payload.get(vt, 0)
            try:
                v = int(v)
            except Exception:
                v = 0
            if v < 0:
                v = 0
            safe[vt] = v
        out[minute] = safe
    return out

def _normalize_dict(
    demand_map: Mapping[int, Mapping[str, int]]
) -> Dict[int, Dict[str, int]]:
    return _normalize_pairs(demand_map.items())

def _normalize_per_zone(
    per_zone: Mapping[int, Mapping[int, Mapping[str, int]]]
) -> Dict[int, Dict[int, Dict[str, int]]]:
    out: Dict[int, Dict[int, Dict[str, int]]] = {}
    for zid, mm in per_zone.items():
        try:
            zid_i = int(zid)
        except Exception:
            continue
        out[zid_i] = _normalize_dict(mm)
    return out

def preload_demand_all_zones(
    cfg,
    demand,
    demanda_clusters: Optional[Dict[int, Dict[int, Dict[str, Dict[str, int]]]]] = None
) -> Union[Dict[int, Dict[str, int]], Dict[int, Dict[int, Dict[str, int]]]]:
    """
    Versión adaptada que:
    1. Procesa demanda tradicional (demand)
    2. Preserva demanda con clusters si se proporciona (demanda_clusters)
    """
    # Si hay demanda con clusters, guardarla en cfg
    if demanda_clusters is not None:
        setattr(cfg, "demanda_by_zone_tick_cluster", demanda_clusters)
        # También crear versión agregada para compatibilidad
        demanda_agregada = {}
        for zid, minutos_dict in demanda_clusters.items():
            demanda_agregada[zid] = {}
            for minuto, tipos_dict in minutos_dict.items():
                demanda_agregada[zid][minuto] = {}
                for tipo_veh, clusters_dict in tipos_dict.items():
                    demanda_agregada[zid][minuto][tipo_veh] = sum(clusters_dict.values())
        
        # Usar demanda_agregada como 'demand' para el procesamiento tradicional
        demand = demanda_agregada
    
    demand_map_global: Optional[Dict[int, Dict[str, int]]] = None
    demand_map_per_zone: Optional[Dict[int, Dict[int, Dict[str, int]]]] = None

    if hasattr(demand, "items"):
        try:
            first_v = next(iter(demand.values()))
        except StopIteration:
            first_v = None

        from collections.abc import Mapping as _Mapping
        if isinstance(first_v, _Mapping):
            if first_v and all(k in VEH_TYPES for k in first_v.keys()):
                demand_map_global = _normalize_dict(demand)  #{minute->{tipo}}
            else:
                demand_map_per_zone = _normalize_per_zone(demand)  #{zid->{minute->{tipo}}}
        else:
            demand_map_global = _normalize_pairs(demand.items())  #type: ignore
    else:
        demand_map_global = _normalize_pairs(demand)  #type: ignore

    num_zones = int(getattr(cfg, "NUM_ZONES", 0) or 0)

    if demand_map_per_zone is not None:
        #Si no se sabe NUM_ZONES (==0), conservamos tal cual lo que vino en .CSV
        if num_zones > 0:
            per_zone: Dict[int, Dict[int, Dict[str, int]]] = {
                zid: demand_map_per_zone.get(zid, {}) for zid in range(num_zones)
            }
        else:
            per_zone = dict(demand_map_per_zone)

        setattr(cfg, "demand_by_zone_tick", per_zone)

        if hasattr(cfg, "zones") and cfg.zones is not None:
            try:
                iterator = cfg.zones.items()
            except AttributeError:
                iterator = enumerate(cfg.zones)
            for zid, zone in iterator:
                try:
                    setattr(zone, "demand_by_tick", per_zone.get(int(zid), {}))
                except Exception:
                    pass
        return per_zone

    #Global -> replicar
    demand_map = demand_map_global or {}
    setattr(cfg, "precalc_demand_by_tick", demand_map)

    if num_zones > 0:
        per_zone2: Dict[int, Dict[int, Dict[str, int]]] = {zid: demand_map for zid in range(num_zones)}
    else:
        #si no sabemos cuántas zonas hay, guarda solo el mapa global
        per_zone2 = {}

    setattr(cfg, "demand_by_zone_tick", per_zone2)

    if hasattr(cfg, "zones") and cfg.zones is not None:
        try:
            iterator = cfg.zones.items()
        except AttributeError:
            iterator = enumerate(cfg.zones)
        for zid, zone in iterator:
            try:
                setattr(zone, "demand_by_tick", demand_map)
            except Exception:
                pass

    return demand_map


def load_params_model(j_path=str) -> dict:
    """
    Carga el archivo parametros_modelo.json y lo devuelve como diccionario anidado.
    
    Estructura general del JSON:
    - Claves de primer nivel: tipo de vehículo
      * "Auto"
      * "Moto"
    - Cada tipo de vehículo contiene:
      * "WTP_k": dict con WTP por cluster (CLUSTER_0, ..., CLUSTER_3).
      * "a_0", "a_1", "a_2": coeficientes de la ec. (3) (salida del hexágono).
      * "alpha": sensibilidad a la distancia en la ec. (5).
      * "beta": dict con coeficientes de tarifa por cluster (ec. (5)).
      * "gamma": sensibilidad a la ocupación en la ec. (5).
      * "theta_0", "theta_1", "theta_2": dicts por cluster para la Fase 3 
        (Etapa 1 y 2 del modelo M3 – dos etapas).
      * "tau_zer", "tau_lote": ajustes/penalizaciones por tipología legal.
      * "beta_tar", "beta_occ": sensibilidades a tarifa y ocupación dentro
        del menú de alternativas legales (Fase 3: Etapa 2)
    """
    with open(j_path, 'r', encoding='utf-8') as profile_file:
            # json.load() lee el archivo y lo convierte a un objeto Python
            profile_data = json.load(profile_file)
            return profile_data
    
PARAMS = load_params_model(f"src/parametros_modelo.json")