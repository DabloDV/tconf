from dataclasses import dataclass, field
from collections import deque, defaultdict
from typing import Optional, List
import csv, random

INTRA_RECLASS_PROB = 0.20 #probabilidad de cambiar de Parking class en la misma zona
RECLASS_MAX_ATTEMPTS = 1 #Máximo de intentos de reclasificación
TRAVEL_RANGE_DEFAULT = (2,7) #rango de minutos para llegar a zona adyacente



VEH_TYPES = ("Motorbike", "Car", "Bus", "Truck", "Bicycle")
PARKING_CLASSES = ("ZER", "OffStreet", "Unregulated") #tipos de cupo

RELOCATE_PROB = 0.20 #Probabilidad de cambiar de zona al llegar
QUEUE_RELOCATE_PROB = 0.20 #Por escalabilidad, en caso de que se piense en una probabilidad menor en cola a futuro
NUM_ZONES = 1227 #Cambiable

VEH_EQUIV_LENGTH_M: dict[str, float] = {
    "Car": 4.5, "Motorbike": 2.0, "Truck": 10.0, "Bus": 12.0
}
VEH_OCCUPANCY_FACTOR: dict[str, float] = {
    "Car": 0.30, "Motorbike": 0.50, "Truck": 0.25, "Bus": 0.20
}
EQUIV_CLASSES = ("ZER", "Unregulated")  #clases donde aplica la regla

profile_params: Optional[dict[str, float]] = None #Diccionario de parámetros del clúster

def load_travel_cost_csv(path: str) -> dict[int, dict[int, float]]:

    od: dict[int, dict[int, float]] = {}
    with open(path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter=",")
        for row in reader:
            o = int(row["origin_id"])
            d = int(row["destination_id"])
            c = float(row["total_cost"])
            od.setdefault(o, {})[d] = c
    return od
@dataclass
class Config:
    
    SIM_DURATION_MIN: int #duración total de la simulación
    TICK_MIN: int #lapso entre ticks
    STAY_TIME_DEFAULT: int  #tiempo de permanencia por defecto por agente

    capacity: dict[int, int] #capacidad por hexágono == cupos totales. El primer int representará el id del hexágono en cuestión.
    demand_per_zone: dict[int, int] #demanda por zona en número de vehículos

    dist_walk: dict[int, int] #distancia caminando
    dist_drive: dict[int, int] #distancia conduciendo

    capacity_by_class_type: dict[int, dict[str, dict[str, int]]] #Recibirá tipo de cupo

    travel_range_per_zone: dict[int, tuple[int, int]]
    travel_cost: dict[int, dict[int, float]]  # Matriz OD para distancias caminando (Pie.csv)
    travel_cost_drive: dict[int, dict[int, float]] = field(default_factory=dict)  # Matriz OD para distancias en vehículo (Carro.csv)

    RELOCATION: bool = False #se permite cambio de zona? mapeado para escalabilidad
    LEAVE: bool = False #se permite irse tras espera larga? mapeado para escalabilidad
    MAX_WAIT_MIN: Optional[int] = None #límite de espera para abandonar. Mapeado para escalabilidad
    AVG_TRAVEL_SPEED_KMH = 18.0
    ARRIVAL_MODE: str = "deterministic" #configuración de la simulación. Mapeado para escalabilidad
    RELOCATION_METHOD: str = "weighted"   #entre "nearest" y "weighted"
    ALPHA_OCC: float = 1.0               #peso p_unoc (ocupación)
    BETA_DIST: float = 1.0               #peso p_dist (distancia)
    GAMMA_PRICE: float = 1.0             #peso p_price (precio)
    MAX_DIST: float = 3000.0             #metros hasta que p_dist llegue a 0
    PRICE_SENSITIVITY_SCALE: float = 500.0  #escala logística p_price (en unidades de tarifa)
    NEAREST_CANDIDATES_K: int = 8      #num de vecinos evaluados en método weighted
    nearest_candidates_map: dict[int, list[int]] = field(default_factory=dict)
    DEBUG_ZONES: List[int] = field(default_factory=list)  ##Zonas de prueba para debug
    DEBUG_MAX_TICK_IDX: int = 288  # Límite de tick_idx para logs de debug (por defecto cubre 24h con TICK=5min)
    DEBUG_TIMERS: bool = True  # Imprime tiempos por fase cuando sea TRUE
    DEBUG_OFFSTREET_READ: bool = True #Debug de lectura de Offstreet
    EXPORT_EVENTS_ONLY: bool = True #Exporta eventos crudos cuando sea TRUE
    SMDLV_COP: float = 1750905.0 #salario mínimo. Por setear. Este corresponde a 2026
    
    # Control de logging por categoría (ACTIVADAS PARA PRUEBAS COMPLETAS)
    # Sistema híbrido: categorías por dominio funcional
    DEBUG_INIT: bool = True        # [INIT] Inicialización y configuración del sistema
    DEBUG_LOAD: bool = True         # [LOAD] Carga de archivos CSV/JSON
    DEBUG_PROCESS: bool = False     # [PROCESS] Procesamiento y transformación de datos
    DEBUG_VALIDATE: bool = True    # [VALIDATE] Validaciones y verificaciones
    DEBUG_SIM_AGENT: bool = False   # [SIM.AGENT] Eventos de agentes (migraciones, parqueos, colas)
    DEBUG_SIM_ZONE: bool = True   # [SIM.ZONE] Estado y cambios de zonas
    DEBUG_SIM_TICK: bool = True    # [SIM.TICK] Eventos por tick
    DEBUG_PERF: bool = True        # [PERF] Performance (timers, métricas)
    
    # Opciones de logging
    LOG_TO_FILE: bool = False     # Escribir logs a archivo
    LOG_FILE: str = "logs/simulation.log"  # Ruta del archivo de log
    equiv_base_per_class: dict[int, dict[str, float]] = field(default_factory=dict)

    USE_OFFSTREET_FROM_CSV: bool = False          # True => carga OffStreet por zona desde CSV
    OFFSTREET_CSV_PATH: Optional[str] = None      # ruta al CSV de capacidades (del Ing.)
    FILL_NON_OFFSTREET_RANDOM: bool = True        # placeholder: deja ZER/Unregulated como están (o aleatorio)

    #Mapeo de columnas del CSV para Offstreet
    OFFSTREET_CSV_ID_COL: str = "ID"
    OFFSTREET_COL_CAR: str = "Capacidad para autos / camionetas"
    OFFSTREET_COL_MOTO: str = "Capacidad para motos"
    OFFSTREET_COL_TRUCK: str = "Capacidad para camiones"
    OFFSTREET_COL_BUS: str = "Capacidad para buses"
    OFFSTREET_COL_BICYCLE: str = "Capacidad para bicicletas"

    #Mapeo de columnas del CSV para ZER
    
    USE_ZER_FROM_CSV: bool = False
    ZER_CSV_PATH: Optional[str] = None
    ZER_CSV_ID_COL: str = "ID"
    ZER_COL_CAR: str = "Capacidad para autos / camionetas"
    ZER_COL_MOTO: str = "Capacidad para motos"
    ZER_COL_TRUCK: str = "Capacidad para camiones"
    ZER_COL_BUS: str = "Capacidad para buses"
    ZER_COL_BICYCLE: str = "Capacidad para bicicletas"

    USE_NUMBA_ACCEL: bool = True #Switch de Numba

    START_TIME_MIN: int = 0*60 #5:00 
    END_TIME_MIN: int = 24*60 #21:00

    USE_EXTERNAL_DEMAND: bool = False
    DEMAND_CSV_PATH: Optional[str] = None
    DEMAND_CACHE_PATH: Optional[str] = None

    DEMAND_START_TIME: Optional[str] = None  #HH:MM:SS
    DEMAND_END_TIME: Optional[str] = None    #HH:MM:SS
    DEMAND_TICK_MIN: Optional[int] = None    #tamaño de tick (min)
    demand_vtype_schedule: Optional[dict[int, list[dict[str,int]]]] = None

    USE_DECISION_TREE_V2: bool = False #Switch on/off del modelo V2
    USE_OPTIMIZED_DECISION_TREE: bool = False  # Switch para usar árbol optimizado (Alternativa 4)
    USE_ALTERNATIVE_4_ARRIVAL: bool = True  # Switch para implementar Alternativa 4 en llegadas (sin clase preferida inicial)

    # ===== NUEVOS CAMPOS PARA DATOS REALES =====
    
    # Oferta de capacidades (ya existe capacity_by_class_type, pero agregamos flags)
    USE_REAL_CAPACITIES: bool = False  # Switch para usar datos reales
    REAL_CAPACITIES_PATH: Optional[str] = None  # Ruta a oferta_zer_lote.csv
    REAL_UNREGULATED_PATH: Optional[str] = None  # Ruta a oferta_via_nr.csv
    
    # Tarifas
    USE_REAL_TARIFFS: bool = False
    REAL_TARIFFS_TIPOLOGIAS_PATH: Optional[str] = None  # oferta_tarifas_hexagonos_tipologias.csv
    REAL_TARIFFS_HEXAGONOS_PATH: Optional[str] = None  # oferta_tarifas_hexagonos.csv
    
    # Controles de multas
    USE_REAL_ENFORCEMENT: bool = False
    REAL_ENFORCEMENT_PATH: Optional[str] = None  # palanca_controles.csv
    
    # Tiempos de parqueo
    USE_REAL_PARKING_TIMES: bool = False
    REAL_PARKING_TIMES_PATH: Optional[str] = None  # tiempos_parqueo.csv
    
    # Demanda con perfiles conductuales
    USE_REAL_DEMAND_WITH_CLUSTERS: bool = False
    REAL_DEMAND_CLUSTERS_PATH: Optional[str] = None  # demanda_llegadas_con_perfil_conductual.csv
    
    # Estructuras de datos en memoria (se cargan después de leer CSVs)
    tarifas_by_tipologia: dict[int, dict[str, dict[str, dict[str, float]]]] = field(default_factory=dict)
    tarifas_agregadas: dict[int, dict[str, dict[str, float]]] = field(default_factory=dict)
    controles_multa: dict[int, dict[str, dict[str, dict[str, float]]]] = field(default_factory=dict)
    tiempos_parqueo: dict[int, dict[str, dict[str, dict[str, float]]]] = field(default_factory=dict)
    demanda_by_zone_tick_cluster: dict[int, dict[int, dict[str, dict[str, int]]]] = field(default_factory=dict)
    unregulated_equivalents: dict[int, float] = field(default_factory=dict)
    
    # Tarifas globales agregadas (promedio ponderado para usar como fallback)
    # Estructura: {tipo_vehiculo: {franja: tarifa}}
    tarifas_globales_agregadas: dict[str, dict[str, float]] = field(default_factory=dict)
    
    # Semilla para reproducibilidad
    RANDOM_SEED: Optional[int] = 42  # Si es None, no se establece semilla (comportamiento aleatorio)


@dataclass

class Zone:
    id: int

    # Distancias
    dist_walk: float = 0.0  # distancia caminando
    dist_drive: float = 0.0  # distancia conduciendo

    # Capacidades y ocupación por clase y tipo
    capacity_by_class_type: dict[str, dict[str, int]] = field(default_factory=dict)
    occupied_by_class_type: dict[str, dict[str, int]] = field(default_factory=dict)

    # Colas
    queue: deque[int] = field(default_factory=deque)  # cola FIFO legacy
    queues_by_group: dict[tuple[str, str], deque[int]] = field(default_factory=dict)

    # Estado agregado
    occupied_percentage: float = 0.0
    occ_pct: float = 0.0
    mean_tariff_by_class: Optional[dict[str, float]] = None

    # Tarifa promedio por clase
    tariff_by_class: dict[str, Optional[float]] = field(default_factory=dict)

    # Caché para p_unoc (cupos x (class, type))
    _p_unoc_cache: dict[tuple[str, str], float] = field(default_factory=dict, repr=False)

    # ===== NUEVOS CAMPOS PARA DATOS REALES =====
    
    # Tarifas por tipología y tipo de vehículo (indexadas por franja)
    # Estructura: {tipologia: {tipo_vehiculo: {franja: tarifa}}}
    tarifas_by_tipologia: dict[str, dict[str, dict[str, float]]] = field(default_factory=dict)
    
    # Tarifa agregada (solo ZER + OffStreet)
    # Estructura: {tipo_vehiculo: {franja: tarifa}}
    tarifa_agregada: dict[str, dict[str, float]] = field(default_factory=dict)
    
    # Controles de multa
    # Estructura: {tipo_vehiculo: {franja: {"prob_multa": float, "valor_multa": float}}}
    controles_multa: dict[str, dict[str, dict[str, float]]] = field(default_factory=dict)
    
    # Tiempos de parqueo por tipología
    # Estructura: {tipologia: {tipo_vehiculo: {franja: tiempo_minutos}}}
    tiempos_parqueo: dict[str, dict[str, dict[str, float]]] = field(default_factory=dict)

    # ---------- Propiedades derivadas ----------

    @property
    def occupied(self) -> int:
        """Suma total de ocupación."""
        return sum(
            sum(vts.values())
            for vts in self.occupied_by_class_type.values()
        )

    @property
    def capacity(self) -> int:
        """Suma total de capacidad."""
        return sum(
            sum(vts.values())
            for vts in self.capacity_by_class_type.values()
        )

    # ---------- Métodos auxiliares ----------

    def _invalidate_p_unoc(self, parking_class: str, vehicle_type: str) -> None:
        """Invalida el caché de p_unoc para (clase, tipo)."""
        self._p_unoc_cache.pop((parking_class, vehicle_type), None)

    def p_unoc_for(self, parking_class: str, vehicle_type: str) -> float:
        """
        Fracción libre para (clase, tipo): p_unoc = free_spots / capacidad.
        """
        key = (parking_class, vehicle_type)
        cached = self._p_unoc_cache.get(key)
        if cached is not None:
            return cached

        cap_cls = self.capacity_by_class_type.get(parking_class, {})
        occ_cls = self.occupied_by_class_type.get(parking_class, {})

        cap = float(cap_cls.get(vehicle_type, 0))
        if cap <= 0.0:
            val = 0.0
        else:
            occ = float(occ_cls.get(vehicle_type, 0))
            free_spots = max(cap - occ, 0.0)
            val = free_spots / cap

        self._p_unoc_cache[key] = val
        return val


@dataclass

class Agent:
    id :  int 
    target_zone: int #hexágono objetivo de estacionamiento
    arrival_time: int #hora de aparición en la simulación
    stay_time: int #cuánto se queda estacionado
    vehicle_type: str
    
    parking_class: str #preferencia en tipo de cupo (clase)
    state: str = "searching" #estado actual del agente en el simulador
    # Estados posibles:
    #   - "searching": Buscando parqueo (recién llegado o después de reclasificación)
    #   - "waiting": En cola esperando cupo disponible
    #   - "parked": Estacionado exitosamente en un cupo
    #   - "moving": En tránsito hacia otra zona (relocalización desde cola, Fase 2)
    #   - "migrating": En tránsito por migración inmediata (sin capacidad en zona de llegada)
    #   - "exiting": Marcado para salir del sistema (sin vecinos válidos con capacidad)
    #   - "done": Salió del sistema (completó su estancia o fue removido)

    enter_time: Optional[int] = None #minuto en que ocupó cupo
    leave_time: Optional[int] = None #Minuto en que salió del parqueadero

    reloc_hops: int = 0 #límite de reubicaciones por simulación
    reclass_attempts: int = 0 #intentos de cambio de parking class intrazona
    reloc_attempts: int = 0
    transit_to_zone: Optional[int] = None
    arrival_time_min: Optional[int] = None

    wtp: Optional[float] = None

    origin_zone: Optional[int] = None #zona de origen
    current_zone: Optional[Zone] = None #zona actual
    profile_label: Optional[str] = None
    profiles: Optional[dict[str, dict[str, float]]] = None
    exit_reason: Optional[str] = None  # Razón por la que el agente sale del sistema

##Profile_params, profiles: analizar implementación