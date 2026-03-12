
import csv
from collections import defaultdict
from typing import Dict
from config import Config, VEH_TYPES
from log.simple_logger import log_load, log_sim_zone

def _read_offstreet_rows(path: str, cfg: Config) -> list[dict]:
    for delim in (";", ","):  # delimitador de csv
        try:
            with open(path, "r", encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f, delimiter=delim)
                rows = [r for r in reader]
                if rows:
                    if getattr(cfg, "DEBUG_OFFSTREET_READ", False):
                        log_load(f"[DEBUG OFFSTREET] Leído {path} con delimitador '{delim}'", cfg)
                        log_load(f"[DEBUG OFFSTREET] Columnas detectadas: {reader.fieldnames}", cfg)
                    return rows
        except Exception as e:
            if getattr(cfg, "DEBUG_OFFSTREET_READ", False):
                log_load(f"[DEBUG OFFSTREET] Error leyendo con delimitador '{delim}': {e}", cfg)
            continue
    raise RuntimeError(f"No pude leer {path} con ';' ni ','")

def apply_offstreet_from_csv(cfg: Config) -> None: #agrega las capacidades de offstreet por tipo de vehiculo leyendo el csv
    #requisitos: Requiere: cfg.OFFSTREET_CSV_PATH y cfg.USE_OFFSTREET_FROM_CSV=True
    if not getattr(cfg, "USE_OFFSTREET_FROM_CSV", False):
        return
    if not cfg.OFFSTREET_CSV_PATH:
        return

    rows = _read_offstreet_rows(cfg.OFFSTREET_CSV_PATH, cfg)
    id_col = cfg.OFFSTREET_CSV_ID_COL
    #acumular por ID
    agg: Dict[int, Dict[str, int]] = defaultdict(lambda: {vt: 0 for vt in VEH_TYPES})
    #columnas mapeadas
    col_car = cfg.OFFSTREET_COL_CAR
    col_moto = cfg.OFFSTREET_COL_MOTO
    col_truck = cfg.OFFSTREET_COL_TRUCK
    col_bus = cfg.OFFSTREET_COL_BUS
    col_bike = getattr(cfg, "OFFSTREET_COL_BICYCLE", None)

    for r in rows:
        raw_id = r.get(id_col)

        if id_col not in r or r[id_col] in (None, ""):
            if getattr(cfg, "DEBUG_OFFSTREET_READ", False):
                log_load(f"[DEBUG OFFSTREET] Fila sin ID en columna '{id_col}': {r}", cfg)
            continue
        try:
            zid = int(float(r[id_col]))
        except Exception:
            if getattr(cfg, "DEBUG_OFFSTREET_READ", False):
                log_load(f"[DEBUG OFFSTREET] No pude parsear ID '{raw_id}' ({id_col}), fila descartada: {r}", cfg)
            continue
        #sumar por tipo
        def to_int(v): 
            try:
                return int(float(v))
            except Exception:
                return 0
            
        agg[zid]["Car"]       += to_int(r.get(col_car, 0))
        agg[zid]["Motorbike"] += to_int(r.get(col_moto, 0))
        agg[zid]["Truck"]     += to_int(r.get(col_truck, 0))
        agg[zid]["Bus"]       += to_int(r.get(col_bus, 0))
        if col_bike:
            agg[zid]["Bicycle"]  += to_int(r.get(col_bike, 0))
        
    #asignar a cfg.capacity_by_class_type[zid]["OffStreet"][vt]
    for zid, caps in agg.items():
        zone_map = cfg.capacity_by_class_type.setdefault(zid, {})
        off_map  = zone_map.setdefault("OffStreet", {})
        for vt in VEH_TYPES:
            # si el CSV no reporta ese tipo, lo deja como 0
            off_map[vt] = int(caps.get(vt, 0))

    if hasattr(cfg, "NUM_ZONES"): #seguro para evitar errores, que al menos tengan 0
        for zid in range(cfg.NUM_ZONES):
            zone_map = cfg.capacity_by_class_type.setdefault(zid, {})
            off_map  = zone_map.setdefault("OffStreet", {})
            for vt in VEH_TYPES:
                off_map.setdefault(vt, 0)

    if getattr(cfg, "DEBUG_OFFSTREET_READ", False):
        log_sim_zone("\n[DEBUG OFFSTREET] Capacidad OffStreet cargada desde CSV:", cfg)
        for zid in (944, 945, 946, 947):
            if zid in cfg.capacity_by_class_type and "OffStreet" in cfg.capacity_by_class_type[zid]:
                log_sim_zone(f"  Zona {zid}: {cfg.capacity_by_class_type[zid]['OffStreet']}", cfg)