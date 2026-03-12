from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, Any, Optional
from core.state import minutes_to_hhmm


def _safe_int(x: Any) -> int:
    try:
        return int(x)
    except Exception:
        return 0


def _sum_departures_future(departures_at: Dict[int, list]) -> int:
    return sum(len(v) for v in departures_at.values())


def _sum_scheduled_relocs(scheduled_relocs: Dict[int, list]) -> int:
    return sum(len(v) for v in scheduled_relocs.values())


def _sum_scheduled_reclass(scheduled_reclass: Dict[int, list]) -> int:
    return sum(len(v) for v in scheduled_reclass.values())


def _sum_zone_queue_like(zone) -> int:
    n = 0
    if hasattr(zone, "queue") and zone.queue is not None:
        n += len(zone.queue)
    if hasattr(zone, "queues_by_group") and zone.queues_by_group:
        for q in zone.queues_by_group.values():
            n += len(q)
    return n


def _sum_zone_occupied(zone) -> int:
    occ = 0
    d = getattr(zone, "occupied_by_class_type", None)
    if not d:
        return 0
    for cls_map in d.values():
        for v in cls_map.values():
            occ += _safe_int(v)
    return occ


def _sum_zone_capacity(zone) -> int:
    cap = 0
    d = getattr(zone, "capacity_by_class_type", None)
    if not d:
        return 0
    for cls_map in d.values():
        for v in cls_map.values():
            cap += _safe_int(v)
    return cap


class TickTraceCSV:
    def __init__(self, path: str | Path, write_zone_rows: bool = False) -> None:
        self.path = Path(path)
        self.write_zone_rows = bool(write_zone_rows)

        self._fh = self.path.open("w", newline="", encoding="utf-8")
        self._w = csv.DictWriter(self._fh, fieldnames=self._header_tick())
        self._w.writeheader()

        self.zone_path = self.path.with_name(self.path.stem + "_zones.csv")
        self._zfh = self.zone_path.open("w", newline="", encoding="utf-8")
        self._zw: Optional[csv.DictWriter] = None


    def _header_tick(self) -> list[str]:
        return [
            "now",
            "tick_idx",
            "agents_total_start",
            "agents_total_end",
            "arrivals_total",
            "enters_total",
            "leaves_total",
            "exits_removed_total",
            "parked_total",
            "waiting_total",
            "moving_total",
            "searching_total",
            "done_total",
            "exiting_total",
            "queues_total",
            "occupied_total",
            "capacity_total",
            "scheduled_relocs_pending",
            "scheduled_reclass_pending",
            "departures_pending",
            "note",
        ]

    def write_tick(
        self,
        *,
        now: int,
        tick_idx: int,
        zones: Dict[int, Any],
        agents: Dict[int, Any],
        agents_total_start: int,
        arrivals_by_zone: Dict[int, int],
        enters_total_by_zone: Dict[int, int],
        leaves_by_zone: Dict[int, int],
        exits_removed_total: int,
        scheduled_relocs: Dict[int, list],
        scheduled_reclass: Dict[int, list],
        departures_at: Dict[int, list],
        note: str = "",
    ) -> None:
        parked = waiting = moving = searching = done = exiting = 0
        for a in agents.values():
            st = getattr(a, "state", "")
            if st == "parked":
                parked += 1
            elif st == "waiting":
                waiting += 1
            elif st in ("moving", "migrating"):
                moving += 1
            elif st == "searching":
                searching += 1
            elif st == "done":
                done += 1
            elif st == "exiting":
                exiting += 1

        queues_total = 0
        occupied_total = 0
        capacity_total = 0
        for z in zones.values():
            queues_total += _sum_zone_queue_like(z)
            occupied_total += _sum_zone_occupied(z)
            capacity_total += _sum_zone_capacity(z)

        row = {
            "now": now,
            "tick_idx": tick_idx,
            "agents_total_start": agents_total_start,
            "agents_total_end": len(agents),
            "arrivals_total": sum(arrivals_by_zone.values()) if arrivals_by_zone else 0,
            "enters_total": sum(enters_total_by_zone.values()) if enters_total_by_zone else 0,
            "leaves_total": sum(leaves_by_zone.values()) if leaves_by_zone else 0,
            "exits_removed_total": exits_removed_total,
            "parked_total": parked,
            "waiting_total": waiting,
            "moving_total": moving,
            "searching_total": searching,
            "done_total": done,
            "exiting_total": exiting,
            "queues_total": queues_total,
            "occupied_total": occupied_total,
            "capacity_total": capacity_total,
            "scheduled_relocs_pending": _sum_scheduled_relocs(scheduled_relocs),
            "scheduled_reclass_pending": _sum_scheduled_reclass(scheduled_reclass),
            "departures_pending": _sum_departures_future(departures_at),
            "note": note,
        }

        self._w.writerow(row)
        self._fh.flush()
        if self.write_zone_rows:
            for zid, z in zones.items():
                self.write_zone_tick(
                    now=now,
                    tick_idx=tick_idx,
                    zone_id=zid,
                    zone_queue=_sum_zone_queue_like(z),
                    zone_occupied=_sum_zone_occupied(z),
                    zone_capacity=_sum_zone_capacity(z),
                )

    def write_zone_tick(self, **row) -> None:
        if self._zw is None:
            self._zw = csv.DictWriter(self._zfh, fieldnames=list(row.keys()))
            self._zw.writeheader()
        self._zw.writerow(row)

    def close(self) -> None:
        try:
            if getattr(self, "_fh", None):
                self._fh.close()
        finally:
            if getattr(self, "_zfh", None):
                self._zfh.close()

# ============================
# Decision trace (one row per decision)
# ============================

from pathlib import Path
from typing import Optional, Any

_DECISION_FH = None
_DECISION_W = None
_DECISION_HEADER = [
    "now",
    "hhmm",
    "agent_id",
    "zone_id",
    "vehicle_type",
    "cluster_id",
    "decision",          
    "dest_zone_id",
    "occ_pct",
    "avg_tariff",
    "queue_len",
]


def _decision_label(outcome: Any) -> str:
    """
    Normaliza DecisionOutcome a un label estable para análisis.
    """
    if not outcome:
        return "none"

    migrated = bool(getattr(outcome, "migrated", False))
    if migrated:
        return "migrate"

    choose_illegal = getattr(outcome, "choose_illegal", None)
    if choose_illegal is True:
        return "illegal"

    legal = getattr(outcome, "chosen_legal_type", None)
    if legal in ("zer", "lote"):
        return legal

    return "none"


def trace_decision(
    *,
    now: int,
    agent_id: int,
    zone_id: int,
    vehicle_type: str,
    cluster_id: Optional[str],
    outcome: Any,
    occ_pct: float,
    avg_tariff: float,
    queue_len: int,
    path: str = "debug_decisions.csv",
) -> None:
    """
    Escribe 1 fila por cada aplicación del árbol de decisión (DecisionOutcome).
    - Lazy init: crea el archivo solo si se llama.
    - Append-only: no depende de TickTraceCSV.
    - Desactivar = dejar de llamar esta función.
    """
    global _DECISION_FH, _DECISION_W

    try:
        if _DECISION_W is None:
            p = Path(path)
            _DECISION_FH = open(p, "w", newline="", encoding="utf-8")
            _DECISION_W = csv.DictWriter(_DECISION_FH, fieldnames=_DECISION_HEADER)
            _DECISION_W.writeheader()

        # HH:MM
        try:
            from core.state import minutes_to_hhmm
            hhmm = minutes_to_hhmm(int(now))
        except Exception:
            hhmm = ""

        dest_zone_id = getattr(outcome, "dest_zone_id", None)
        row = {
            "now": int(now),
            "hhmm": hhmm,
            "agent_id": int(agent_id),
            "zone_id": int(zone_id),
            "vehicle_type": str(vehicle_type),
            "cluster_id": "" if cluster_id is None else str(cluster_id),
            "decision": _decision_label(outcome),
            "dest_zone_id": "" if dest_zone_id is None else int(dest_zone_id),
            "occ_pct": float(occ_pct) if occ_pct is not None else 0.0,
            "avg_tariff": float(avg_tariff) if avg_tariff is not None else 0.0,
            "queue_len": int(queue_len) if queue_len is not None else 0,
        }
        _DECISION_W.writerow(row)
        _DECISION_FH.flush()

    except Exception:
        # debug trace no debe tumbar la simulación
        return


def close_decision_trace() -> None:
    """
    Cerrar el archivo al final del simulate().
    """
    global _DECISION_FH, _DECISION_W
    try:
        if _DECISION_FH:
            _DECISION_FH.close()
    finally:
        _DECISION_FH = None
        _DECISION_W = None

# ---------------------------------------------------------------------
# Helpers de contexto (ocupación/tarifa) para trazas de decisiones
# ---------------------------------------------------------------------

from core.state import minutes_to_hhmm


def _minutes_to_franja(now_min: int) -> str:
    """
    Convierte minutos desde medianoche -> 'HHMM' (string) para indexar CSVs.
    Ej: 485 -> '0805'
    """
    hhmm = minutes_to_hhmm(int(now_min))  # 'HH:MM'
    return hhmm.replace(":", "")          # 'HHMM'


def avg_zone_occupancy_pct(zone) -> float:
    """
    Ocupación promedio (0..1) agregando tipologías sin sesgar brutalmente al
    mayor. Se promedia por tipología usando peso sqrt(capacidad_tipología).
    """
    import math

    caps = getattr(zone, "capacity_by_class_type", {}) or {}
    occs = getattr(zone, "occupied_by_class_type", {}) or {}

    # Tipologías relevantes del modelo (si existen)
    typologies = ["ZER", "OffStreet", "Unregulated"]

    numer = 0.0
    denom = 0.0

    for cls in typologies:
        cap_map = caps.get(cls, {}) or {}
        occ_map = occs.get(cls, {}) or {}

        total_cap = 0
        total_occ = 0
        for vt, cap in cap_map.items():
            cap_i = int(cap or 0)
            occ_i = int(occ_map.get(vt, 0) or 0)
            if cap_i > 0:
                total_cap += cap_i
                total_occ += max(occ_i, 0)

        if total_cap <= 0:
            continue

        occ_ratio = float(total_occ) / float(total_cap)  # 0..1
        w = math.sqrt(float(total_cap))                  # suaviza dominancia de caps grandes
        numer += w * occ_ratio
        denom += w

    if denom <= 0.0:
        # fallback suave: usa occ_pct si ya estaba calculado en engine
        return float(getattr(zone, "occ_pct", 0.0) or 0.0)

    return max(0.0, min(1.0, numer / denom))


def avg_zone_tariff_thousands(zone, vehicle_type: str, now_min: int, cfg) -> float:
    """
    Tarifa promedio (en 'miles', consistente con tu modelo) para el panorama
    de la zona, agregando tipologías sin sesgar brutalmente al mayor.

    Fuente:
    - Primero: zone.tarifas_by_tipologia[tipologia][vehicle_type][franja]
    - Si no existe: zone.tarifa_agregada[vehicle_type][franja]
    - Si no existe: zone.tarifas_globales_agregadas[vehicle_type][franja]
    - Si no existe: 0.0

    Promedio por tipología con peso sqrt(cap_tipología) (igual que ocupación).
    """
    import math

    franja = _minutes_to_franja(now_min)

    caps = getattr(zone, "capacity_by_class_type", {}) or {}

    # Tipologías relevantes del modelo
    typologies = ["ZER", "OffStreet", "Unregulated"]

    # Tarifas por tipología y agregadas (la estructura real vive en zone porque build_zones inyecta)
    tbt = getattr(zone, "tarifas_by_tipologia", {}) or {}
    tagg = getattr(zone, "tarifa_agregada", {}) or {}
    tglob = getattr(cfg, "tarifas_globales_agregadas", {}) or getattr(zone, "tarifas_globales_agregadas", {}) or {}

    numer = 0.0
    denom = 0.0

    for cls in typologies:
        # capacidad total de esa tipología (para peso)
        cap_map = caps.get(cls, {}) or {}
        total_cap = sum(int(v or 0) for v in cap_map.values() if int(v or 0) > 0)
        if total_cap <= 0:
            continue

        # 1) tarifa por tipología
        tar = None
        try:
            tar = tbt.get(cls, {}).get(vehicle_type, {}).get(franja, None)
        except Exception:
            tar = None

        # 2) fallback a agregada por zona
        if tar is None:
            try:
                tar = tagg.get(vehicle_type, {}).get(franja, None)
            except Exception:
                tar = None

        # 3) fallback a global agregada
        if tar is None:
            try:
                tar = tglob.get(vehicle_type, {}).get(franja, None)
            except Exception:
                tar = None

        tar_val = float(tar) if tar is not None else 0.0

        w = math.sqrt(float(total_cap))
        numer += w * tar_val
        denom += w

    if denom <= 0.0:
        return 0.0

    return numer / denom
