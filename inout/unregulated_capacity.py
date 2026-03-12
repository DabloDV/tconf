import os
import math

def _parse_equiv_csv(csv_path: str) -> list[tuple[int, float]]: #Lee el csv de las capacidades para unregulated.

    data: list[tuple[int, float]] = []
    with open(csv_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split(";")
            #salta encabezado
            if parts[0] == "ID_hexa":
                continue
            #columnas:
            #0: zone_id
            #1: cp_aut_vnr
            #2: cp_mot_vnr
            #3: cp_camion_vnr
            #4: cp_bus_vnr

            if len(parts) < 2:
                continue

            try:
                zid = int(parts[0])
                cp_aut = float(parts[1])
            except ValueError:
                #Si hay una fila con errores, se ignora
                continue

            data.append((zid, cp_aut))

    return data


def build_unregulated_capacity(csv_path: str) -> dict[int, dict[str, int]]:

    base = _parse_equiv_csv(csv_path)

    out: dict[int, dict[str, int]] = {}
    for zid, car_equiv in base: #leemos solo la equivalencia en auto para evitar inconsistencias
        #Si el número es negativo, se asume 0
        if car_equiv < 0:
            car_equiv = 0.0

        #Car: 1.0x
        cap_car = math.floor(car_equiv)

        #Motorbike: 0.25x => 4 motos / cupo auto
        cap_moto = math.floor(car_equiv * 4.0)

        #Bus: 3.0x => 1 bus = 3 cupos auto
        cap_bus = math.floor(car_equiv / 3.0)

        #Truck: 3.5x => 1 camión = 3.5 cupos auto
        cap_truck = math.floor(car_equiv / 3.5)

        out[zid] = {
            "Car":        cap_car if cap_car > 0 else 0,
            "Motorbike":  cap_moto if cap_moto > 0 else 0,
            "Truck":      cap_truck if cap_truck > 0 else 0,
            "Bus":        cap_bus if cap_bus > 0 else 0,
            # Bicycle": 0  #por definir.
        }

    return out

def capacity_from_car_equiv(car_equiv: float) -> dict[str, int]:
    if car_equiv < 0:
        car_equiv = 0.0

    cap_car   = math.floor(car_equiv)
    cap_moto  = math.floor(car_equiv * 4.0)
    cap_bus   = math.floor(car_equiv / 3.0)
    cap_truck = math.floor(car_equiv / 3.5)

    if cap_car   < 0: cap_car   = 0
    if cap_moto  < 0: cap_moto  = 0
    if cap_bus   < 0: cap_bus   = 0
    if cap_truck < 0: cap_truck = 0

    return {
        "Car":       cap_car,
        "Motorbike": cap_moto,
        "Bus":       cap_bus,
        "Truck":     cap_truck,
    }