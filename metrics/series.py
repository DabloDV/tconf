from typing import Dict, List
from config import Zone

def get_vehicle_types(zones: dict[int, Zone]) -> list[str]:
    s = set()
    for z in zones.values():
        for _, vt_map in z.capacity_by_class_type.items():
            s.update(vt_map.keys())
    return sorted(s)

def get_parking_classes(zones: dict[int, Zone]) -> list[str]:
    s = set()
    for z in zones.values():
        s.update(z.capacity_by_class_type.keys())
    return sorted(s)

def init_metrics_store(zones: dict[int, Zone], 
                       veh_types: list[str],
                       classes: list[str])-> dict[int, dict[str, list[int]]]:
    metrics: dict[int, dict[str, list[int]]] = {}
    for zid in zones:    
        m = {
                "occupied": [], "queue": [], "arrivals": [], "enters": [], "leaves": []
        }
            #por estado
        for t in veh_types:
            m[f"occ_{t}"] = [] #por tipo de vehiculo

        for c in classes:
            m[f"occCLS_{c}"] = [] #por clase de cupo
        metrics[zid] = m
    return metrics

def snapshot(
    now: int,
    zones: dict[int, Zone],
    metrics: dict[int, dict[str, list[int]]],
    arrivals_by_zone: dict[int, int],
    enters_by_zone: dict[int, int],
    leaves_by_zone: dict[int, int],
    veh_types: list[str],
    classes: list[str],
) -> None:
    
    for z in zones.values():
        m = metrics[z.id] #diccionario de metricas partiendo de la funcion anterior, se definira mas abajo
        m["occupied"].append(z.occupied)
        m["queue"].append(len(z.queue))
        m["arrivals"].append(arrivals_by_zone.get(z.id, 0)) #0 como default para evitar errores
        m["enters"].append(enters_by_zone.get(z.id, 0))
        m["leaves"].append(leaves_by_zone.get(z.id, 0))
        
        for t in veh_types:
            total_t = sum(z.occupied_by_class_type.get(c, {}).get(t, 0) for c in classes)
            m[f"occ_{t}"].append(total_t)
        
        for c in classes:
            total_c = sum(z.occupied_by_class_type.get(c, {}).values())
            m[f"occCLS_{c}"].append(total_c)

def aggregate_hour(zones: dict[int, Zone], metrics: dict[int, dict[str, list[int]]]) -> list[dict]: #resumen por zona en el lapso de 1hr
    summary = []
    for zid, z in zones.items():
        occ = metrics[zid]["occupied"]
        q = metrics[zid]["queue"]
        enters = sum(metrics[zid]["enters"]) #la suma de todos los que entraron
        leaves = sum(metrics[zid]["leaves"]) #la suma de todos los que salieron
        summary.append({
            "zone": zid,
            "capacity": z.capacity,
            "max_occ": max(occ) if occ else 0,
            "avg_occ": round(sum(occ) / len(occ), 2) if occ else 0,
            "full_ticks": sum(1 for x in occ if x >= z.capacity), #ticks en los que se cubrieron todos los cupos
            "max_queue": max(q) if q else 0,
            "avg_queue": round(sum(q) / len(occ), 2) if q else 0,
            "served": enters,
            "finished": leaves,
            "end_occ": occ[-1] if occ else 0,
            "end_queue": q[-1] if q else 0,
        })
    
    return sorted(summary, key= lambda r: r["zone"]) #para asegurar orden
