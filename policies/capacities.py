from typing import Dict
from math import floor
from config import (Config, VEH_EQUIV_LENGTH_M, VEH_OCCUPANCY_FACTOR,
                    EQUIV_CLASSES, VEH_TYPES)

def compute_equiv_capacity_for_class(base_m: float, #esta función convierte metros lineales de base_m en cupos por tipo de vehículo
                                     lengths: Dict[str, float],
                                     factors: Dict[str, float]) -> Dict[str, int]:

    caps: Dict[str, int] = {}
    if base_m is None or base_m <= 0:
        return {vt: 0 for vt in VEH_TYPES}
    for vt in VEH_TYPES:
        L = float(lengths.get(vt, 0.0))
        f = float(factors.get(vt, 0.0))
        if L <= 0.0 or f <= 0.0:
            caps[vt] = 0
        else:
            caps[vt] = int(floor((base_m * f) / L)) #
    return caps

def apply_equivalent_vehicle_rule(cfg: Config) -> None: #Aplica la lógica de veh. equivalentes a clases en equiv_classes
# El resultado se escribe de vuelta en cfg.capacity_by_class_type[zid][cls][vt].
    if not getattr(cfg, "equiv_base_per_class", None):
        return  #si no hay datos de metros no se hace nada
    for zid, per_class in cfg.equiv_base_per_class.items():
        if zid not in cfg.capacity_by_class_type:
            continue
        for cls, base_m in per_class.items():
            if cls not in EQUIV_CLASSES:
                continue  #OffStreet: no aplicar
            caps = compute_equiv_capacity_for_class(base_m, VEH_EQUIV_LENGTH_M, VEH_OCCUPANCY_FACTOR)
            #si no existe el mapa para la clase, crearlo
            cur = cfg.capacity_by_class_type[zid].setdefault(cls, {})
            #sobreescribir solo esta clase con los caps equivalentes
            for vt in VEH_TYPES:
                cur[vt] = caps.get(vt, 0)