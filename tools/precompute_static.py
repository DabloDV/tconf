import csv, hashlib, pickle, os
from collections import defaultdict
from log.simple_logger import log_load

CSV_OD = "../Output OD Matrix 5 Pie.csv"        #CSV de la matriz OD
OUT_PKL = "../travel_od_cache.pkl" #caché binario

def checksum(path, block=65536):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(block):
            h.update(chunk)
    return h.hexdigest()

def build_od_dict(csv_path):
    od = defaultdict(dict)  #od[o][d] = dist_m
    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter=",")
        for row in reader:
            o = int(row["origin_id"]); d = int(row["destination_id"])
            c = float(row["total_cost"])  #metros
            od[o][d] = c
    return dict(od)

def build_topk_map(od, k=8):
    topk = {}
    for o, row in od.items():
        #ordenar por distancia ascendente y tomar top-k
        dsts = sorted(row.items(), key=lambda kv: kv[1])
        topk[o] = [d for d,_ in dsts[:k]]
    return topk

if __name__ == "__main__":
    ch = checksum(CSV_OD)
    od  = build_od_dict(CSV_OD)
    topk = build_topk_map(od, k=8)

    payload = {
        "csv_path": os.path.abspath(CSV_OD),
        "csv_sha256": ch,
        "od": od,
        "nearest_candidates_map": topk,
    }
    with open(OUT_PKL, "wb") as f:
        pickle.dump(payload, f, protocol=pickle.HIGHEST_PROTOCOL)
    log_load(f"Cache creado: {OUT_PKL}  (entries: {sum(len(v) for v in od.values())})", None)