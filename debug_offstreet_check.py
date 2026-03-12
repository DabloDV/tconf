import csv
from collections import defaultdict
from pathlib import Path
from paths import data_file

PATH = data_file("Hexagonos_capacidad2.csv")

# --- NOMBRES DE COLUMNAS EXACTOS DEL CSV ---
ID_COL   = "ID"
CAR_COL  = "Capacidad para autos / camionetas"
MOTO_COL = "Capacidad para motos"
TRK_COL  = "Capacidad para camiones"
BUS_COL  = "Capacidad para buses"
BIC_COL  = "Capacidad para bicicletas"

agg = defaultdict(lambda: {
    "Car": 0,
    "Motorbike": 0,
    "Truck": 0,
    "Bus": 0,
    "Bicycle": 0
})

# Detectar delimitador como en el proyecto
rows = None
for delim in (";", ","):
    try:
        with PATH.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f, delimiter=delim)
            rows = list(reader)
        if rows:
            print(f"Usando delimitador '{delim}'")
            print("Columnas detectadas:", reader.fieldnames)
            break
    except Exception:
        continue

if not rows:
    print("No pude leer el CSV.")
    exit()

print(f"Total filas: {len(rows)}\n")

def to_int(v):
    try:
        return int(float(v))
    except Exception:
        return 0

# Acumular como en el código
for r in rows:
    raw_id = r.get(ID_COL)
    if not raw_id:
        continue
    try:
        zid = int(float(raw_id))
    except Exception:
        continue

    agg[zid]["Car"]       += to_int(r.get(CAR_COL, 0))
    agg[zid]["Motorbike"] += to_int(r.get(MOTO_COL, 0))
    agg[zid]["Truck"]     += to_int(r.get(TRK_COL, 0))
    agg[zid]["Bus"]       += to_int(r.get(BUS_COL, 0))
    agg[zid]["Bicycle"]   += to_int(r.get(BIC_COL, 0))

# Mostrar zonas clave
for zid in (944, 945, 946, 947):
    print(f"Zona {zid}: {agg[zid]}")
