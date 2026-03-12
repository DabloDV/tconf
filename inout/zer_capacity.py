import csv
from collections import defaultdict
from typing import Dict

from config import Config, VEH_TYPES


def _read_zer_rows(path: str, cfg: Config) -> list[dict]:
    """
    Lee el CSV de capacidades ZER usando ';' o ',' como delimitador.
    """
    for delim in (";", ","):
        try:
            with open(path, "r", encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f, delimiter=delim)
                rows = [r for r in reader]
                if rows:
                    return rows
        except Exception:
            continue
    raise RuntimeError(f"No pude leer {path} con ';' ni ','")


def apply_zer_from_csv(cfg: Config) -> None:
    """
    Agrega las capacidades ZER por tipo de vehículo leyendo un CSV.

    Requiere (mismo patrón que OffStreet):
      - cfg.USE_ZER_FROM_CSV == True
      - cfg.ZER_CSV_PATH
      - cfg.ZER_CSV_ID_COL
      - cfg.ZER_COL_CAR, cfg.ZER_COL_MOTO, cfg.ZER_COL_TRUCK, cfg.ZER_COL_BUS
      - opcional: cfg.ZER_COL_BICYCLE
    """
    if not getattr(cfg, "USE_ZER_FROM_CSV", False):
        return
    if not getattr(cfg, "ZER_CSV_PATH", None):
        return

    rows = _read_zer_rows(cfg.ZER_CSV_PATH, cfg)
    id_col = cfg.ZER_CSV_ID_COL

    # Acumular capacidad por zona y tipo
    agg: Dict[int, Dict[str, int]] = defaultdict(lambda: {vt: 0 for vt in VEH_TYPES})

    col_car = cfg.ZER_COL_CAR
    col_moto = cfg.ZER_COL_MOTO
    col_truck = cfg.ZER_COL_TRUCK
    col_bus = cfg.ZER_COL_BUS
    col_bike = getattr(cfg, "ZER_COL_BICYCLE", None)

    def to_int(v):
        try:
            return int(float(v))
        except Exception:
            return 0

    for r in rows:
        if id_col not in r or r[id_col] in (None, ""):
            continue
        try:
            zid = int(float(r[id_col]))
        except Exception:
            continue

        agg[zid]["Car"]       += to_int(r.get(col_car, 0))
        agg[zid]["Motorbike"] += to_int(r.get(col_moto, 0))
        agg[zid]["Truck"]     += to_int(r.get(col_truck, 0))
        agg[zid]["Bus"]       += to_int(r.get(col_bus, 0))
        if col_bike:
            agg[zid]["Bicycle"] += to_int(r.get(col_bike, 0))

    # Asignar a cfg.capacity_by_class_type[zid]["ZER"][vt]
    for zid, caps in agg.items():
        zone_map = cfg.capacity_by_class_type.setdefault(zid, {})
        zer_map  = zone_map.setdefault("ZER", {})
        for vt in VEH_TYPES:
            zer_map[vt] = int(caps.get(vt, 0))

    # Rellenar zonas sin registro explícito con ceros seguros
    if hasattr(cfg, "NUM_ZONES"):
        for zid in range(cfg.NUM_ZONES):
            zone_map = cfg.capacity_by_class_type.setdefault(zid, {})
            zer_map  = zone_map.setdefault("ZER", {})
            for vt in VEH_TYPES:
                zer_map.setdefault(vt, 0)