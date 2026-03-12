from typing import Dict, List, Union

def build_arrival_schedule_from_vtype(
    demand_vtype_schedule: Union[Dict[int, List[Dict[str, int]]], Dict[int, Dict[int, Dict[str, int]]]],
    tick_list: List[int]
) -> Dict[int, List[int]]:
    """
    Produce el schedule total.
    Soporta dos estructuras:
    - Densa: Dict[int, List[Dict[str, int]]] (legacy)
    - Sparse: Dict[int, Dict[int, Dict[str, int]]] (nueva, solo datos reales)
    """
    out: Dict[int, List[int]] = {}
    
    for zid, schedule_data in demand_vtype_schedule.items():
        if isinstance(schedule_data, list):
            # Estructura densa (legacy): List[Dict[str, int]]
            out[zid] = [sum(d.values()) for d in schedule_data]
        elif isinstance(schedule_data, dict):
            # Estructura sparse: Dict[int, Dict[str, int]]
            # Crear lista con ceros para todos los ticks
            totals = [0] * len(tick_list)
            for tick_idx, tick_min in enumerate(tick_list):
                if tick_min in schedule_data:
                    totals[tick_idx] = sum(schedule_data[tick_min].values())
            out[zid] = totals
    
    return out