import csv, os
from typing import Dict, Iterable, Tuple, Optional, Union
from core.state import hhmm_to_minutes

VEH_TYPES = ("Car", "Motorbike", "Truck", "Bus")


#CSV simple

def _parse_demand_csv(csv_path: str) -> list[tuple[str, int, int, int, int]]:
    """time_hhmm,car,motorbike,truck,bus -> [(HH:MM, car, moto, truck, bus)]."""
    rows: list[tuple[str, int, int, int, int]] = []
    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            hhmm = (r.get("time_hhmm") or "").strip()
            if not hhmm:
                continue
            try:
                car        = int(float(r.get("car", "0")))
                motorbike  = int(float(r.get("motorbike", "0")))
                truck      = int(float(r.get("truck", "0")))
                bus        = int(float(r.get("bus", "0")))
            except Exception:
                continue
            rows.append((hhmm, car, motorbike, truck, bus))
    return rows

def build_demand(csv_path: str) -> Dict[int, Dict[str, int]]:
    """
    CSV simple (sin zonas) -> {minute:int -> {'Car','Motorbike','Truck','Bus': int}}
    """
    if not csv_path:
        raise ValueError("build_demand: csv_path is None/empty")
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"build_demand: CSV not found -> {csv_path}")

    base = _parse_demand_csv(csv_path)
    out: Dict[int, Dict[str, int]] = {}
    for hhmm, car, motorbike, truck, bus in base:
        minute = hhmm_to_minutes(hhmm)
        out[minute] = {
            "Car":       max(int(car), 0),
            "Motorbike": max(int(motorbike), 0),
            "Truck":     max(int(truck), 0),
            "Bus":       max(int(bus), 0),
        }
    return out

def demand_pairs(dmap: Dict[int, Dict[str,int]]) -> Iterable[Tuple[int, Dict[str,int]]]:
    """{minute->dict} -> [(minute, dict)] ordenado por minuto."""
    for k in sorted(dmap.keys()):
        yield k, dmap[k]


#Demanda real por zona

def _hhmmss_to_minutes(s: str) -> int:
    """'5:00:00' -> 300."""
    s = (s or "").strip()
    if not s:
        return -1
    parts = s.split(":")
    if len(parts) < 2:
        return -1
    h = int(parts[0]); m = int(parts[1])
    return h * 60 + m

def build_demand_per_zone_demanda(csv_path: Optional[str] = None,
                                  sep: str = ";",
                                  mark: str = "start",
                                  tick_min: int = 5,
                                  demanda_clusters: Optional[Dict[int, Dict[int, Dict[str, Dict[str, int]]]]] = None) -> Dict[int, Dict[int, Dict[str, int]]]:
    """
    Versión adaptada que puede usar:
    1. CSV tradicional (csv_path)
    2. Estructura en memoria con clusters (demanda_clusters)
    
    Retorna: {zona_id: {minuto: {tipo_vehiculo: cantidad_total}}}
    (Agrega todos los clusters para obtener total por tipo)
    
    Lee 'Demanda.csv' (ID_hexa;nombre;tick;auto;moto;camion;bus), devuelve:
      { zid:int -> { minute:int -> {'Car','Motorbike','Truck','Bus': int} } }

      - sep: separador (por defecto ';').
      - mark: 'start' si la hora marca inicio, 'end' si marca el fin.
      - tick_min: tamaño del intervalo en minutos (por ej. 5).
    """
    # Si hay demanda con clusters en memoria, procesarla
    if demanda_clusters is not None:
        out: Dict[int, Dict[int, Dict[str, int]]] = {}
        
        for zid, minutos_dict in demanda_clusters.items():
            out[zid] = {}
            for minuto, tipos_dict in minutos_dict.items():
                out[zid][minuto] = {}
                for tipo_veh, clusters_dict in tipos_dict.items():
                    # Sumar todos los clusters para obtener total
                    total = sum(clusters_dict.values())
                    out[zid][minuto][tipo_veh] = total
        
        return out
    
    # Código existente para CSV tradicional
    if not csv_path:
        raise ValueError("build_demand_per_zone_demanda: csv_path is None/empty")
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"build_demand_per_zone_demanda: CSV not found -> {csv_path}")

    out: Dict[int, Dict[int, Dict[str, int]]] = {}

    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f, delimiter=sep)
        header = next(reader, None)
        if not header:
            return out

        hdr = [h.strip().lower() for h in header]

        def _find(*cands):
            for c in cands:
                if c in hdr:
                    return hdr.index(c)
            return -1

        idx_z  = _find("id_hexa", "zona", "zone", "zid", "id", "id_zona")
        idx_t  = _find("tick", "time", "hora", "hhmm", "hhmmss")
        idx_ca = _find("auto", "car", "cars")
        idx_mo = _find("moto", "motorbike", "motocicleta")
        idx_tr = _find("camion", "truck")
        idx_bu = _find("bus")

        if idx_z < 0 or idx_t < 0:
            raise ValueError("Demanda.csv: faltan columnas de zona ('ID_hexa') u hora ('tick').")

        for row in reader:
            max_idx = max(idx_z, idx_t, idx_ca, idx_mo, idx_tr, idx_bu)
            if len(row) <= max_idx:
                continue

            #Zona
            zid_raw = (row[idx_z] or "").strip()
            if zid_raw == "":
                continue
            try:
                zid = int(float(zid_raw))
            except Exception:
                continue

            #Minuto
            minute = _hhmmss_to_minutes(row[idx_t])
            if minute < 0:
                continue
            if mark.lower() == "end":
                minute = max(0, minute - int(tick_min))

            #Valores
            def to_i(i: int) -> int:
                if i < 0 or i >= len(row):
                    return 0
                try:
                    return int(float((row[i] or "0").strip()))
                except Exception:
                    return 0

            car       = max(to_i(idx_ca), 0) if idx_ca >= 0 else 0
            motorbike = max(to_i(idx_mo), 0) if idx_mo >= 0 else 0
            truck     = max(to_i(idx_tr), 0) if idx_tr >= 0 else 0
            bus       = max(to_i(idx_bu), 0) if idx_bu >= 0 else 0

            #Agrega por (zid, minute)
            zmap = out.setdefault(zid, {})
            payload = zmap.setdefault(minute, {"Car": 0, "Motorbike": 0, "Truck": 0, "Bus": 0})
            payload["Car"]       += car
            payload["Motorbike"] += motorbike
            payload["Truck"]     += truck
            payload["Bus"]       += bus

    return out
