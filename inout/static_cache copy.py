import csv, random, pickle, os, hashlib

def checksum(path, block=65536):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(block):
            h.update(chunk)
    return h.hexdigest()

# TODO: Pasar k como parámetro a esta función y usar un k por defecto
def load_travel_cost_csv_or_cache(csv_path: str, cache_path: str, use_cache=True, k=8): 
    #si use_cache, si cache_path, si checksum coincide => cargar pickle
    #else: leer csv y rehacer caché
    if use_cache and os.path.exists(cache_path):
        with open(cache_path, "rb") as f:
            payload = pickle.load(f)
        if os.path.abspath(payload.get("csv_path","")) == os.path.abspath(csv_path) \
           and payload.get("csv_sha256","") == checksum(csv_path):
            return payload["od"], payload.get("nearest_candidates_map", {})
        
        #si no coincide, seguimos a CSV como fallback
    od = {}
    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter=",")
        for row in reader:
            o = int(row["origin_id"]); d = int(row["destination_id"])
            c = float(row["total_cost"])
            od.setdefault(o, {})[d] = c

    #reconstruir top-k y escribir cache actualizado
    topk = {}
    for o, row in od.items():
        dsts = sorted(row.items(), key=lambda kv: kv[1])
        topk[o] = [d for d,_ in dsts[:k]] # TODO: Usar k

    if use_cache:
        payload = {
            "csv_path": os.path.abspath(csv_path),
            "csv_sha256": checksum(csv_path),
            "od": od,
            "nearest_candidates_map": topk,
        }
        with open(cache_path, "wb") as f:
            pickle.dump(payload, f, protocol=pickle.HIGHEST_PROTOCOL)
    return od, topk