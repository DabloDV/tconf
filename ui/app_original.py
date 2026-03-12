#Ejecución: streamlit run ui/app.py
import os
import io
import time
import json
import zipfile
import subprocess
import sys
import importlib
from pathlib import Path
from typing import Optional
from pyproj import Transformer
#from core.state import minutes_to_hhmm

import streamlit as st
import pandas as pd
import numpy as np

#mapas
import pydeck as pdk
import plotly.express as px
from pyproj import Transformer

#Config
st.set_page_config(
    page_title="TransConsult - Parking Simulator",
    page_icon="🅿️",
    layout="wide"
)


#Mapeo de labels

METRIC_LABELS = {
    #columnas base de ticks
    "occupied": "Ocupación",
    "queue": "Cola",
    "arrivals": "Llegadas",
    "enters": "Entradas",
    "leaves": "Salidas",
    #ejemplos de columnas de tipos/clases
    "occ_Car": "Ocupación (Carro)",
    "occ_Motorbike": "Ocupación (Moto)",
    "occ_Bus": "Ocupación (Bus)",
    "occ_Truck": "Ocupación (Camión)",
    "occCLS_OffStreet": "Ocupación fuera de vía",
    "occCLS_Unregulated": "Ocupación en vía (ilegal)",
    "occCLS_ZER": "Ocupación en vía (ZER: Zona de Estacionamiento no Regulado)",
    #batch
    "mean": "Promedio",
    "p50": "Percentil 50",
    "p95": "Percentil 95",
    #tiempo
    "time_hour": "Hora",
}

def label_for_metric(key: str) -> str:
    """Devuelve la etiqueta en español para una clave de métrica."""
    return METRIC_LABELS.get(key, key)


def invert_label_mapping():
    """Devuelve un dict label->key para usar en selects."""
    inv = {}
    for k, v in METRIC_LABELS.items():
        inv[v] = k
    return inv

#Transformación de minutos a hhmm

def minutes_to_hhmm(m: int) -> str:
    m = int(m)
    h = m // 60
    mm = m % 60
    return f"{h:02d}:{mm:02d}"

#Sidebar
st.sidebar.title("Configuración")
st.sidebar.caption("Parámetros para ejecutar la simulación.")

#Ruta a main.py
default_root = Path(__file__).resolve().parent.parent  #carpeta padre
project_root = st.sidebar.text_input(
    "Project root (main.py)",
    value=str(default_root)
)

main_py = Path(project_root) / "main.py"
output_ticks = Path(project_root) / "ticks.csv"
output_agents = Path(project_root) / "agents_ticks.csv"

#Flags de export 
st.sidebar.markdown("Exportar")
st.sidebar.write("El simulador generará ticks.csv y agents_ticks.csv en la raíz del proyecto.")
st.sidebar.markdown("---")

# Header principal
st.title("Simulador de parqueaderos – Transconsult")

# Fila: botón + input de días
col_btn, col_days = st.columns([1, 2])

with col_btn:
    #Espacio para bajar un poco el botón y alinearlo mejor
    st.write("")
    batch_clicked = st.button("Simular batch", type="primary")

with col_days:
    days_to_sim = st.number_input(
        "Días a simular", 
        min_value=1, 
        max_value=500, 
        value=1,
        step=1
    )

st.markdown("---")
st.subheader("Métricas de llegadas y tiempos por tipo de vehículo")

veh_option_map = {
    "Total": "all",
    "Autos": "Car",
    "Motos": "Motorbike",
    "Camiones": "Truck",
    "Buses": "Bus",
}

veh_choice = st.selectbox(
    "Tipo de vehículo",
    list(veh_option_map.keys()),
    index=0,
)
veh_code = veh_option_map[veh_choice]

@st.cache_resource(show_spinner=False)
def _get_main_module(project_root: str):
    """
    Importa main.py y utiliza el módulo
    """
    pr = str(Path(project_root).resolve())
    if pr not in sys.path:
        sys.path.insert(0, pr)
    return importlib.import_module("main")

def run_simulation_in_process(project_root: str):
    """
    Llama la función run_simulation de main y retorna sus salidas
    """
    main_mod = _get_main_module(project_root)
    if not hasattr(main_mod, "run_simulation"):
        raise AttributeError("main.py does not define run_simulation(...)")
    run_sim = getattr(main_mod, "run_simulation")
    ticks_df, agents_df, metrics, summary, exec_time = run_sim(
        fill_until_end=True,
        export_csv=False,
    )
    return ticks_df, agents_df, metrics, summary, exec_time


#Helpers de la exportación de batches
TIME_KEY_CANDIDATES = ("time_min", "time", "t")
WINDOW_START_MIN = 5 * 60   #05:00
WINDOW_END_MIN   = 21 * 60  #21:00

def _build_agent_time_series(agents_df: pd.DataFrame, time_col: str) -> pd.DataFrame:
    """
    Construye series por minuto con:
      - llegadas por tipo de vehículo
      - tiempos de espera (search->park)
      - tiempos estacionado (park->último parked)

    Devuelve un DataFrame con columna `time_col` y muchas columnas numéricas.
    Usa estados: 'searching', 'queue', 'parked'.
    """
    # Nada que hacer si no hay datos
    if agents_df is None or agents_df.empty:
        return pd.DataFrame({time_col: []})

    # Campos mínimos que sí sabemos que existen
    base_required = {"agent_id", "time_min", "state"}
    if not base_required.issubset(agents_df.columns):
        return pd.DataFrame({time_col: []})

    # Detectar columna de tipo de vehículo (si existe)
    veh_col = None
    for c in ["vehicle_type", "veh_type", "veh_class", "veh", "type"]:
        if c in agents_df.columns:
            veh_col = c
            break

    cols = ["agent_id", "time_min", "state"]
    if veh_col:
        cols.append(veh_col)

    df = agents_df[cols].copy()
    df["time_min"] = pd.to_numeric(df["time_min"], errors="coerce")
    df = df.dropna(subset=["time_min"])
    df["time_min"] = df["time_min"].astype(int)

    # Normalizar nombre a 'vehicle_type'
    if veh_col:
        df["vehicle_type"] = df[veh_col].astype(str)
    else:
        # Si no tenemos tipo, tratamos todo como "all"
        df["vehicle_type"] = "all"

    # Estados relevantes
    df_search = df[df["state"].isin(["searching", "queue"])]
    df_park = df[df["state"] == "parked"]

    if df_search.empty or df_park.empty:
        return pd.DataFrame({time_col: []})

    # Instante de inicio de búsqueda
    t_search = df_search.groupby("agent_id")["time_min"].min()
    # Primer parqueo
    t_park = df_park.groupby("agent_id")["time_min"].min()
    # Último parqueo
    t_last_park = df_park.groupby("agent_id")["time_min"].max()
    # Tipo de vehículo por agente
    veh = df.groupby("agent_id")["vehicle_type"].first()

    # Construir DataFrame alineado por agent_id
    ag = pd.DataFrame({
        "vehicle_type": veh,
        "t_search": t_search,
        "t_park": t_park,
        "t_last_park": t_last_park,
    })
    ag.index.name = "agent_id"
    ag = ag.reset_index()  # ahora sí tenemos columna agent_id

    # Filtrar agentes sin tiempos completos
    ag = ag.dropna(subset=["t_search", "t_park"])
    if ag.empty:
        return pd.DataFrame({time_col: []})

    ag["t_search"] = ag["t_search"].astype(int)
    ag["t_park"] = ag["t_park"].astype(int)
    ag["t_last_park"] = ag["t_last_park"].fillna(ag["t_park"]).astype(int)

    # Duraciones
    ag["wait_time"] = ag["t_park"] - ag["t_search"]
    ag["park_time"] = ag["t_last_park"] - ag["t_park"]
    ag = ag[ag["wait_time"] >= 0]

    if ag.empty:
        return pd.DataFrame({time_col: []})

    def _agg_by_group(mask, suffix: str) -> pd.DataFrame:
        sub = ag[mask] if mask is not None else ag
        if sub.empty:
            return pd.DataFrame({time_col: []})

        g = (
            sub
            .groupby("t_park")
            .agg(
                arrivals=("agent_id", "count"),
                wait_mean=("wait_time", "mean"),
                wait_p50=("wait_time", lambda x: np.percentile(x, 50)),
                wait_p95=("wait_time", lambda x: np.percentile(x, 95)),
                wait_std=("wait_time", "std"),
                park_mean=("park_time", "mean"),
                park_p50=("park_time", lambda x: np.percentile(x, 50)),
                park_p95=("park_time", lambda x: np.percentile(x, 95)),
                park_std=("park_time", "std"),
            )
            .reset_index()
            .rename(columns={"t_park": time_col})
        )

        rename = {
            "arrivals": f"arrivals_{suffix}",
            "wait_mean": f"wait_mean_{suffix}",
            "wait_p50": f"wait_p50_{suffix}",
            "wait_p95": f"wait_p95_{suffix}",
            "wait_std": f"wait_std_{suffix}",
            "park_mean": f"park_mean_{suffix}",
            "park_p50": f"park_p50_{suffix}",
            "park_p95": f"park_p95_{suffix}",
            "park_std": f"park_std_{suffix}",
        }
        return g.rename(columns=rename)

    pieces = []

    # Total (all)
    pieces.append(_agg_by_group(mask=None, suffix="all"))

    # Por tipo de vehículo, solo si realmente tenemos esa info
    if "vehicle_type" in ag.columns and ag["vehicle_type"].nunique() > 1:
        for vt in ["Car", "Motorbike", "Truck", "Bus"]:
            mask = (ag["vehicle_type"] == vt)
            pieces.append(_agg_by_group(mask, suffix=vt))

    pieces = [p for p in pieces if not p.empty]
    if not pieces:
        return pd.DataFrame({time_col: []})

    from functools import reduce
    out = reduce(lambda left, right: pd.merge(left, right, on=time_col, how="outer"), pieces)
    out = out.sort_values(time_col).reset_index(drop=True)
    return out


def _find_time_col(df: pd.DataFrame) -> str:
    for c in TIME_KEY_CANDIDATES:
        if c in df.columns:
            return c
    raise ValueError("No time column found (expected one of time_min/time/t).")

def _aggregate_ticks_df_from_df(df: pd.DataFrame, time_col: str) -> pd.DataFrame:
    """
    Devuelve un DataFrame con filas por 'time_col' (solo 05:00–21:00) y
    columnas numéricas agregadas por SUM sobre zonas.
    (Se parte de ticks_df, que viene de run_simulation).
    """
    df = df.copy()
    df[time_col] = pd.to_numeric(df[time_col], errors="coerce")
    df = df[(df[time_col] >= WINDOW_START_MIN) & (df[time_col] <= WINDOW_END_MIN)]
    if df.empty:
        raise RuntimeError("No ticks within 05:00–21:00 window.")

    # columnas numéricas candidatas (excepto zona y el tiempo)
    numeric_cols = [
        c for c in df.columns
        if pd.api.types.is_numeric_dtype(df[c]) and c not in ("zone", time_col)
    ]
    if not numeric_cols:
        raise RuntimeError("No numeric columns to aggregate in ticks_df.")

    agg = df.groupby(time_col, as_index=False)[numeric_cols].sum()
    agg = agg.sort_values(time_col).reset_index(drop=True)
    return agg  # columnas: time_col + numeric_cols

def _align_series_to_timeline(
    run_df: pd.DataFrame,
    time_col: str,
    timeline: pd.Series,
    numeric_cols: list[str],
) -> pd.DataFrame:
    """
    Alinea los ticks de una run  al timeline base.
    """
    run_df = run_df.set_index(time_col).reindex(timeline)
    run_df[numeric_cols] = run_df[numeric_cols].ffill()
    return run_df.reset_index().rename(columns={"index": time_col})

def _run_once_inprocess(project_root: str):
    """
    Ejecuta una simulación en memoria y devuelve:
      - DataFrame agregado por minuto (05:00–21:00, sum sobre zonas)
      - summary de esa corrida
      - nombre de la columna de tiempo
    """
    ticks_df, agents_df, metrics, summary, exec_time = run_simulation_in_process(project_root)
    if ticks_df is None or ticks_df.empty:
        raise RuntimeError("ticks_df vacío en run_simulation_in_process.")

    time_col = _find_time_col(ticks_df)
    agg_df = _aggregate_ticks_df_from_df(ticks_df, time_col)
    extra = _build_agent_time_series(agents_df, time_col)
    if isinstance(extra, pd.DataFrame) and not extra.empty:
        agg_df = agg_df.merge(extra, on=time_col, how="left")
    return agg_df, summary, time_col

def run_batch_inline_subprocess(n_runs: int, project_root: str) -> dict:
    """
    Corre N veces la simulación en memoria (run_simulation_in_process),
    agrega mean/p50/p95 por tick (05:00–21:00) y devuelve estructura para graficar.
    """
    #Run base: fija timeline, métricas y summary
    base_df, base_summary, time_col = _run_once_inprocess(project_root)
    timeline = base_df[time_col]
    numeric_cols = [c for c in base_df.columns if c != time_col]

    #acumuladores por métrica y posición de tick
    values_by_metric = {mk: [[] for _ in range(len(timeline))] for mk in numeric_cols}

    #meter primera run
    for i in range(len(timeline)):
        row = base_df.iloc[i]
        for mk in numeric_cols:
            values_by_metric[mk][i].append(float(row[mk]))

    #summary: solo claves numéricas
    summary_keys = []
    summary_values = {}
    if isinstance(base_summary, dict):
        for k, v in base_summary.items():
            if isinstance(v, (int, float)):
                summary_keys.append(k)
                summary_values[k] = [float(v)]

    #Runs restantes
    progress = st.progress(0, text="Ejecutando batch…")
    for r in range(1, int(n_runs)):
        run_df, summary_i, _ = _run_once_inprocess(project_root)
        run_df = _align_series_to_timeline(run_df, time_col, timeline, numeric_cols)

        for i in range(len(timeline)):
            row = run_df.iloc[i]
            for mk in numeric_cols:
                v = row[mk]
                if pd.notna(v):
                    values_by_metric[mk][i].append(float(v))

        if isinstance(summary_i, dict):
            for k in summary_keys:
                v = summary_i.get(k)
                if isinstance(v, (int, float)):
                    summary_values[k].append(float(v))

        progress.progress(min((r + 1) / n_runs, 1.0))

    #Agregación simple (mean, p50, p95)
    def _percentiles(vals, ps=(50, 95)):
        if not vals:
            return {f"p{p}": float("nan") for p in ps}
        vals_sorted = sorted(vals)
        n = len(vals_sorted)
        out = {}
        for p in ps:
            k = (p/100.0)*(n-1)
            f = int(np.floor(k)); c = int(np.ceil(k))
            if f == c:
                out[f"p{p}"] = float(vals_sorted[f])
            else:
                d = k - f
                out[f"p{p}"] = float(vals_sorted[f]*(1-d) + vals_sorted[c]*d)
        return out

    per_metric = {}
    for mk, series in values_by_metric.items():
        mean, p50, p95, std = [], [], [], []
        for vals in series:
            if vals:
                mu = float(np.mean(vals))
                pct = _percentiles(vals, ps=(50, 95))
                sigma = float(np.std(vals))
                mean.append(mu)
                p50.append(pct["p50"])
                p95.append(pct["p95"])
                std.append(sigma)
            else:
                mean.append(float("nan"))
                p50.append(float("nan"))
                p95.append(float("nan"))
                std.append(float("nan"))
        per_metric[mk] = {"mean": mean, "p50": p50, "p95": p95, "std": std}

    summary_agg = {}
    for k, vals in summary_values.items():
        if vals:
            mu = float(np.mean(vals))
            pct = _percentiles(vals, ps=(50, 95))
            summary_agg[k] = {"mean": mu, "p50": pct["p50"], "p95": pct["p95"]}

    return {
        "time_labels": [minutes_to_hhmm(int(m)) for m in timeline],
        "per_metric": per_metric,
        "summary": summary_agg,
        "time_key": time_col,
    }

@st.cache_data(show_spinner=False)
def load_comunas_geojson(project_root: str):
    """
    Lee Comunas_Corregimientos_Medellin.geojson desde `project_root/src`
    (con fallback al root).
    """
    base = Path(project_root).resolve()
    filename = "Comunas_Corregimientos_Medellin.geojson"

    candidates = [
        base / "src" / filename,
        base / filename,
    ]
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            gj = json.load(f)
    except Exception as e:
        st.error(f"No pude leer {filename}: {e}")
        return None

    for feat in gj.get("features", []):
        props = feat.get("properties", {}) or {}

        nombre = props.get("nombre")
        comuna = props.get("comuna")
        sector = props.get("sector")

        # Defaults seguros para que el tooltip nunca falle
        props["nombre_area"] = nombre or "Sin nombre"
        props["comuna_id"] = comuna or "-"
        props["sector_id"] = sector or "-"

        feat["properties"] = props

    return gj


def compute_avg_search_to_park_minutes(agents_df: pd.DataFrame) -> Optional[float]:
    #Promedio de tiempo de búsqueda de agentes desde su primer search hasta que parquean.
    if not {"agent_id", "time_min", "state"}.issubset(agents_df.columns):
        return None

    df = agents_df[["agent_id", "time_min", "state"]].dropna(subset=["agent_id", "time_min", "state"]).copy()

    #asegurar tipos
    try:
        df["agent_id"] = df["agent_id"].astype(int)
    except Exception:
        pass
    df["time_min"] = pd.to_numeric(df["time_min"], errors="coerce")
    df = df.dropna(subset=["time_min"])

    #t_search = primer time_min donde el agente estuvo 'searching'
    t_search = df.loc[df["state"] == "searching"].groupby("agent_id")["time_min"].min()
    if t_search.empty:
        return None

    #unir t_search al df
    df = df.merge(t_search.rename("t_search"), on="agent_id", how="left")

    #quedar con filas 'parked' con time_min >= t_search
    df_park_after = df[(df["state"] == "parked") & (df["time_min"] >= df["t_search"])]
    if df_park_after.empty:
        return None

    #t_park = primer 'parked' posterior a su 'searching'
    t_park = df_park_after.groupby("agent_id")["time_min"].min()

    #alinear, calcular deltas
    common = t_search.index.intersection(t_park.index)
    if len(common) == 0:
        return None

    deltas = t_park.loc[common] - t_search.loc[common]
    if deltas.empty:
        return None

    return float(deltas.mean())

def build_kpis(ticks_df: pd.DataFrame, agents_df: pd.DataFrame, exec_time: Optional[float]):
    #total ticks
    total_ticks = int(ticks_df["time_min"].nunique()) if "time_min" in ticks_df.columns else None

    #número de zonas
    zones = ticks_df["zone"].nunique() if "zone" in ticks_df.columns else None

    #agentes totales (aprox): contamos en agents_ticks los ids únicos
    total_agents = agents_df["agent_id"].nunique() if "agent_id" in agents_df.columns else None

    #agentes promedio por zona (aprox por eventos)
    avg_agents_per_zone = None
    if "zone" in agents_df.columns and "agent_id" in agents_df.columns:
        agg = agents_df.groupby("zone")["agent_id"].nunique()
        if len(agg) > 0:
            avg_agents_per_zone = float(agg.mean())

    #población de la zona x tick (desde ticks.csv)
    avg_occ = None
    if all(c in ticks_df.columns for c in ["zone", "occupied"]):
        avg_occ = float(ticks_df.groupby("zone")["occupied"].mean().mean())

    avg_search_to_park = compute_avg_search_to_park_minutes(agents_df)

    kpi_cols = st.columns(7)
    with kpi_cols[0]:
        st.metric("Tiempo de simulación (s)", f"{exec_time:.3f}" if exec_time is not None else "—")
    with kpi_cols[1]:
        st.metric("Ticks", f"{total_ticks}" if total_ticks is not None else "—")
    with kpi_cols[2]:
        st.metric("Zonas", f"{zones}" if zones is not None else "—")
    with kpi_cols[3]:
        st.metric("Agentes", f"{total_agents}" if total_agents is not None else "—")
    with kpi_cols[4]:
        st.metric("Agentes promedio por zona", f"{avg_agents_per_zone:.2f}" if avg_agents_per_zone is not None else "—")
    with kpi_cols[5]:
        st.metric("Ocupación promedio por tick", f"{avg_occ:.2f}" if avg_occ is not None else "—")
    with kpi_cols[6]:
        st.metric("Tiempo prom. parqueo (min)", f"{avg_search_to_park:.2f}" if avg_search_to_park is not None else "—")

def draw_time_heatmap(ticks_df: pd.DataFrame):
    st.subheader("Mapa de calor Zona vs Tiempo")

    if ticks_df is None or ticks_df.empty:
        st.info("No hay datos de ticks para mostrar.")
        return

    if not {"time_min", "zone"}.issubset(ticks_df.columns):
        st.info("No se encuentran columnas 'time_min' y 'zone' en ticks.csv.")
        return

    #columnas numéricas candidatas
    numeric_cols = [
        c for c in ticks_df.columns
        if pd.api.types.is_numeric_dtype(ticks_df[c]) and c not in ("zone",)
    ]
    if not numeric_cols:
        st.info("No hay columnas numéricas para graficar.")
        return

    default_idx = numeric_cols.index("occupied") if "occupied" in numeric_cols else 0
    metric = st.selectbox(
        "Métrica para mapa de calor",
        options=numeric_cols,
        index=default_idx,
    )

    #pivot: filas = zona, columnas = minuto
    pivot = ticks_df.pivot_table(
        index="zone",
        columns="time_min",
        values=metric,
        aggfunc="mean",
        fill_value=0,
    )

    if pivot.empty:
        st.info("No hay datos para construir el mapa de calor.")
        return

    #convertir minutos a HH:MM para eje X
    col_minutes = list(pivot.columns)
    col_labels = [minutes_to_hhmm(int(m)) for m in col_minutes]

    fig = px.imshow(
        pivot.values,
        x=col_labels,
        y=pivot.index.astype(str),
        aspect="auto",
        color_continuous_scale="Viridis",
        labels=dict(x="Hora", y="Zona", color=metric),
    )

    fig.update_layout(
        xaxis_title="Hora del día",
        yaxis_title="Zona",
        height=600,
    )

    st.plotly_chart(fig, use_container_width=True)

def detectar_col(df: pd.DataFrame, posibles) -> Optional[str]:
    """
    Devuelve el primer nombre de columna que exista en df de la lista 'posibles'.
    Si no encuentra ninguno, devuelve None.
    """
    for c in posibles:
        if c in df.columns:
            return c
    return None

def ensure_time_hour(df: pd.DataFrame) -> pd.DataFrame:
    """
    Asegura una columna 'time_hour' desde 'time_min' si no existe.
    """
    if "time_hour" in df.columns:
        return df
    if "time_min" in df.columns:
        df2 = df.copy()
        df2["time_hour"] = (df2["time_min"].astype(float) // 60).astype(int)
        return df2
    return df

def show_single_run_timeseries(ticks_df: pd.DataFrame):
    """
    Muestra:
      - Ocupación total en el tiempo (por hora).
      - Llegadas vs salidas (por hora).
    """
    if ticks_df is None or ticks_df.empty:
        st.info("No hay datos de ticks para series temporales.")
        return

    if "time_min" not in ticks_df.columns and "time_hour" not in ticks_df.columns:
        st.info("No se encontró columna de tiempo ('time_min' o 'time_hour').")
        return

    df = ensure_time_hour(ticks_df)
    time_col = "time_hour"

    #Detectar columnas clave (ocupación, llegadas, salidas)
    col_occ = detectar_col(df, ["occupied", "occ", "ocupado"])
    col_arrivals = detectar_col(df, ["arrivals", "llegadas"])
    col_leaves = detectar_col(df, ["leaves", "salidas"])

    #Ocupación total en el tiempo
    if col_occ is not None:
        occ_ts = (
            df.groupby(time_col)[col_occ]
              .sum()
              .reset_index()
              .sort_values(time_col)
        )
        occ_ts = occ_ts.set_index(time_col)
        st.subheader("Ocupación total en el tiempo (por hora)")
        st.line_chart(occ_ts[[col_occ]])

    #Llegadas vs salidas
    if col_arrivals is not None and col_leaves is not None:
        flow_ts = (
            df.groupby(time_col)[[col_arrivals, col_leaves]]
              .sum()
              .reset_index()
              .sort_values(time_col)
        )
        flow_ts = flow_ts.set_index(time_col)
        st.subheader("Llegadas vs salidas (por hora)")
        st.line_chart(flow_ts[[col_arrivals, col_leaves]])

@st.cache_data(show_spinner=False)
def load_capacidades_geojson_wgs84(project_root: str):
    """
    Lee Capacidades.geojson (EPSG:9377) desde `project_root/src`,
    lo reproyecta a WGS84 y asegura property 'zone' = ID_hexa.
    Devuelve un dict GeoJSON listo para usar en pydeck.GeoJsonLayer.
    """
    base = Path(project_root).resolve()

    # Primero buscamos en /src, luego en el root por compatibilidad
    candidates = [
        base / "src" / "Capacidades.geojson",
        base / "Capacidades.geojson",
    ]
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            gj = json.load(f)
    except Exception as e:
        st.error(f"No pude leer Capacidades.geojson: {e}")
        return None

    tfm = Transformer.from_crs("EPSG:9377", "EPSG:4326", always_xy=True)

    for feat in gj.get("features", []):
        props = feat.get("properties", {}) or {}
        geom = feat.get("geometry", {}) or {}

        # Asegurar zone desde ID_hexa
        zid = props.get("zone", props.get("ID_hexa", props.get("id_hexa")))
        try:
            zid = int(float(zid))
        except Exception:
            zid = None
        props["zone"] = zid
        feat["properties"] = props

        # Reproyección
        gtype = geom.get("type")
        coords = geom.get("coordinates", [])

        if gtype == "MultiPolygon":
            new_mp = []
            for poly in coords:
                new_poly = []
                for ring in poly:
                    new_ring = []
                    for x, y in ring:
                        lon, lat = tfm.transform(x, y)
                        new_ring.append([lon, lat])
                    new_poly.append(new_ring)
                new_mp.append(new_poly)
            geom["coordinates"] = new_mp

        elif gtype == "Polygon":
            new_poly = []
            for ring in coords:
                new_ring = []
                for x, y in ring:
                    lon, lat = tfm.transform(x, y)
                    new_ring.append([lon, lat])
                new_poly.append(new_ring)
            geom["coordinates"] = new_poly

        feat["geometry"] = geom

    return gj

TIME_KEY_CANDIDATES = ("time_min", "time", "t")
WINDOW_START_MIN = 5 * 60   #05:00
WINDOW_END_MIN   = 21 * 60  #21:00

def draw_hex_map(ticks_df: pd.DataFrame, project_root: str):
    st.subheader("Mapa de hexágonos (Capacidades.geojson)")

    if ticks_df is None or ticks_df.empty:
        st.info("No hay datos de ticks; ejecuta la simulación primero.")
        return

    if "time_min" not in ticks_df.columns or "zone" not in ticks_df.columns:
        st.info("ticks_df debe tener columnas 'time_min' y 'zone' para dibujar el mapa.")
        return

    gj = load_capacidades_geojson_wgs84(project_root)
    if gj is None:
        st.info("No se encontró Capacidades.geojson en el project root. "
                )
        return

    #Toggle de comunas/corregimientos
    show_comunas = st.checkbox(
        "Mostrar comunas y corregimientos de Medellín",
        value=False
    )

    comunas_gj = None
    if show_comunas:
        comunas_gj = load_comunas_geojson(project_root)
        if comunas_gj is None:
            st.info("No se encontró 'Comunas_Corregimientos_Medellin.geojson' en el project root.")

    #Opciones de tiempo y métrica
    tvals = sorted(ticks_df["time_min"].unique())
    if not tvals:
        st.info("No hay valores de tiempo en ticks_df.")
        return

    labels = [minutes_to_hhmm(int(m)) for m in tvals]
    label_to_min = dict(zip(labels, tvals))

    col1, col2 = st.columns(2)
    with col1:
        t_label = st.select_slider(
            "Hora a visualizar",
            options=labels,
            value=labels[0],
        )
        t_sel = int(label_to_min[t_label])  #minuto real seleccionado

    with col2:
        metric_keys = ["occupied", "queue", "arrivals", "enters", "leaves"]
        metric_keys = [mk for mk in metric_keys if mk in ticks_df.columns]
        if not metric_keys:
            st.warning("No hay métricas numéricas esperadas en ticks_df.")
            return

        try:
            default_idx = metric_keys.index("occupied")
        except ValueError:
            default_idx = 0

        if "label_for_metric" in globals() and "invert_label_mapping" in globals():
            metric_labels = [label_for_metric(mk) for mk in metric_keys]
            selected_label = st.selectbox(
                "Métrica para color",
                metric_labels,
                index=default_idx,
            )
            inv = invert_label_mapping()
            metric_key = inv.get(selected_label, selected_label)
        else:
            metric_key = st.selectbox(
                "Métrica para color",
                metric_keys,
                index=default_idx,
            )

    if metric_key not in ticks_df.columns:
        st.warning(f"La métrica '{metric_key}' no existe en ticks_df.")
        return

    #valor por zona en ese minuto
    t_slice = (
        ticks_df[ticks_df["time_min"] == t_sel]
        .groupby("zone")[metric_key]
        .mean()
        .to_dict()
    )

    #asignar value/color a cada feature de hexágono
    vals = []
    for feat in gj.get("features", []):
        props = feat.get("properties", {}) or {}
        zid = props.get("zone")
        v = float(t_slice.get(zid, 0.0)) if zid is not None else 0.0
        props["value"] = v
        feat["properties"] = props
        vals.append(v)

    vmax = max(vals) if vals else 0.0
    if vmax <= 0:
        vmax = 1.0

    for feat in gj.get("features", []):
        v = float(feat["properties"].get("value", 0.0))
        ratio = max(0.0, min(1.0, v / vmax))
        #gradiente simple azul -> rojo
        r = int(30 + 225 * ratio)
        g = int(120 * (1.0 - ratio))
        b = int(200 * (1.0 - 0.5 * ratio))
        feat["properties"]["color"] = [r, g, b, 180]

    #centroides para centrar vista (desde hexágonos)
    lats, lons = [], []
    for feat in gj.get("features", []):
        geom = feat.get("geometry", {})
        gtype = geom.get("type")
        coords = geom.get("coordinates", [])
        if gtype == "Polygon":
            if coords:
                for lon, lat in coords[0]:
                    lats.append(lat); lons.append(lon)
        elif gtype == "MultiPolygon":
            if coords and coords[0] and coords[0][0]:
                for lon, lat in coords[0][0]:
                    lats.append(lat); lons.append(lon)

    if lats and lons:
        center_lat = sum(lats) / len(lats)
        center_lon = sum(lons) / len(lons)
    else:
        center_lat, center_lon = 6.2442, -75.5812  #Medellín

    #Capa de hexágonos
    hex_layer = pdk.Layer(
        "GeoJsonLayer",
        gj,
        pickable=True,
        stroked=True,
        filled=True,
        get_fill_color="properties.color",
        get_line_color=[60, 60, 60],
        line_width_min_pixels=0.5,
    )

    layers = [hex_layer]

    #Capa de comunas/corregimientos (contorno)
    if show_comunas and comunas_gj is not None:
        comunas_layer = pdk.Layer(
            "GeoJsonLayer",
            comunas_gj,
            pickable=True,
            stroked=True,
            filled=False,            #solo contorno
            get_line_color=[255, 255, 255],
            get_line_width=2,
            line_width_min_pixels=2,
            auto_highlight=True,
        )
        layers.append(comunas_layer)

    #Tooltip
    if "label_for_metric" in globals():
        metric_label = label_for_metric(metric_key)
    else:
        metric_label = metric_key

    hhmm = minutes_to_hhmm(t_sel)

    if show_comunas and comunas_gj is not None:
        tooltip_text = (
            "Zona {zone}\n"
            f"{metric_label} ({hhmm}): {{value}}\n"
            "Área: {nombre_area} (Comuna {comuna_id}, Sector {sector_id})"
        )
    else:
        tooltip_text = (
            "Zona {zone}\n"
            f"{metric_label} ({hhmm}): {{value}}"
        )

    deck = pdk.Deck(
        layers=layers,
        initial_view_state=pdk.ViewState(
            latitude=center_lat,
            longitude=center_lon,
            zoom=12,
            bearing=0,
            pitch=0,
        ),
        tooltip={"text": tooltip_text},
    )

    st.pydeck_chart(deck)

#Estado para batch
if "batch_result" not in st.session_state:
    st.session_state["batch_result"] = None

if batch_clicked:
    try:
        with st.spinner("Corriendo batch en memoria"):
            # 1) Ejecutar UNA simulación completa y guardar sus dataframes para KPIs, mapas, etc.
            ticks_df, agents_df, metrics, summary, exec_time = run_simulation_in_process(project_root)
            st.session_state["ticks_df"] = ticks_df
            st.session_state["agents_df"] = agents_df
            st.session_state["exec_time"] = exec_time

            # 2) Ejecutar el batch agregado (N corridas) para las gráficas de batch
            st.session_state["batch_result"] = run_batch_inline_subprocess(
                int(days_to_sim),
                project_root,
            )

        st.success("Batch completado.")
    except Exception as e:
        st.session_state["batch_result"] = None
        st.session_state["ticks_df"] = None
        st.session_state["agents_df"] = None
        st.session_state["exec_time"] = None
        st.error(f"Error en batch: {e}")

#Cargar data
ticks_df = st.session_state.get("ticks_df")
agents_df = st.session_state.get("agents_df")

if ticks_df is not None and not ticks_df.empty:
    st.markdown("---")
    draw_hex_map(ticks_df=ticks_df, project_root=project_root)

# if ticks_df is None or agents_df is None:
#     csv_ticks = read_csv_safely(output_ticks)
#     csv_agents = read_csv_safely(output_agents)
#     if ticks_df is None:
#         ticks_df = csv_ticks
#     if agents_df is None:
#         agents_df = csv_agents


#Batch charts
st.markdown("---")
st.header("Batch (05:00–21:00)")

batch_result = st.session_state.get("batch_result")
if not batch_result:
    st.caption("Configura 'Runs' arriba y pulsa **Simular batch**.")
else:
    labels = batch_result["time_labels"]
    per = batch_result["per_metric"] or {}
    raw_metrics = sorted(per.keys())
    metrics_avail = [
        mk for mk in raw_metrics
        if not (
            mk.startswith("arrivals_") or
            mk.startswith("wait_") or
            mk.startswith("park_")
        )
    ]

    if not metrics_avail:
        st.warning("No se detectaron métricas numéricas por tick.")
    else:
        default_idx = metrics_avail.index("occupied") if "occupied" in metrics_avail else 0

        metric_labels = [label_for_metric(mk) for mk in metrics_avail]
        selected_label = st.selectbox(
            "Métrica (batch)",
            options=metric_labels,
            index=default_idx,
        )

        inv = invert_label_mapping()
        metric_key = inv.get(selected_label, selected_label)

        series = per[metric_key]
        df_batch = pd.DataFrame({
            "time": labels,
            "Promedio": series["mean"],
            "P50": series["p50"],
            "P95": series["p95"],
        }).set_index("time")

        st.subheader(f"Agregación por tick: {label_for_metric(metric_key)}")
        st.line_chart(df_batch, height=420)

        if not per:
            st.warning("No hay métricas numéricas agregadas para mostrar llegadas y tiempos.")
        else:
            agg_options = {
                "Media": "mean",
                "Mediana (P50)": "p50",
                "P95": "p95",
                "Desv. estándar": "std",
            }

            col_arr, col_park, col_wait = st.columns(3)

            # Helper interno para dibujar una serie
            def _plot_metric_box(col, title, metric_prefix):
                with col:
                    st.markdown(f"**{title}**")

                    agg_label = st.selectbox(
                        "Vista",
                        list(agg_options.keys()),
                        index=0,
                        key=f"{metric_prefix}_agg_select",
                    )
                    agg_key = agg_options[agg_label]

                    # Construimos el nombre de la métrica según el tipo de vehículo
                    metric_key = f"{metric_prefix}_{veh_code}"

                    if metric_key not in per:
                        st.info(f"No se encontró la métrica '{metric_key}' en el resultado del batch.")
                        return

                    series_dict = per[metric_key]
                    if agg_key not in series_dict:
                        st.info(f"La métrica '{metric_key}' no tiene la vista '{agg_key}'.")
                        return

                    vals = series_dict[agg_key]
                    df_plot = pd.DataFrame({
                        "time": labels,
                        "valor": vals,
                    }).set_index("time")

                    st.line_chart(df_plot, height=280)

            # 1. Llegadas
            _plot_metric_box(
                col_arr,
                "Llegadas de vehículos por hora",
                "arrivals",
            )

            # 2. Tiempo estacionado
            _plot_metric_box(
                col_park,
                "Tiempo estacionado por agente (min)",
                "park_mean",  # usamos las series construidas en _build_agent_time_series
            )

            # 3. Tiempo de espera
            _plot_metric_box(
                col_wait,
                "Tiempo de espera antes de parquear (min)",
                "wait_mean",
            ) 

#KPIs
if ticks_df is not None and agents_df is not None:
    st.header("Métricas Generales")

    exec_time = st.session_state.get("exec_time")
    build_kpis(ticks_df, agents_df, exec_time)

    st.markdown("---")
    st.header("Series temporales (una simulación)")
    show_single_run_timeseries(ticks_df)

    st.markdown("---")
    #Mapa de calor
    draw_time_heatmap(ticks_df)

else:
    st.info("Escribe el número de días a simular y haz click en 'Simular batch' para correr la simulación.")

# #Descargas
# with col_dl1:
#     if ticks_df is not None:
#         csv_bytes = ticks_df.to_csv(index=False).encode("utf-8")
#         st.download_button(
#             "Descargar ticks.csv",
#             data=csv_bytes,
#             file_name="ticks.csv",
#             mime="text/csv"
#         )

# with col_dl2:
#     if agents_df is not None:
#         csv_bytes = agents_df.to_csv(index=False).encode("utf-8")
#         st.download_button(
#             "Descargar agents_ticks.csv",
#             data=csv_bytes,
#             file_name="agents_ticks.csv",
#             mime="text/csv"
#         )