import random
from typing import Dict, List
from config import Zone, VEH_TYPES

def sample_vehicle_type_flat(z: Zone) -> str:
    pool = set()
    for cls, vt_map in z.capacity_by_class_type.items():
        for t, cap in vt_map.items():
            if cap > 0:
                pool.add(t)
    pool = list(pool)
    if not pool:
        pool = list(VEH_TYPES)
    return random.choice(pool)

def sample_parking_class(z: Zone) -> str: #clases de parqueadero con capacidad total
    pool = [cls for cls, vt_map in z.capacity_by_class_type.items() #recorre cls y vehiculos
            if sum(vt_map.values()) > 0] #si hay capacidad
    return random.choice(pool) if pool else "OffStreet" #de lo contrario, a offstreet por defecto


def build_arrival_schedule(demand_per_zone: Dict[int, int], ticks: int) -> Dict[int, List[int]]:
    #Reparte cuántos agentes llegarán en cada tick a la zona respectiva de forma aleatoria
    sched: dict[int, list[int]] = {} #creación del diccionario que contendrá los respectivos ticks y sus llegadas 
    all_ticks_indices = list(range(ticks)) #lista con índices para acceder a cada tick posible
    
    for zid, total in demand_per_zone.items():
        #se escoge el total de ticks con reemplazo que será distribuido para aleatoreidad
        chosen = random.choices(all_ticks_indices, k=total) #lista que contendrá la distribución (aleatoria) de las llegadas con base en el total (demanda). El "random" es para asignar cada valor a un tick aleatorio
        #sintaxis: "Escoger aleatoriamente índices de ticks de entre los elementos k (la demanda), y a cada uno se le contará una llegada después"
        v = [0] * ticks #lista que enumera el estado de todos los ticks, aquí está en su estado inicial: 0 llegadas en el tick 0.
        for idx in chosen:
            v[idx] +=1 #en la posición aleatoria definida en chosen, se va sumando 1 llegada en el índice marcado por "idx"
        sched[zid] = v #sintaxis: "en la zona de id zid, hay v cantidad de llegadas"

    return sched