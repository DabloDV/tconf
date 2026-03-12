import csv
from typing import Dict, List, Optional
from collections import defaultdict

def _minutes_to_hhmm_and_compact(m: int):
    h = (m//60) % 24
    mm = m % 60
    return f"{h:02d}:{mm:02d}", f"{h:02d}{mm:02d}"

def export_ticks_csv(metrics: dict[int, dict[str, list[int]]],
                     ticks: list[int],
                     filepath: str):
    #columnas dinámicas
    any_zid = next(iter(metrics))
    type_cols = [k for k in metrics[any_zid].keys() if k.startswith("occ_")]
    class_cols = [k for k in metrics[any_zid].keys() if k.startswith("occCLS_")]

    base_cols = ["time_min","time_hhmm","time_hhmm_compact","zone","occupied","queue","arrivals","enters","leaves"]
    fieldnames = base_cols + sorted(type_cols) + sorted(class_cols)

    #ultimo tick inferir
    if len(ticks) >= 2:
        step = max(1, ticks[1] - ticks[0])
    else:
        step = 5

    #last_tick + step
    if ticks:
        ticks_export = list(ticks) + [ticks[-1] + step]
        has_boundary = True
    else:
        ticks_export = ticks
        has_boundary = False

    with open(filepath, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()

        for zid in sorted(list(metrics.keys())):
            m = metrics[zid]
            n_ticks = len(ticks)
            for i, t in enumerate(ticks_export):
                #si es fila de cierre repetimos el último estado observado
                src_idx = (n_ticks - 1) if (has_boundary and i == len(ticks_export)-1) else i

                hhmm, hhmm_compact = _minutes_to_hhmm_and_compact(t)
                row = {
                    "time_min": t,
                    "time_hhmm": hhmm,
                    "time_hhmm_compact": hhmm_compact,
                    "zone": zid,
                    "occupied": m["occupied"][src_idx],
                    "queue": m["queue"][src_idx],
                    "arrivals": m["arrivals"][src_idx],
                    "enters": m["enters"][src_idx],
                    "leaves": m["leaves"][src_idx],
                }
                for col in type_cols + class_cols:
                    row[col] = m[col][src_idx]
                w.writerow(row)

def export_agents_forwardfill_csv(agent_events: list[dict],
                                  ticks: list[int],
                                  filepath: str,
                                  fill_until_end: bool = True) -> None:
    if not agent_events:
        return
    by_agent = defaultdict(list)
    for ev in agent_events:
        if "agent_id" in ev and "time_min" in ev:
            by_agent[ev["agent_id"]].append(ev)
    for evs in by_agent.values():
        evs.sort(key=lambda e: e["time_min"])

    fieldnames = ["time_min","time_hhmm","time_hhmm_compact","agent_id","zone","state","vehicle_type","parking_class"]
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        last_tick = ticks[-1]
        for aid, evs in by_agent.items():
            cur_zone = cur_state = cur_vt = cur_cls = None
            first_t = evs[0]["time_min"]
            last_agent_t = evs[-1]["time_min"]
            end_t = last_tick if fill_until_end else last_agent_t
            i = 0
            for t in ticks:
                if t < first_t:
                    continue
                if t > end_t:
                    break
                while i < len(evs) and evs[i]["time_min"] == t:
                    e = evs[i]
                    cur_state = e.get("state", cur_state)
                    cur_zone  = e.get("zone", cur_zone)
                    cur_vt    = e.get("vehicle_type", cur_vt)
                    cur_cls   = e.get("parking_class", cur_cls)
                    i += 1
                if cur_state is None:
                    continue
                hhmm, hhmm_compact = _minutes_to_hhmm_and_compact(t)
                w.writerow({
                    "time_min": t,
                    "time_hhmm": hhmm,
                    "time_hhmm_compact": hhmm_compact,
                    "agent_id": aid,
                    "zone": cur_zone,
                    "state": cur_state,
                    "vehicle_type": cur_vt,
                    "parking_class": cur_cls
                })

def export_agent_events_csv(agent_events: list[dict], filepath: str) -> None:
    if not agent_events:
        return
    base_fields = ["time_min","time_hhmm","time_hhmm_compact","agent_id","zone","state","vehicle_type","parking_class"]
    extra = []
    if any("event" in ev for ev in agent_events):
        extra.append("event")
    elif any("action" in ev for ev in agent_events):
        extra.append("action")
    if any("origin_zone" in ev for ev in agent_events):
        extra.append("origin_zone")
    if any("new_zone" in ev for ev in agent_events):
        extra.append("new_zone")
    fieldnames = base_fields + extra

    with open(filepath, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        rows = sorted(agent_events, key=lambda e: e.get("time_min", -1))
        for ev in rows:
            t = ev.get("time_min", 0)
            hhmm, hhmm_compact = _minutes_to_hhmm_and_compact(t)
            row = {k: ev.get(k) for k in fieldnames}
            row["time_hhmm"] = hhmm
            row["time_hhmm_compact"] = hhmm_compact
            w.writerow(row)

def export_agents_csv_router(agent_events: list[dict],
                             ticks: list[int],
                             filepath: str,
                             cfg,
                             fill_until_end: bool = True) -> None:
    #inferir step. Si no se puede, 5 min
    if len(ticks) >= 2:
        step = max(1, ticks[1] - ticks[0])
    else:
        step = 5
    #siempre incluir boundary
    ticks_to_use = list(ticks) + ([ticks[-1] + step] if ticks else [])

    if getattr(cfg, "EXPORT_EVENTS_ONLY", False):
        export_agent_events_csv(agent_events, filepath)
    else:
        export_agents_forwardfill_csv(agent_events, ticks_to_use, filepath, fill_until_end=fill_until_end)
