from collections import deque
from config import Config, Zone, VEH_TYPES, PARKING_CLASSES

def build_zones(cfg: Config) -> dict[int, Zone]:
    zones: dict[int, Zone] = {}
    #Recolectar IDs de zona
    if cfg.USE_REAL_CAPACITIES or cfg.USE_REAL_TARIFFS or cfg.USE_REAL_ENFORCEMENT or cfg.USE_REAL_PARKING_TIMES or cfg.USE_REAL_DEMAND_WITH_CLUSTERS:
        # Modo datos reales: construir solo zonas que aparecen en archivos de datos reales
        zone_ids = set()
        # Zonas con capacidades
        if cfg.capacity_by_class_type:
            zone_ids.update(cfg.capacity_by_class_type.keys())
        # Zonas con tarifas
        if cfg.tarifas_by_tipologia:
            zone_ids.update(cfg.tarifas_by_tipologia.keys())
        if cfg.tarifas_agregadas:
            zone_ids.update(cfg.tarifas_agregadas.keys())
        # Zonas con controles
        if cfg.controles_multa:
            zone_ids.update(cfg.controles_multa.keys())
        # Zonas con tiempos
        if cfg.tiempos_parqueo:
            zone_ids.update(cfg.tiempos_parqueo.keys())
        # Zonas con demanda
        if cfg.demanda_by_zone_tick_cluster:
            zone_ids.update(cfg.demanda_by_zone_tick_cluster.keys())
        # Zonas con equivalentes no regulados
        if cfg.unregulated_equivalents:
            zone_ids.update(cfg.unregulated_equivalents.keys())
        # Agregar zonas de la matriz OD que sean destinos válidos (solo si están en zone_ids)
        for o, dests in cfg.travel_cost.items():
            if o in zone_ids:
                zone_ids.update(d for d in dests.keys() if d in zone_ids)
    else:
        # Modo tradicional: construir todas las zonas de la matriz OD
        zone_ids = set(cfg.capacity.keys()) | set(cfg.capacity_by_class_type.keys()) | set(cfg.travel_cost.keys())
        for o, dests in cfg.travel_cost.items():
            zone_ids.add(o)
            zone_ids.update(dests.keys())
    
    #crear zona 
    for zid in sorted(zone_ids):
        z = Zone(
        id=zid,
        capacity_by_class_type={
            cls: dict(cap_by_vt)
            for cls, cap_by_vt in cfg.capacity_by_class_type.get(zid, {}).items()
        },
    )
        
        # ===== NUEVO: Inyectar datos reales si están disponibles =====
        
        # Inyectar tarifas por tipología
        if cfg.tarifas_by_tipologia and zid in cfg.tarifas_by_tipologia:
            z.tarifas_by_tipologia = cfg.tarifas_by_tipologia[zid]
        
        # Inyectar tarifa agregada (o usar global como fallback)
        if cfg.tarifas_agregadas and zid in cfg.tarifas_agregadas:
            z.tarifa_agregada = cfg.tarifas_agregadas[zid]
        elif cfg.tarifas_globales_agregadas:
            # Fallback: usar tarifas globales agregadas (hacer copia profunda)
            z.tarifa_agregada = {
                tipo_veh: dict(franjas)
                for tipo_veh, franjas in cfg.tarifas_globales_agregadas.items()
            }
        
        # Inyectar controles de multa
        if cfg.controles_multa and zid in cfg.controles_multa:
            z.controles_multa = cfg.controles_multa[zid]
        
        # Inyectar tiempos de parqueo
        if cfg.tiempos_parqueo and zid in cfg.tiempos_parqueo:
            z.tiempos_parqueo = cfg.tiempos_parqueo[zid]
        
        # Resto del código existente (colas, ocupación, etc.)
        z.queues_by_group = {}
        for cls, vt_map in z.capacity_by_class_type.items():
            for vt in vt_map.keys():
                z.queues_by_group[(cls, vt)] = deque()
    #asegurar estructura de ocupacion clase/tipo empezando en 0
        z.occupied_by_class_type = {cls: {vt: 0 for vt in VEH_TYPES} for cls in PARKING_CLASSES}
        zones[zid] = z
    return zones

def build_tick_list(cfg: Config) -> list[int]: #genera timestamps para cada tick
    tick = cfg.TICK_MIN
    start = getattr(cfg, "START_TIME_HHMM", None) 
    end = getattr(cfg, "END_TIME_MIN_HHMM", None)
    
    if isinstance(start, str) and isinstance(end, str):
        start_min = hhmm_to_minutes(start)
        end_min = hhmm_to_minutes(end)
        return list(range(start_min, end_min, tick)) if end_min > start_min else [] #primero: usar Strings HH:MM o HHMM.
    start_min = getattr(cfg, "START_TIME_MIN", None)
    end_min = getattr(cfg, "END_TIME_MIN", None)
    if isinstance(start_min, int) and isinstance(end_min, int) and end_min > start_min:
        return list(range(start_min, end_min, tick)) #si no, usar ints START/END
    return list(range(0,cfg.SIM_DURATION_MIN, tick)) #si no, cae a SIM_DURATION_MIN
    
def minutes_to_hhmm(m: int) -> str:
    #minutos desde media noche a HH:MM
    h = (m//60) % 24
    mm = m % 60
    return f"{h:02d}:{mm:02d}"

def hhmm_to_minutes(s: str) -> str:
    s = s.strip()
    #HH:MM o HHMM a minutos desde medianoche
    if ":" in s:
        h, m = s.split(":")
    else:
        #0500 -> 05, 00
        s = s.zfill(4)
        h, m = s[:2], s[2:]
    return int(h)*60 + int(m)

def compute_mean_tariff_by_class(zones: dict[int, Zone]) -> dict[str, float]:
    total_weight_by_class: dict[str, float] = {}
    total_cap_by_class: dict[str, int] = {}

    for z in zones.values():

        if not hasattr(z, "tariff_by_class"):  #Si no hay tarifa, seguir
            continue

        for parking_class, tariff in z.tariff_by_class.items():
            cap_cls = 0 #setear 0

            if hasattr(z, "capacity_by_class_type"): #Si hay datos por capacidad x clase
                for (cls2, _veh_type), cap in z.capacity_by_class_type.items(): #por cada tipo de veh y su capacidad en lista
                    if cls2 == parking_class: 
                        cap_cls += cap #Sumar a la capacidad

            if cap_cls <= 0: #si no hay, seguir
                continue

            total_weight_by_class[parking_class] = (
                total_weight_by_class.get(parking_class, 0.0) + tariff * cap_cls
            )
            total_cap_by_class[parking_class] = (
                total_cap_by_class.get(parking_class, 0) + cap_cls
            )

    mean_by_class: dict[str, float] = {} #inicializa diccionario de medias x clase
    for parking_class, weight in total_weight_by_class.items():
        cap = total_cap_by_class.get(parking_class, 0)
        mean_by_class[parking_class] = (weight / cap) if cap > 0 else 0.0 #se tiene en cuenta el peso para no generar desigualdad

    return mean_by_class #se devuelve la media x clase