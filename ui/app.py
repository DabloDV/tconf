# Ejecución: streamlit run ui/app.py

import json  # Lee y escribe estructuras tipo diccionario en formato JSON
import sys  # Administra rutas de importación y configuración del entorno
import importlib  # Carga módulos de forma dinámica
import time  # Maneja mediciones de tiempo y marcas temporales
from pathlib import Path  # Maneja rutas de archivos y carpetas
from typing import Optional, Dict, Any, Tuple, List  # Declara tipos para claridad y validación

import streamlit as st  # Construye la interfaz web y administra estado
import pandas as pd  # Manipula tablas de datos
import numpy as np  # Calcula arreglos numéricos y operaciones vectorizadas

# mapas
import pydeck as pdk  # Renderiza capas geográficas con WebGL
import plotly.express as px  # Grafica visualizaciones rápidas con Plotly
from pyproj import Transformer  # Transforma coordenadas entre sistemas de referencia

# autorefresh (fallback)
from streamlit_autorefresh import st_autorefresh  # Refresca la vista con intervalo fijo


# =========================
# Config
# =========================
st.set_page_config(
    page_title="TransConsult - Parking Simulator",  # Título de la pestaña del navegador
    page_icon="🅿️",  # Ícono de la pestaña
    layout="wide"  # Disposición de pantalla ancha
)

# =========================
# Labels
# =========================
METRIC_LABELS = {
    "occupied": "Ocupación",
    "queue": "Cola",
    "arrivals": "Llegadas",
    "enters": "Entradas",
    "leaves": "Salidas",
    "occ_Car": "Ocupación (Carro)",
    "occ_Motorbike": "Ocupación (Moto)",
    "occ_Bus": "Ocupación (Bus)",
    "occ_Truck": "Ocupación (Camión)",
    "occCLS_OffStreet": "Ocupación fuera de vía",
    "occCLS_Unregulated": "Ocupación en vía (ilegal)",
    "occCLS_ZER": "Ocupación en vía (ZER: Zona de Estacionamiento no Regulado)",
    "mean": "Promedio",
    "p50": "Percentil 50",
    "p95": "Percentil 95",
    "time_hour": "Hora",
    "occupied_pct": "Ocupación (%)",
}

def get_metric_options_from_ticks(df: pd.DataFrame) -> Tuple[List[str], List[str]]:
    """
    Devuelve (metric_keys, metric_labels) usando TODAS las columnas numéricas de ticks_df,
    excluyendo llaves estructurales.
    """
    if df is None or df.empty:
        return [], []

    metric_keys = [
        c for c in df.columns
        if pd.api.types.is_numeric_dtype(df[c])
        and c not in ("zone", "time_min", "time_hour")
    ]

    # orden estable: primero las que suelen interesar
    preferred = ["occupied", "queue", "arrivals", "enters", "leaves"]
    metric_keys = sorted(metric_keys, key=lambda x: (0, preferred.index(x)) if x in preferred else (1, x))

    metric_labels = [label_for_metric(mk) for mk in metric_keys]
    return metric_keys, metric_labels


def label_for_metric(key: str) -> str:
    # Traduce una clave interna a una etiqueta legible
    return METRIC_LABELS.get(key, key)

def invert_label_mapping():
    # Invierte el diccionario de etiquetas para mapear etiqueta a clave
    inv = {}
    for k, v in METRIC_LABELS.items():
        inv[v] = k
    return inv

# =========================
# Helpers
# =========================

@st.cache_data(show_spinner=False)
def load_zone_capacity(project_root: str) -> Dict[int, float]:
    gj = load_capacidades_geojson_wgs84(project_root)
    if gj is None:
        return {}

    cap_fields = [
        "cp_aut_fv",
        "cp_mot_fv",
        "cp_cam_fv",
        "cp_bus_fv",
        "cp_bic_fv",
        "cp_aut_vnr",
        "cp_aut_zer",
        "cp_mot_zer",
    ]

    out: Dict[int, float] = {}

    for feat in gj.get("features", []) or []:
        props = feat.get("properties", {}) or {}

        zid = props.get("ID_hexa")
        try:
            zid = int(zid) if zid is not None else None
        except Exception:
            zid = None
        if zid is None:
            continue

        total = 0.0
        has_any = False

        for k in cap_fields:
            v = props.get(k)
            try:
                v = float(v)
            except Exception:
                v = 0.0
            if v > 0:
                has_any = True
            total += v

        if not has_any or total <= 0:
            continue

        out[zid] = total

    return out


def minutes_to_hhmm(m: int) -> str:
    # Convierte minutos a formato HH:MM
    m = int(m)
    h = m // 60
    mm = m % 60
    return f"{h:02d}:{mm:02d}"

def color_from_ratio(ratio: float) -> Tuple[int, int, int, int]:
    # Convierte un valor normalizado [0,1] a un color RGBA
    ratio = max(0.0, min(1.0, float(ratio)))
    r = int(30 + 225 * ratio)
    g = int(120 * (1.0 - ratio))
    b = int(200 * (1.0 - 0.5 * ratio))
    return (r, g, b, 180)

def _legend_html(metric_label: str, vmax: float) -> str:
    # Construye HTML de leyenda con escala estable por métrica
    vmax = float(vmax) if vmax and vmax > 0 else 1.0
    stops = [0.0, 0.14, 0.28, 0.42, 0.56, 0.70, 0.84, 1.0]  # Puntos del gradiente
    css_stops = []
    for s in stops:
        r, g, b, _ = color_from_ratio(s)
        css_stops.append(f"rgb({r},{g},{b}) {int(s*100)}%")
    gradient = ", ".join(css_stops)

    ticks = [0.0, 0.25, 0.50, 0.75, 1.0]  # Marcas de referencia en porcentaje
    tick_rows = []
    for t in ticks:
        val = vmax * t
        tick_rows.append(
            f"<div style='display:flex; justify-content:space-between; gap:12px;'>"
            f"<span>{int(t*100)}%</span>"
            f"<span><b>{val:,.2f}</b></span>"
            f"</div>"
        )

    # Devuelve un bloque HTML autocontenido para render en Streamlit
    return f"""
    <div style="
        position: relative;
        width: 340px;
        margin-top: -10px;
        margin-bottom: 8px;
        padding: 12px 12px 10px 12px;
        background: rgba(20,20,20,0.70);
        border: 1px solid rgba(255,255,255,0.15);
        border-radius: 10px;
        backdrop-filter: blur(6px);
        color: #fff;
        font-size: 13px;
    ">
      <div style="display:flex; justify-content:space-between; align-items:baseline;">
        <div style="font-weight:700;">Leyenda</div>
        <div style="opacity:0.85;">{metric_label}</div>
      </div>

      <div style="
        margin-top: 10px;
        height: 14px;
        border-radius: 8px;
        border: 1px solid rgba(255,255,255,0.18);
        background: linear-gradient(90deg, {gradient});
      "></div>

      <div style="margin-top:10px; display:flex; justify-content:space-between; opacity:0.9;">
        <span>0</span>
        <span>{vmax:,.2f}</span>
      </div>

      <div style="margin-top:8px; opacity:0.95;">
        {''.join(tick_rows)}
      </div>

      <div style="margin-top:8px; opacity:0.75; font-size:12px;">
        Escala estable (máximo global del día para esta métrica).
      </div>
    </div>
    """

TIME_KEY_CANDIDATES = ("time_min", "time", "t")  # Posibles nombres de columna temporal
WINDOW_START_MIN = 5 * 60  # Inicio de ventana para agregaciones
WINDOW_END_MIN   = 21 * 60  # Fin de ventana para agregaciones


def find_gpkg_file(project_root: str) -> Path:
    """
    Busca el archivo GPKG único en el directorio src.
    
    Args:
        project_root: Ruta raíz del proyecto
        
    Returns:
        Path al archivo GPKG encontrado
        
    Raises:
        FileNotFoundError: Si no se encuentra ningún archivo GPKG
        ValueError: Si se encuentran múltiples archivos GPKG
    """
    src_dir = Path(project_root) / "src"
    
    if not src_dir.exists():
        raise FileNotFoundError(f"El directorio src no existe: {src_dir}")
    
    # Buscar todos los archivos .gpkg en src
    gpkg_files = list(src_dir.glob("*.gpkg"))
    
    if len(gpkg_files) == 0:
        raise FileNotFoundError(
            f"No se encontró ningún archivo GPKG en el directorio: {src_dir}"
        )
    
    if len(gpkg_files) > 1:
        file_list = "\n".join([f"  - {f.name}" for f in gpkg_files])
        raise ValueError(
            f"Se encontraron múltiples archivos GPKG en {src_dir}. "
            f"Debe haber exactamente uno. Archivos encontrados:\n{file_list}\n\n"
            f"Por favor, deja solo un archivo GPKG en el directorio src."
        )
    
    return gpkg_files[0]


# =========================
# Sidebar
# =========================
st.sidebar.title("Configuración")  # Encabezado del panel lateral
st.sidebar.caption("Parámetros para ejecutar la simulación.")  # Texto descriptivo

default_root = Path(__file__).resolve().parent.parent  # Ruta base del proyecto
project_root = st.sidebar.text_input(
    "Project root (main.py)",  # Entrada de ruta del proyecto
    value=str(default_root)
)

main_py = Path(project_root) / "main.py"  # Ruta al ejecutable principal
output_ticks = Path(project_root) / "ticks.csv"  # Ruta esperada de ticks
output_agents = Path(project_root) / "agents_ticks.csv"  # Ruta esperada de agentes

st.sidebar.markdown("Exportar")  # Sección informativa de exportación
st.sidebar.write("El simulador generará ticks.csv y agents_ticks.csv en la raíz del proyecto.")
st.sidebar.markdown("---")  # Separador visual

st.sidebar.markdown("---")
st.sidebar.subheader("Preprocesar Oferta/Demanda")
if st.sidebar.button("Preprocesar datos desde .gpkg"):
    st.session_state["run_preprocess"] = True

if st.session_state.get("run_preprocess", False):
    try:
        with st.spinner("Buscando archivo GPKG..."):
            # Buscar archivo GPKG dinámicamente
            gpkg_path = find_gpkg_file(project_root)
            st.info(f"Archivo GPKG encontrado: {gpkg_path.name}")
        
        with st.spinner("Preprocesando .gpkg..."):
            pr = str(Path(project_root).resolve())
            if pr not in sys.path:
                sys.path.insert(0, pr)
            # Luego hacer la importación
            from src.preprocess_gpkg import preprocess_gpkg

            proporciones_path = Path(project_root) / "src" / "proporciones_conductuales.csv"
            output_dir = Path(project_root) / "src"

            preprocess_gpkg(
                gpkg_path=gpkg_path,
                proporciones_path=proporciones_path,
                output_dir=output_dir,
                use_cache=True,
                force_reload=True,
                random_seed=42,
            )

        st.success(f"Preprocesamiento completado usando: {gpkg_path.name}")

    except Exception as e:
        st.error(f"Error en preprocesamiento: {e}")

    # Limpia la señal para no repetir
    st.session_state["run_preprocess"] = False


# =========================
# UI header
# =========================
st.title("Simulador de parqueaderos – Transconsult")  # Título principal

col_btn, col_days = st.columns([1, 2])  # Distribución horizontal de controles
with col_btn:
    st.write("")  # Espacio visual
    batch_clicked = st.button("Simular batch", type="primary")  # Botón de ejecución

with col_days:
    days_to_sim = st.number_input(
        "Días a simular",  # Cantidad de ejecuciones del lote
        min_value=1,
        max_value=500,
        value=1,
        step=1
    )

st.markdown("---")  # Separador visual
st.subheader("Métricas de llegadas y tiempos por tipo de vehículo")  # Sección de métricas por vehículo

veh_option_map = {
    "Total": "all",
    "Autos": "Car",
    "Motos": "Motorbike",
    "Camiones": "Truck",
    "Buses": "Bus",
}

veh_choice = st.selectbox(
    "Tipo de vehículo",  # Selector de agrupación por tipo
    list(veh_option_map.keys()),
    index=0,
)
veh_code = veh_option_map[veh_choice]  # Código interno de vehículo


# =========================
# Main runner
# =========================
@st.cache_resource(show_spinner=False)
def _get_main_module(project_root: str):
    # Carga main.py como módulo una sola vez por sesión
    pr = str(Path(project_root).resolve())
    if pr not in sys.path:
        sys.path.insert(0, pr)  # Agrega la ruta del proyecto para importación
    return importlib.import_module("main")

def run_simulation_in_process(project_root: str):
    # Ejecuta la simulación dentro del mismo proceso de Streamlit
    main_mod = _get_main_module(project_root)
    if not hasattr(main_mod, "run_simulation"):
        raise AttributeError("main.py does not define run_simulation(...)")
    run_sim = getattr(main_mod, "run_simulation")
    ticks_df, agents_df, metrics, summary, exec_time = run_sim(
        fill_until_end=True,  # Ejecuta hasta completar el horizonte
        export_csv=False,  # Evita escritura de archivos
    )
    return ticks_df, agents_df, metrics, summary, exec_time


# =========================
# Batch helpers
# =========================
def _build_agent_time_series(agents_df: pd.DataFrame, time_col: str) -> pd.DataFrame:
    """
    Series por tiempo (a nivel MINUTO):
      - arrivals_*  : conteo de agentes que "entran al sistema" en ese minuto (t_search; o primer tick como fallback)
      - wait_*      : stats del tiempo hasta parquear (t_park - t_search) agregados por t_park
      - park_*      : stats del tiempo estacionado (t_leave - t_park) agregados por t_park, si se puede inferir t_leave

    Nota:
      - arrivals_* se agrega por t_search (NO por t_park).
      - park_* queda NaN si no se puede inferir t_leave de forma consistente.
      - t_leave se infiere como el primer tick "done/leaving" >= t_park; si no existe, usa último tick observado (t_last).
    """
    if agents_df is None or agents_df.empty:
        return pd.DataFrame({time_col: []})

    if not {"agent_id", "time_min"}.issubset(agents_df.columns):
        return pd.DataFrame({time_col: []})

    df = agents_df.copy()

    # --- base: time ---
    df["time_min"] = pd.to_numeric(df["time_min"], errors="coerce")
    df = df.dropna(subset=["time_min"])
    df["time_min"] = df["time_min"].astype(int)

    # --- vehicle type (tolerante) ---
    veh_col = None
    for c in ["vehicle_type", "veh_type", "veh_class", "veh", "type"]:
        if c in df.columns:
            veh_col = c
            break
    df["vehicle_type"] = df[veh_col].astype(str) if veh_col else "all"

    # --- state (tolerante) ---
    state_col = "state" if "state" in df.columns else None
    if state_col:
        df["_state"] = df[state_col].astype(str).str.strip().str.lower()
    else:
        df["_state"] = ""

    # --- helpers de estado ---
    def _is_parked(s: str) -> bool:
        return ("park" in s) or (s in {"estacionado", "parqueado", "parked"})

    def _is_searching(s: str) -> bool:
        return ("search" in s) or (s in {"queue", "cola", "waiting", "wait", "buscar", "searching"})

    def _is_leaving(s: str) -> bool:
        return ("leave" in s) or ("exit" in s) or ("depart" in s) or ("left" in s) or ("gone" in s) or (s in {"salida", "saliendo"})

    def _is_done(s: str) -> bool:
        return ("done" in s) or (s in {"finalizado", "terminado", "completed"})

    # --- t_search: searching min; fallback: primer tick del agente ---
    if state_col:
        df_search = df[df["_state"].map(_is_searching)]
        if df_search.empty:
            t_search = df.groupby("agent_id")["time_min"].min()
        else:
            t_search = df_search.groupby("agent_id")["time_min"].min()
    else:
        t_search = df.groupby("agent_id")["time_min"].min()

    # --- t_park: primer tick parked ---
    if not state_col:
        return pd.DataFrame({time_col: []})

    df_park = df[df["_state"].map(_is_parked)]
    if df_park.empty:
        return pd.DataFrame({time_col: []})
    t_park = df_park.groupby("agent_id")["time_min"].min()

    # --- t_last: último tick observado (fallback universal) ---
    t_last = df.groupby("agent_id")["time_min"].max()

    # --- t_leave: primer done/leaving >= t_park; si no existe, t_last ---
    t_park_df = t_park.rename("t_park").reset_index()

    t_leave_series = None
    df_done = df[df["_state"].map(_is_done)][["agent_id", "time_min"]].copy()
    df_leave = df[df["_state"].map(_is_leaving)][["agent_id", "time_min"]].copy()

    cand = pd.concat([df_done, df_leave], ignore_index=True)
    if not cand.empty:
        cand = cand.merge(t_park_df, on="agent_id", how="inner")
        cand = cand[cand["time_min"] >= cand["t_park"]]
        if not cand.empty:
            t_leave_series = cand.groupby("agent_id")["time_min"].min()

    if t_leave_series is None:
        t_leave = t_last
    else:
        t_leave = t_leave_series.combine_first(t_last)

    # --- vehicle por agente (primer valor observado) ---
    veh_first = df.sort_values("time_min").groupby("agent_id")["vehicle_type"].first()

    # --- tabla por agente ---
    ag = pd.DataFrame({
        "agent_id": veh_first.index,
        "vehicle_type": veh_first.values,
    })

    ag = ag.merge(t_search.rename("t_search").reset_index(), on="agent_id", how="left")
    ag = ag.merge(t_park.rename("t_park").reset_index(), on="agent_id", how="inner")
    ag = ag.merge(t_leave.rename("t_leave").reset_index(), on="agent_id", how="left")

    ag["t_search"] = pd.to_numeric(ag["t_search"], errors="coerce")
    ag["t_park"] = pd.to_numeric(ag["t_park"], errors="coerce")
    ag["t_leave"] = pd.to_numeric(ag["t_leave"], errors="coerce")

    ag = ag.dropna(subset=["t_search", "t_park"])
    ag["t_search"] = ag["t_search"].astype(int)
    ag["t_park"] = ag["t_park"].astype(int)

    # wait siempre que haya park
    ag["wait_time"] = ag["t_park"] - ag["t_search"]
    ag.loc[ag["wait_time"] < 0, "wait_time"] = np.nan

    # park solo si leave válido y >= park
    ag["park_time"] = ag["t_leave"] - ag["t_park"]
    ag.loc[(ag["t_leave"].isna()) | (ag["park_time"] < 0), "park_time"] = np.nan

    # limpia agentes inválidos
    ag = ag.dropna(subset=["wait_time"])
    if ag.empty:
        return pd.DataFrame({time_col: []})

    # ---- agregaciones ----
    def _pct(x, q):
        x = np.asarray([v for v in x if pd.notna(v)], dtype=float)
        if x.size == 0:
            return np.nan
        return float(np.percentile(x, q))

    def _agg_arrivals(sub: pd.DataFrame, suffix: str) -> pd.DataFrame:
        if sub.empty:
            return pd.DataFrame({time_col: []})
        g = (
            sub.groupby("t_search")["agent_id"]
            .count()
            .reset_index()
            .rename(columns={"t_search": time_col, "agent_id": f"arrivals_{suffix}"})
        )
        return g

    def _agg_wait(sub: pd.DataFrame, suffix: str) -> pd.DataFrame:
        sub2 = sub.dropna(subset=["wait_time"])
        if sub2.empty:
            return pd.DataFrame({time_col: []})
        g = (
            sub2.groupby("t_park")
            .agg(
                **{
                    f"wait_mean_{suffix}": ("wait_time", "mean"),
                    f"wait_p50_{suffix}": ("wait_time", lambda x: _pct(x, 50)),
                    f"wait_p95_{suffix}": ("wait_time", lambda x: _pct(x, 95)),
                    f"wait_std_{suffix}": ("wait_time", "std"),
                }
            )
            .reset_index()
            .rename(columns={"t_park": time_col})
        )
        return g

    def _agg_park(sub: pd.DataFrame, suffix: str) -> pd.DataFrame:
        sub2 = sub.dropna(subset=["park_time"])
        if sub2.empty:
            return pd.DataFrame({time_col: []})
        g = (
            sub2.groupby("t_park")
            .agg(
                **{
                    f"park_mean_{suffix}": ("park_time", "mean"),
                    f"park_p50_{suffix}": ("park_time", lambda x: _pct(x, 50)),
                    f"park_p95_{suffix}": ("park_time", lambda x: _pct(x, 95)),
                    f"park_std_{suffix}": ("park_time", "std"),
                }
            )
            .reset_index()
            .rename(columns={"t_park": time_col})
        )
        return g

    def _build_for(sub: pd.DataFrame, suffix: str) -> List[pd.DataFrame]:
        return [
            _agg_arrivals(sub, suffix),
            _agg_wait(sub, suffix),
            _agg_park(sub, suffix),
        ]

    pieces: List[pd.DataFrame] = []
    pieces.extend(_build_for(ag, "all"))

    if ag["vehicle_type"].nunique() > 1:
        for vt in ["Car", "Motorbike", "Truck", "Bus"]:
            pieces.extend(_build_for(ag[ag["vehicle_type"] == vt], vt))

    pieces = [p for p in pieces if isinstance(p, pd.DataFrame) and not p.empty]
    if not pieces:
        return pd.DataFrame({time_col: []})

    from functools import reduce
    out = reduce(lambda left, right: pd.merge(left, right, on=time_col, how="outer"), pieces)

    # deja ordenado y consistente
    out[time_col] = pd.to_numeric(out[time_col], errors="coerce")
    out = out.dropna(subset=[time_col])
    out[time_col] = out[time_col].astype(int)

    return out.sort_values(time_col).reset_index(drop=True)

def _find_time_col(df: pd.DataFrame) -> str:
    # Detecta la columna temporal presente
    for c in TIME_KEY_CANDIDATES:
        if c in df.columns:
            return c
    raise ValueError("No time column found (expected one of time_min/time/t).")

def _aggregate_ticks_df_from_df(df: pd.DataFrame, time_col: str) -> pd.DataFrame:
    # Agrega ticks en la ventana de tiempo y suma columnas numéricas
    df = df.copy()
    df[time_col] = pd.to_numeric(df[time_col], errors="coerce")
    df = df[(df[time_col] >= WINDOW_START_MIN) & (df[time_col] <= WINDOW_END_MIN)]
    if df.empty:
        raise RuntimeError("No ticks within 05:00–21:00 window.")

    numeric_cols = [
        c for c in df.columns
        if pd.api.types.is_numeric_dtype(df[c]) and c not in ("zone", time_col)
    ]
    if not numeric_cols:
        raise RuntimeError("No numeric columns to aggregate in ticks_df.")

    agg = df.groupby(time_col, as_index=False)[numeric_cols].sum()
    return agg.sort_values(time_col).reset_index(drop=True)

def _align_series_to_timeline(
    run_df: pd.DataFrame,
    time_col: str,
    timeline: pd.Series,
    numeric_cols: List[str],
) -> pd.DataFrame:
    # Alinea un resultado a una línea de tiempo base y rellena por arrastre
    run_df = run_df.set_index(time_col).reindex(timeline)
    run_df[numeric_cols] = run_df[numeric_cols].ffill()
    return run_df.reset_index().rename(columns={"index": time_col})

def _process_simulation_data(ticks_df: pd.DataFrame, agents_df: pd.DataFrame, time_col: str) -> tuple:
    # Prepara datos agregados por tick y une métricas por agente
    if ticks_df is None or ticks_df.empty:
        raise RuntimeError("ticks_df vacío en _process_simulation_data.")

    agg_df = _aggregate_ticks_df_from_df(ticks_df, time_col)

    extra = _build_agent_time_series(agents_df, time_col)
    if isinstance(extra, pd.DataFrame) and not extra.empty:
        agg_df = agg_df.merge(extra, on=time_col, how="left")

    # Asegura columnas esperadas del bloque de "agentes" (aunque no existan datos)
    expected_cols = [
        "arrivals_all",
        "wait_mean_all", "wait_p50_all", "wait_p95_all", "wait_std_all",
        "park_mean_all", "park_p50_all", "park_p95_all", "park_std_all",
        # por tipo de vehículo
        "arrivals_Car", "arrivals_Motorbike", "arrivals_Truck", "arrivals_Bus",
        "wait_mean_Car", "wait_mean_Motorbike", "wait_mean_Truck", "wait_mean_Bus",
        "park_mean_Car", "park_mean_Motorbike", "park_mean_Truck", "park_mean_Bus",
    ]

    for c in expected_cols:
        if c not in agg_df.columns:
            # arrivals_* -> 0; tiempos -> NaN (para no falsear promedios)
            agg_df[c] = 0.0 if c.startswith("arrivals_") else np.nan

    summary = {}
    return agg_df, summary, time_col

def run_batch_inline_subprocess(n_runs: int, project_root: str) -> dict:
    # Ejecuta múltiples simulaciones y agrega métricas por instante
    n_runs = int(n_runs)
    if n_runs < 1:
        raise ValueError("n_runs debe ser >= 1")

    ticks_df_first, agents_df_first, _, summary_first, exec_time_first = run_simulation_in_process(project_root)
    if ticks_df_first is None or ticks_df_first.empty:
        raise RuntimeError("Primera simulación retornó ticks_df vacío.")

    time_col = _find_time_col(ticks_df_first)
    base_df, base_summary, _ = _process_simulation_data(ticks_df_first, agents_df_first, time_col)
    timeline = base_df[time_col]
    numeric_cols = [c for c in base_df.columns if c != time_col]

    values_by_metric = {mk: [[] for _ in range(len(timeline))] for mk in numeric_cols}  # Valores por métrica y tiempo
    # DEBUG: variación real por tick para una métrica clave
    probe = "occupied" if "occupied" in values_by_metric else list(values_by_metric.keys())[0]

    nz = []
    for i, vals in enumerate(values_by_metric[probe]):
        if len(vals) > 1:
            vmin, vmax = min(vals), max(vals)
            if vmax != vmin:
                nz.append((i, len(vals), vmin, vmax))

    st.write("DEBUG probe metric:", probe)
    st.write("Ticks con variación:", len(nz), "de", len(values_by_metric[probe]))
    if nz:
        st.write("Ejemplos:", nz[:10])
    else:
        st.write("NO hay variación. Todos los valores por tick son iguales o solo hay 1 muestra.")

    for i in range(len(timeline)):
        row = base_df.iloc[i]
        for mk in numeric_cols:
            values_by_metric[mk][i].append(float(row[mk]))

    summary_keys = []
    summary_values = {}
    if isinstance(base_summary, dict):
        for k, v in base_summary.items():
            if isinstance(v, (int, float)):
                summary_keys.append(k)
                summary_values[k] = [float(v)]

    progress = st.progress(1.0 / n_runs, text=f"Ejecutando batch (1/{n_runs})…")  # Barra de progreso
    for r in range(1, n_runs):
        ticks_df_run, agents_df_run, _, summary_i, _ = run_simulation_in_process(project_root)

        run_df, _, _ = _process_simulation_data(ticks_df_run, agents_df_run, time_col)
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

        progress.progress((r + 1) / n_runs, text=f"Ejecutando batch ({r + 1}/{n_runs})…")

    def _percentiles(vals, ps=(50, 95)):
        # Calcula percentiles por interpolación lineal en lista ordenada
        if not vals:
            return {f"p{p}": float("nan") for p in ps}
        vals_sorted = sorted(vals)
        n = len(vals_sorted)
        out = {}
        for p in ps:
            k = (p / 100.0) * (n - 1)
            f = int(np.floor(k))
            c = int(np.ceil(k))
            if f == c:
                out[f"p{p}"] = float(vals_sorted[f])
            else:
                d = k - f
                out[f"p{p}"] = float(vals_sorted[f] * (1 - d) + vals_sorted[c] * d)
        return out

    per_metric = {}
    for mk, series in values_by_metric.items():
        mean_list, p50_list, p95_list, std_list = [], [], [], []
        for vals in series:
            arr = np.asarray(vals, dtype=float)
            if arr.size > 0:
                # Media
                mu = float(np.mean(arr))
                mean_list.append(mu)

                # Percentiles
                p50_r = float(np.percentile(arr, 50)) if arr.size >= 1 else np.nan
                p95_r = float(np.percentile(arr, 95)) if arr.size >= 1 else np.nan
                p50_list.append(p50_r)
                p95_list.append(p95_r)

                # Desviación estándar
                if arr.size > 1:
                    # ddof=0 (poblacional) o ddof=1 (muestral). Usamos ddof=0 por defecto.
                    std_list.append(float(np.std(arr, ddof=0)))
                else:
                    # Con un solo valor, std se considera 0
                    std_list.append(0.0)
            else:
                mean_list.append(np.nan)
                p50_list.append(np.nan)
                p95_list.append(np.nan)
                std_list.append(np.nan)

        per_metric[mk] = {
            "mean": mean_list,
            "p50": p50_list,
            "p95": p95_list,
            "std": std_list,
        }

    summary_agg = {}
    for k, vals in summary_values.items():
        if vals:
            mu = float(np.mean(vals))
            pct = _percentiles(vals, ps=(50, 95))
            summary_agg[k] = {"mean": mu, "p50": pct["p50"], "p95": pct["p95"]}

    batch_result = {
        "time_labels": [minutes_to_hhmm(int(m)) for m in timeline],  # Etiquetas de tiempo del lote
        "per_metric": per_metric,  # Series agregadas por métrica
        "summary": summary_agg,  # Resumen agregado del lote
        "time_key": time_col,  # Nombre de la columna temporal
    }

    return {
        "batch_result": batch_result,
        "first_ticks_df": ticks_df_first,  # Datos de la primera corrida
        "first_agents_df": agents_df_first,  # Datos de agentes de la primera corrida
        "first_exec_time": exec_time_first,  # Tiempo de ejecución de la primera corrida
    }


# =========================
# GeoJSON loaders
# =========================

@st.cache_data(show_spinner=False)
def load_comunas_geojson(project_root: str):
    # Carga geojson de comunas y completa propiedades faltantes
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

        props["nombre_area"] = nombre or "Sin nombre"
        props["comuna_id"] = comuna or "-"

        feat["properties"] = props

    return gj

def normalize_comuna_id(x) -> Optional[str]:
    if x is None:
        return None
    s = str(x).strip()
    if not s:
        return None
    try:
        return str(int(float(s)))  # "01" -> "1", "1.0" -> "1"
    except Exception:
        return s

MEDELLIN_COMUNA_NAMES = {
    "1": "Popular",
    "2": "Santa Cruz",
    "3": "Manrique",
    "4": "Aranjuez",
    "5": "Castilla",
    "6": "Doce de Octubre",
    "7": "Robledo",
    "8": "Villa Hermosa",
    "9": "Buenos Aires",
    "10": "La Candelaria",
    "11": "Laureles-Estadio",
    "12": "La América",
    "13": "San Javier",
    "14": "El Poblado",
    "15": "Guayabal",
    "16": "Belén",
    "50": "San Sebastián de Palmitas",
    "60": "San Cristóbal",
    "70": "Altavista",
    "80": "San Antonio de Prado",
    "90": "Santa Elena",
}

@st.cache_data(show_spinner=False)
def load_comuna_id_to_name(project_root: str) -> Dict[str, str]:
    out: Dict[str, str] = {}

    gj = load_comunas_geojson(project_root)
    if gj is not None:
        for feat in gj.get("features", []) or []:
            props = feat.get("properties", {}) or {}

            cid = normalize_comuna_id(
                props.get("comuna_id") or props.get("comuna") or props.get("COD_COMUNA")
            )
            if not cid:
                continue

            name = (
                props.get("nombre_area")
                or props.get("nombre")
                or props.get("Nombre")
                or props.get("NOMBRE")
                or props.get("NOM_COMUNA")
            )
            if name is None:
                continue

            name = str(name).strip()
            if not name or name.lower() == "sin nombre":
                continue

            out[cid] = name

    # fallback seguro
    for k, v in MEDELLIN_COMUNA_NAMES.items():
        out.setdefault(str(k), v)

    return out


def format_comuna_label(comuna_id_raw, comuna_name: Optional[str]) -> str:
    cid = normalize_comuna_id(comuna_id_raw) or str(comuna_id_raw).strip()
    # 2 dígitos solo para presentación
    try:
        cid_fmt = f"{int(cid):02d}"
    except Exception:
        cid_fmt = cid

    name = (str(comuna_name).strip() if comuna_name else "")
    if name:
        return f"({cid_fmt} - {name})"
    return f"({cid_fmt})"



@st.cache_data(show_spinner=False)
def load_capacidades_geojson_wgs84(project_root: str):
    """
    Lee Capacidades.geojson (EPSG:9377) desde `project_root/src`,
    lo reproyecta a WGS84 y asegura properties:
      - zone       = identificador de hexágono
      - nombre_area= nombre de zona, si existe
      - comuna_id  = id o nombre de comuna si existe
    """
    base = Path(project_root).resolve()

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

    for feat in gj.get("features", []) or []:
        props = feat.get("properties", {}) or {}
        geom = feat.get("geometry", {}) or {}

        # identificador de zona
        zid = props.get("zone", props.get("ID_hexa", props.get("id_hexa")))
        try:
            zid = int(float(zid))
        except Exception:
            zid = None
        props["zone"] = zid

        # nombre de zona (si existe)
        nombre_cap = props.get("nombre") or props.get("Nombre") or props.get("nombre_zona") or props.get("zone_name")
        props["nombre_area"] = str(nombre_cap) if nombre_cap else f"Zona {zid}" if zid is not None else "Zona sin ID"

        # comuna (valor simple o id)
        comuna_val = props.get("comuna") or props.get("Comuna") or props.get("comuna_id") or props.get("COMUNA_ID")
        props["comuna_id"] = str(comuna_val) if comuna_val is not None else "Sin comuna"

        feat["properties"] = props

        # reproyección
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


# =========================
# Selector comunas
# =========================

def _detect_prop_key(props: dict, candidates: List[str]) -> Optional[str]:
    for k in candidates:
        if k in props:
            return k
    return None

@st.cache_data(show_spinner=False)
def load_zone_to_comuna(project_root: str) -> Dict[int, str]:
    gj = load_capacidades_geojson_wgs84(project_root)
    if gj is None:
        return {}

    out: Dict[int, str] = {}
    for feat in gj.get("features", []) or []:
        props = feat.get("properties", {}) or {}

        zid = props.get("ID_hexa")
        try:
            zid = int(zid) if zid is not None else None
        except Exception:
            zid = None
        if zid is None:
            continue

        comuna = props.get("comuna")
        if comuna is None:
            continue

        out[zid] = str(comuna)

    return out

# =========================
# KPIs / charts
# =========================
def compute_avg_search_to_park_minutes(agents_df: pd.DataFrame) -> Optional[float]:
    # Calcula promedio de minutos desde búsqueda hasta parqueo (tolerante a variantes de estado)
    if agents_df is None or agents_df.empty:
        return None

    if not {"agent_id", "time_min", "state"}.issubset(agents_df.columns):
        return None

    df = agents_df[["agent_id", "time_min", "state"]].dropna(subset=["agent_id", "time_min", "state"]).copy()

    df["time_min"] = pd.to_numeric(df["time_min"], errors="coerce")
    df = df.dropna(subset=["time_min"])
    df["time_min"] = df["time_min"].astype(int)

    # Normaliza state
    df["_state"] = df["state"].astype(str).str.strip().str.lower()

    def _is_searching(s: str) -> bool:
        return ("search" in s) or (s in {"queue", "cola", "waiting", "wait", "buscar", "searching"})

    def _is_parked(s: str) -> bool:
        return ("park" in s) or (s in {"estacionado", "parqueado", "parked"})

    # t_search: primer tick "searching"; fallback: primer tick del agente
    df_search = df[df["_state"].map(_is_searching)]
    if df_search.empty:
        t_search = df.groupby("agent_id")["time_min"].min()
    else:
        t_search = df_search.groupby("agent_id")["time_min"].min()

    # t_park: primer tick "parked" después de t_search
    df = df.merge(t_search.rename("t_search"), on="agent_id", how="left")
    df_park_after = df[df["_state"].map(_is_parked) & (df["time_min"] >= df["t_search"])]

    if df_park_after.empty:
        return None

    t_park = df_park_after.groupby("agent_id")["time_min"].min()

    common = t_search.index.intersection(t_park.index)
    if common.empty:
        return None

    deltas = t_park.loc[common] - t_search.loc[common]
    deltas = deltas[deltas >= 0]
    if deltas.empty:
        return None

    return float(deltas.mean())


def build_kpis(ticks_df: pd.DataFrame, agents_df: pd.DataFrame, exec_time: Optional[float]):
    # Construye indicadores generales del resultado
    total_ticks = int(ticks_df["time_min"].nunique()) if "time_min" in ticks_df.columns else None
    zones = ticks_df["zone"].nunique() if "zone" in ticks_df.columns else None
    total_agents = agents_df["agent_id"].nunique() if "agent_id" in agents_df.columns else None

    avg_agents_per_zone = None
    if "zone" in agents_df.columns and "agent_id" in agents_df.columns:
        agg = agents_df.groupby("zone")["agent_id"].nunique()
        if len(agg) > 0:
            avg_agents_per_zone = float(agg.mean())

    avg_occ = None
    if all(c in ticks_df.columns for c in ["zone", "occupied"]):
        avg_occ = float(ticks_df.groupby("zone")["occupied"].mean().mean())

    avg_search_to_park = compute_avg_search_to_park_minutes(agents_df)

    kpi_cols = st.columns(7)  # Distribución horizontal de indicadores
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
        st.metric("Tiempo prom. parqueo (min)", f"{avg_search_to_park:.1f}" if avg_search_to_park is not None else "—")

def detectar_col(df: pd.DataFrame, posibles) -> Optional[str]:
    # Detecta el primer nombre de columna que exista en el marco de datos
    for c in posibles:
        if c in df.columns:
            return c
    return None

def ensure_time_hour(df: pd.DataFrame) -> pd.DataFrame:
    # Agrega una columna de hora entera derivada de time_min
    if "time_hour" in df.columns:
        return df
    if "time_min" in df.columns:
        df2 = df.copy()
        df2["time_hour"] = (df2["time_min"].astype(float) // 60).astype(int)
        return df2
    return df

def show_single_run_timeseries(ticks_df: pd.DataFrame, project_root: str):
    # Grafica series por hora a partir de una simulación (ARREGLADO: stocks vs flujos)
    if ticks_df is None or ticks_df.empty:
        st.info("No hay datos de ticks para series temporales.")
        return

    if "time_min" not in ticks_df.columns and "time_hour" not in ticks_df.columns:
        st.info("No se encontró columna de tiempo ('time_min' o 'time_hour').")
        return

    # 1) Preparación base
    df = ensure_time_hour(ticks_df)
    time_col = "time_hour"

    # 2) Selector de vista
    view_mode = st.selectbox(
        "Vista",
        ["Total", "Por comuna"],
        index=0,
        key="ts_view_mode_single_run",
    )

    # 3) Dropdown de métricas
    metric_keys, metric_labels = get_metric_options_from_ticks(df)
    if not metric_keys:
        st.info("No hay métricas numéricas para mostrar.")
        return

    default_key = "occupied" if "occupied" in metric_keys else metric_keys[0]
    default_idx = metric_keys.index(default_key)

    selected_label = st.selectbox(
        "Métrica",
        options=metric_labels,
        index=default_idx,
        key="ts_metric_select_single_run",
    )

    inv = invert_label_mapping()
    metric_key = inv.get(selected_label, selected_label)
    if metric_key not in metric_keys:
        metric_key = default_key

    if metric_key not in df.columns:
        st.warning(f"La métrica '{metric_key}' no existe en ticks_df.")
        return

    # --- Clasificación: STOCK vs FLUJO ---
    # Stocks: valores "en un instante" que NO se deben sumar 60 veces dentro de la hora
    def _is_stock_metric(mk: str) -> bool:
        if mk in {"occupied", "queue", "occupied_pct"}:
            return True
        if mk.startswith("occ_") or mk.startswith("occCLS_"):
            return True
        return False

    is_stock = _is_stock_metric(metric_key)

    # --- Agregación horaria correcta ---
    # Base mínima: por zona y hora, promediamos (stocks) o sumamos (flujos) en los minutos de esa hora.
    group_keys_zone_hour = ["zone", time_col]

    if "zone" not in df.columns:
        st.warning("ticks_df no tiene columna 'zone'; no puedo agrupar correctamente.")
        return

    if is_stock:
        # promedio por zona dentro de la hora (evita multiplicar por 60)
        by_zone_hour = (
            df.groupby(group_keys_zone_hour, as_index=False)[metric_key]
              .mean()
        )
    else:
        # flujo: suma por zona dentro de la hora
        by_zone_hour = (
            df.groupby(group_keys_zone_hour, as_index=False)[metric_key]
              .sum()
        )

    # 4) TOTAL
    if view_mode == "Total":
        # Total ciudad por hora: suma entre zonas (para stocks da "ocupación total promedio en esa hora")
        ts = (
            by_zone_hour.groupby(time_col, as_index=False)[metric_key]
                       .sum()
                       .sort_values(time_col)
                       .set_index(time_col)
        )
        st.subheader(f"{label_for_metric(metric_key)} total en el tiempo (por hora)")
        st.line_chart(ts[[metric_key]])
        return

    # 5) POR COMUNA (con nombres: "(## - Nombre)")
    zone_to_comuna = load_zone_to_comuna(project_root)          # zid -> "1"/"01"/"1.0"...
    comuna_id_to_name = load_comuna_id_to_name(project_root)    # "1" -> "Popular", ...

    # OJO: aquí df2 SIEMPRE se define
    df2 = by_zone_hour.copy()

    df2["comuna_id_raw"] = df2["zone"].map(zone_to_comuna)
    df2["comuna_id"] = df2["comuna_id_raw"].map(normalize_comuna_id)

    df2.loc[df2["comuna_id"].isna() | (df2["comuna_id"].astype(str).str.strip() == ""), "comuna_id"] = "Sin comuna"

    def _to_label(cid: str) -> str:
        if cid == "Sin comuna":
            return "Sin comuna"
        name = comuna_id_to_name.get(str(cid))
        return format_comuna_label(cid, name)

    df2["comuna"] = df2["comuna_id"].map(_to_label)

    def _sort_key(lbl: str):
        if lbl == "Sin comuna":
            return (1, 9999, lbl)
        try:
            num = int(lbl.split(" - ")[0].replace("(", "").replace(")", "").strip())
            return (0, num, lbl)
        except Exception:
            return (0, 9998, lbl)

    comunas = sorted(df2["comuna"].unique().tolist(), key=_sort_key)

    selected_comuna = st.selectbox(
        "Comuna (opcional)",
        ["(Todas)"] + comunas,
        index=0,
        key="ts_comuna_filter_select_single_run",
    )

    if selected_comuna != "(Todas)":
        df2 = df2[df2["comuna"] == selected_comuna]

    grouped = (
        df2.groupby(["comuna", time_col], as_index=False)[metric_key]
        .sum()
    )

    ts_com = (
        grouped.pivot(index=time_col, columns="comuna", values=metric_key)
            .fillna(0)
            .sort_index()
    )

    st.subheader(f"{label_for_metric(metric_key)} por comuna en el tiempo (por hora)")
    import altair as alt

    df_long = (
        ts_com.reset_index()
            .melt(id_vars=[time_col], var_name="comuna", value_name="value")
    )

    # fuerza hora numérica (0..23)
    df_long["Hora"] = pd.to_numeric(df_long[time_col], errors="coerce")
    df_long = df_long.dropna(subset=["Hora"])
    df_long["Hora"] = df_long["Hora"].astype(int)

    nearest = alt.selection_point(
        fields=["Hora"],
        nearest=True,
        on="mouseover",
        empty=False,
        clear="mouseout",
    )

    base = alt.Chart(df_long).encode(
        x=alt.X("Hora:Q", title="Hora", axis=alt.Axis(tickMinStep=1, format="d")),
        color=alt.Color(
            "comuna:N",
            title="Comuna",
            legend=alt.Legend(orient="bottom", columns=2),
        ),
    )

    lines = base.mark_line().encode(
        y=alt.Y("value:Q", title="Número"),
    )

    # puntos invisibles para “agarrar” mejor el hover
    points = base.mark_circle(size=140, opacity=0).encode(
        y="value:Q",
    )

    tooltips = alt.Chart(df_long).mark_rule().encode(
        x="Hora:Q",
        opacity=alt.condition(nearest, alt.value(0.35), alt.value(0)),
        tooltip=[
            alt.Tooltip("Hora:Q", title="Hora", format="d"),
            alt.Tooltip("value:Q", title="Número"),
            alt.Tooltip("comuna:N", title="Comuna"),
        ],
    ).add_params(nearest)

    chart = (lines + points + tooltips).properties(height=420)

    st.altair_chart(chart, use_container_width=True)
    
    return


# =========================
# Hex map (OPTIMIZADO + leyenda estable)
# - Precomputamos pivots por métrica y tiempos.
# - Calculamos vmax GLOBAL por métrica (estable).
# - Reutilizamos un geojson mutable en session_state (sin deep copy por frame).
# =========================
def _build_map_cache(
    ticks_df: pd.DataFrame,
    gj_base: dict,
    metric_keys: List[str],
    step: int,
) -> Dict[str, Any]:
    # Construye y cachea estructuras derivadas para el mapa
    sig = (
        int(len(ticks_df)),
        tuple(ticks_df.columns),
        int(pd.to_numeric(ticks_df["time_min"], errors="coerce").dropna().min()) if "time_min" in ticks_df.columns else -1,
        int(pd.to_numeric(ticks_df["time_min"], errors="coerce").dropna().max()) if "time_min" in ticks_df.columns else -1,
    )

    existing = st.session_state.get("map_cache")
    if existing and existing.get("sig") == sig:
        return existing  # Reutiliza caché cuando la firma coincide

    df_tm = ticks_df[["time_min", "zone"] + metric_keys].copy()
    df_tm["time_min"] = pd.to_numeric(df_tm["time_min"], errors="coerce").fillna(-1).astype(int)
    df_tm["zone"] = pd.to_numeric(df_tm["zone"], errors="coerce").fillna(-1).astype(int)

    tvals_all = sorted(df_tm["time_min"].unique().tolist())
    tvals_all = [t for t in tvals_all if t >= 0]
    if not tvals_all:
        raise RuntimeError("No hay valores de tiempo en ticks_df.")

    tmin = int(min(tvals_all))
    tmax = int(max(tvals_all))
    start = tmin - (tmin % step)
    frames = list(range(start, tmax + 1, step))
    frame_labels = [minutes_to_hhmm(m) for m in frames]

    tvals_arr = np.array(tvals_all, dtype=np.int32)
    nearest_by_frame: Dict[int, int] = {}
    for fm in frames:
        idx = int(np.argmin(np.abs(tvals_arr - int(fm))))
        nearest_by_frame[int(fm)] = int(tvals_arr[idx])

    zones_geo = []
    features = gj_base.get("features", []) or []
    for feat in features:
        props = feat.get("properties", {}) or {}
        zid = props.get("zone")
        zones_geo.append(zid if zid is not None else -1)
    zones_geo = [int(z) if z is not None else -1 for z in zones_geo]

    pivots: Dict[str, pd.DataFrame] = {}
    global_max: Dict[str, float] = {}
    for mk in metric_keys:
        pvt = df_tm.pivot_table(
            index="zone",
            columns="time_min",
            values=mk,
            aggfunc="mean",
            fill_value=0.0,
        )
        pvt = pvt.reindex(index=pd.Index(zones_geo, name="zone"), fill_value=0.0)
        pivots[mk] = pvt

        vmax = float(np.nanmax(pvt.values)) if pvt.size else 0.0
        global_max[mk] = vmax if vmax > 0 else 1.0

    lats, lons = [], []
    for feat in features:
        geom = feat.get("geometry", {}) or {}
        gtype = geom.get("type")
        coords = geom.get("coordinates", [])
        if gtype == "Polygon" and coords:
            for lon, lat in coords[0]:
                lats.append(lat); lons.append(lon)
        elif gtype == "MultiPolygon" and coords and coords[0] and coords[0][0]:
            for lon, lat in coords[0][0]:
                lats.append(lat); lons.append(lon)
    if lats and lons:
        center_lat = float(sum(lats) / len(lats))
        center_lon = float(sum(lons) / len(lons))
    else:
        center_lat, center_lon = 6.2442, -75.5812

    gj_mut = json.loads(json.dumps(gj_base))  # Copia de trabajo del geojson

    cache = {
        "sig": sig,
        "df_tm": df_tm,
        "tvals_all": tvals_all,
        "frames": frames,
        "frame_labels": frame_labels,
        "nearest_by_frame": nearest_by_frame,
        "zones_geo": zones_geo,
        "pivots": pivots,
        "global_max": global_max,
        "center": (center_lat, center_lon),
        "gj_mut": gj_mut,
    }
    st.session_state["map_cache"] = cache
    return cache


def draw_hex_map(ticks_df: pd.DataFrame, project_root: str):
    # Dibuja el mapa por zonas con color según métrica y tiempo
    st.subheader("Mapa de hexágonos (Capacidades.geojson)")

    if ticks_df is None or ticks_df.empty:
        st.info("No hay datos de ticks; ejecuta la simulación primero.")
        return

    if "time_min" not in ticks_df.columns or "zone" not in ticks_df.columns:
        st.info("ticks_df debe tener columnas 'time_min' y 'zone' para dibujar el mapa.")
        return

    gj_base = load_capacidades_geojson_wgs84(project_root)
    if gj_base is None:
        st.info("No se encontró Capacidades.geojson en el project root.")
        return

    # Toggle comunas (opcional)
    show_comunas = st.checkbox(
        "Mostrar comunas y corregimientos de Medellín",
        value=False,
        key="map_show_comunas",
    )
    comunas_gj = None
    if show_comunas:
        comunas_gj = load_comunas_geojson(project_root)
        if comunas_gj is None:
            st.info("No se encontró 'Comunas_Corregimientos_Medellin.geojson' en el project root.")

    tvals_all = sorted(pd.to_numeric(ticks_df["time_min"], errors="coerce").dropna().astype(int).unique())
    if not tvals_all:
        st.info("No hay valores de tiempo en ticks_df.")
        return

    # === IMPORTANTE: 1 HORA POR FRAME ===
    step_minutes = 60
    tmin = int(min(tvals_all))
    tmax = int(max(tvals_all))
    start = tmin - (tmin % step_minutes)
    frames = list(range(start, tmax + 1, step_minutes))
    frame_labels = [minutes_to_hhmm(m) for m in frames]
    label_to_frame = dict(zip(frame_labels, frames))

    # ===== session state defaults =====
    st.session_state.setdefault("map_playback_mode", False)
    st.session_state.setdefault("map_playing", False)
    st.session_state.setdefault("map_frame_idx", 0)

    st.session_state.setdefault("map_last_step_ts", time.perf_counter())
    st.session_state.setdefault("map_step_seconds", 1.0)

    st.session_state.setdefault("map_show_legend", True)
    st.session_state.setdefault("map_legend_metric_last", None)

    # GeoJSON mutable + centro del mapa
    if st.session_state.get("_map_gj_mut_sig") != id(gj_base):
        st.session_state["_map_gj_mut"] = json.loads(json.dumps(gj_base))
        st.session_state["_map_gj_mut_sig"] = id(gj_base)

    gj_mut = st.session_state["_map_gj_mut"]

    if "_map_center" not in st.session_state:
        lats, lons = [], []
        for feat in gj_base.get("features", []) or []:
            geom = feat.get("geometry", {}) or {}
            gtype = geom.get("type")
            coords = geom.get("coordinates", [])
            if gtype == "Polygon" and coords:
                for lon, lat in coords[0]:
                    lats.append(lat)
                    lons.append(lon)
            elif gtype == "MultiPolygon" and coords and coords[0] and coords[0][0]:
                for lon, lat in coords[0][0]:
                    lats.append(lat)
                    lons.append(lon)
        if lats and lons:
            st.session_state["_map_center"] = (sum(lats) / len(lats), sum(lons) / len(lons))
        else:
            st.session_state["_map_center"] = (6.2442, -75.5812)

    center_lat, center_lon = st.session_state["_map_center"]

    metric_candidates = [mk for mk in ["occupied", "queue", "arrivals", "enters", "leaves"] if mk in ticks_df.columns]
    if not metric_candidates:
        st.warning("No hay métricas numéricas esperadas en ticks_df.")
        return

    zone_capacity = load_zone_capacity(project_root)

    view_mode = st.selectbox(
        "Modo",
        ["Valores", "Porcentual"],
        index=0,
        key="map_view_mode",
    )

    st.session_state.setdefault(
        "map_base_metric_key",
        "occupied" if "occupied" in metric_candidates else metric_candidates[0],
    )

    # ========= PRE-CARGA LIVIANA =========
    df_cache_sig = (id(ticks_df), tuple(ticks_df.columns), tuple(metric_candidates), view_mode)
    if st.session_state.get("_map_df_tm_cache_sig") != df_cache_sig:
        df_tm = ticks_df[["time_min", "zone"] + metric_candidates].copy()
        df_tm["time_min"] = pd.to_numeric(df_tm["time_min"], errors="coerce").fillna(-1).astype(int)
        df_tm["zone"] = pd.to_numeric(df_tm["zone"], errors="coerce").fillna(-1).astype(int)

        if view_mode == "Porcentual":
            vmax_total = {}
            for mk in metric_candidates:
                vmax = float(pd.to_numeric(df_tm[mk], errors="coerce").fillna(0.0).max())
                vmax_total[mk] = vmax if vmax > 0 else 1.0
            st.session_state["_map_vmax_total_for_pct"] = vmax_total

            for mk in metric_candidates:
                if mk == "occupied" and zone_capacity:
                    cap_series = df_tm["zone"].map(zone_capacity)
                    cap_series = pd.to_numeric(cap_series, errors="coerce").astype(float)
                    denom = cap_series.replace([0.0, np.nan], np.nan)
                    df_tm[f"{mk}_pct"] = (
                        pd.to_numeric(df_tm[mk], errors="coerce").fillna(0.0) / denom
                    ).fillna(0.0)
                else:
                    denom = float(vmax_total.get(mk, 1.0))
                    df_tm[f"{mk}_pct"] = (
                        pd.to_numeric(df_tm[mk], errors="coerce").fillna(0.0) / denom
                    ) if denom else 0.0

        st.session_state["_map_df_tm"] = df_tm
        st.session_state["_map_df_tm_cache_sig"] = df_cache_sig
    else:
        df_tm = st.session_state["_map_df_tm"]

    # vmax para leyenda estable
    vmax_sig = (id(ticks_df), tuple(metric_candidates), view_mode)
    if st.session_state.get("_map_vmax_sig") != vmax_sig:
        vmax_by_metric = {}
        if view_mode == "Porcentual":
            for mk in metric_candidates:
                vmax_by_metric[mk] = 100.0
        else:
            for mk in metric_candidates:
                vmax = float(pd.to_numeric(df_tm[mk], errors="coerce").fillna(0.0).max())
                vmax_by_metric[mk] = vmax if vmax > 0 else 1.0

        st.session_state["_map_vmax_by_metric"] = vmax_by_metric
        st.session_state["_map_vmax_sig"] = vmax_sig
    else:
        vmax_by_metric = st.session_state["_map_vmax_by_metric"]

    # ========= CONTROLES =========
    colA, colB, colC, colD, colE = st.columns([1.2, 1.6, 2.4, 2.6, 1.2])

    with colA:
        prev_mode = st.session_state["map_playback_mode"]
        st.session_state["map_playback_mode"] = st.toggle(
            "Reproducción",
            value=st.session_state["map_playback_mode"],
            key="map_playback_toggle",
        )
        if st.session_state["map_playback_mode"] != prev_mode:
            st.session_state["map_last_step_ts"] = time.perf_counter()
            if not st.session_state["map_playback_mode"]:
                st.session_state["map_playing"] = False

    with colB:
        if st.session_state["map_playback_mode"]:
            if st.button("▶️ Iniciar / Pausar", type="secondary", key="map_play_pause"):
                st.session_state["map_playing"] = not st.session_state["map_playing"]
                st.session_state["map_last_step_ts"] = time.perf_counter()
        else:
            st.session_state["map_playing"] = False

        if st.button("⏮ Reset", key="map_reset"):
            st.session_state["map_frame_idx"] = 0
            st.session_state["map_playing"] = False
            st.session_state["map_last_step_ts"] = time.perf_counter()

    with colC:
        if st.session_state["map_frame_idx"] >= len(frame_labels):
            st.session_state["map_frame_idx"] = 0

        if st.session_state["map_playback_mode"]:
            # En reproducción: ocultar slider, título y hora.
            pass
        else:
            prev_idx = int(st.session_state["map_frame_idx"])
            selected_label = st.select_slider(
                "Hora a visualizar",
                options=frame_labels,
                value=frame_labels[st.session_state["map_frame_idx"]],
                key="map_time_slider",
            )
            new_idx = frame_labels.index(selected_label)
            st.session_state["map_frame_idx"] = new_idx
            if new_idx != prev_idx:
                st.session_state["map_last_step_ts"] = time.perf_counter()

    with colD:
        base_keys = metric_candidates
        default_key = st.session_state.get("map_base_metric_key", base_keys[0])
        if default_key not in base_keys:
            default_key = base_keys[0]

        metric_labels = [label_for_metric(mk) for mk in base_keys]
        default_idx = base_keys.index(default_key)

        selected_metric_label = st.selectbox(
            "Métrica para color",
            metric_labels,
            index=default_idx,
            key="map_metric_select",
        )
        inv = invert_label_mapping()
        st.session_state["map_base_metric_key"] = inv.get(selected_metric_label, selected_metric_label)

    with colE:
        st.session_state["map_show_legend"] = st.checkbox(
            "Leyenda",
            value=st.session_state["map_show_legend"],
            key="map_legend_toggle",
        )

    base_metric_key = st.session_state["map_base_metric_key"]
    metric_key = f"{base_metric_key}_pct" if view_mode == "Porcentual" else base_metric_key
    vmax = float(vmax_by_metric.get(base_metric_key, 100.0 if view_mode == "Porcentual" else 1.0))
    metric_label = label_for_metric(base_metric_key) + (" (%)" if view_mode == "Porcentual" else "")

    map_slot = st.empty()
    below_slot = st.empty()

    @st.fragment(run_every="1000ms")
    def _map_fragment():
        now_ts = time.perf_counter()
        if st.session_state["map_playback_mode"] and st.session_state["map_playing"]:
            dt = now_ts - st.session_state["map_last_step_ts"]
            if dt >= st.session_state["map_step_seconds"]:
                if st.session_state["map_frame_idx"] < len(frame_labels) - 1:
                    st.session_state["map_frame_idx"] += 1
                else:
                    st.session_state["map_playing"] = False
                st.session_state["map_last_step_ts"] = now_ts

        frame_min = int(label_to_frame[frame_labels[st.session_state["map_frame_idx"]]])
        t_sel = int(min(tvals_all, key=lambda x: abs(int(x) - frame_min)))

        df_slice = df_tm[df_tm["time_min"] == t_sel]
        if metric_key not in df_slice.columns:
            t_slice = {}
        else:
            t_slice = df_slice.groupby("zone")[metric_key].mean().to_dict()

        feats = gj_mut.get("features", []) or []
        for feat in feats:
            props = feat.get("properties", {}) or {}
            zid = props.get("zone")
            zid_int = int(zid) if zid is not None else -1
            v = float(t_slice.get(zid_int, 0.0))

            if view_mode == "Porcentual":
                pct = v * 100.0
                props["value"] = pct
                props["value_fmt"] = f"{pct:.1f}%"
                ratio = max(0.0, min(1.0, v))
            else:
                props["value"] = v
                props["value_fmt"] = f"{int(round(v))}"
                ratio = (v / vmax) if vmax else 0.0

            r, g, b, a = color_from_ratio(ratio)
            props["color"] = [r, g, b, a]
            feat["properties"] = props

        is_playback = st.session_state["map_playback_mode"] and st.session_state["map_playing"]

        hex_layer = pdk.Layer(
            "GeoJsonLayer",
            gj_mut,
            pickable=not is_playback,
            auto_highlight=not is_playback,
            stroked=not is_playback,
            filled=True,
            get_fill_color="properties.color",
            get_line_color=[60, 60, 60],
            line_width_min_pixels=0.0,
        )

        layers = [hex_layer]

        if show_comunas and comunas_gj is not None and (not is_playback):
            comunas_layer = pdk.Layer(
                "GeoJsonLayer",
                comunas_gj,
                pickable=True,
                stroked=True,
                filled=False,
                get_line_color=[255, 255, 255],
                line_width_min_pixels=2,
                auto_highlight=True,
            )
            layers.append(comunas_layer)

        tooltip = None
        if not is_playback:
            hhmm = minutes_to_hhmm(t_sel)
            if show_comunas and comunas_gj is not None:
                tooltip_text = (
                    "Zona {zone}\n"
                    f"{metric_label} ({hhmm}): {{value_fmt}}\n"
                    "Área: {nombre_area} (Comuna {comuna_id})"
                )
            else:
                tooltip_text = (
                    "Zona {zone}\n"
                    f"{metric_label} ({hhmm}): {{value_fmt}}"
                )
            tooltip = {"text": tooltip_text}

        deck = pdk.Deck(
            layers=layers,
            initial_view_state=pdk.ViewState(
                latitude=center_lat,
                longitude=center_lon,
                zoom=12,
                bearing=0,
                pitch=0,
            ),
            tooltip=tooltip,
        )

        # --- MAPA PRIMERO ---
        map_slot.pydeck_chart(deck, use_container_width=True)

        # --- DEBAJO: hora (izq) + leyenda (der) ---
        with below_slot.container():
            col_time, col_leg = st.columns([1, 3], gap="large")

            with col_time:
                if not st.session_state["map_playback_mode"]:
                    st.markdown(f"### 🕒 {minutes_to_hhmm(t_sel)}")

            with col_leg:
                if st.session_state["map_show_legend"]:
                    st.markdown(_legend_html(metric_label, vmax), unsafe_allow_html=True)

    _map_fragment()



# =========================
# Estado batch
# =========================
if "batch_result" not in st.session_state:
    st.session_state["batch_result"] = None  # Estado inicial del resultado del lote

if batch_clicked:
    try:
        with st.spinner("Corriendo batch en memoria"):
            n_runs = int(days_to_sim)
            batch_output = run_batch_inline_subprocess(n_runs, project_root)

            st.session_state["batch_result"] = batch_output["batch_result"]  # Guarda resultado agregado
            st.session_state["ticks_df"] = batch_output["first_ticks_df"]  # Guarda ticks de referencia
            st.session_state["agents_df"] = batch_output["first_agents_df"]  # Guarda agentes de referencia
            st.session_state["exec_time"] = batch_output["first_exec_time"]  # Guarda duración de referencia

        st.success("Batch completado.")
        
        # --- INICIO: EXPORTAR CSV (auto-guardado + descarga) ---

        ticks_df = st.session_state.get("ticks_df")
        agents_df = st.session_state.get("agents_df")

        if ticks_df is not None and isinstance(ticks_df, pd.DataFrame) and not ticks_df.empty:
            # 1) Guardado automático en disco (en project_root)
            try:
                save_path_ticks = Path(project_root) / "ticks_salida_dj.csv"
                ticks_df.to_csv(save_path_ticks, index=False)
            except Exception as e:
                st.warning(f"No se pudo guardar ticks en disco: {e}")
                save_path_ticks = None
        else:
            save_path_ticks = None

        if agents_df is not None and isinstance(agents_df, pd.DataFrame) and not agents_df.empty:
            try:
                save_path_agents = Path(project_root) / "agents_salida_dj.csv"
                agents_df.to_csv(save_path_agents, index=False)
            except Exception as e:
                st.warning(f"No se pudo guardar agents en disco: {e}")
                save_path_agents = None
        else:
            save_path_agents = None

        if save_path_ticks or save_path_agents:
            msg_lines = ["✅ Archivos guardados automáticamente en:"]
            if save_path_ticks:
                msg_lines.append(f"- {save_path_ticks}")
            if save_path_agents:
                msg_lines.append(f"- {save_path_agents}")
            st.info("\n".join(msg_lines))

        # 2) Botones de descarga manual
        col_d1, col_d2 = st.columns(2)

        with col_d1:
            if ticks_df is not None and isinstance(ticks_df, pd.DataFrame) and not ticks_df.empty:
                csv_ticks = ticks_df.to_csv(index=False).encode("utf-8")
                st.download_button(
                    label="⬇️ Descargar ticks.csv",
                    data=csv_ticks,
                    file_name="ticks.csv",
                    mime="text/csv",
                    key="dl_ticks_btn_v2"  # key única
                )
            else:
                st.caption("ticks_df vacío.")

        with col_d2:
            if agents_df is not None and isinstance(agents_df, pd.DataFrame) and not agents_df.empty:
                csv_agents = agents_df.to_csv(index=False).encode("utf-8")
                st.download_button(
                    label="⬇️ Descargar agents.csv",
                    data=csv_agents,
                    file_name="agents.csv",
                    mime="text/csv",
                    key="dl_agents_btn_v2"  # key única
                )
            else:
                st.caption("agents_df vacío.")

        # --- FIN: EXPORTAR CSV ---


    except Exception as e:
        st.session_state["batch_result"] = None  # Limpia el estado ante error
        st.session_state["ticks_df"] = None
        st.session_state["agents_df"] = None
        st.session_state["exec_time"] = None
        st.error(f"Error en batch: {e}")

# =========================
# Render main panels
# =========================
ticks_df = st.session_state.get("ticks_df")  # Obtiene ticks del estado
agents_df = st.session_state.get("agents_df")  # Obtiene agentes del estado

if ticks_df is not None and not ticks_df.empty:
    st.markdown("---")
    draw_hex_map(ticks_df=ticks_df, project_root=project_root)  # Renderiza el mapa si hay datos

st.markdown("---")
st.header("Batch (día de simulación)")  # Sección de agregaciones por lote

batch_result = st.session_state.get("batch_result")  # Obtiene resultado del lote

if not batch_result:
    st.caption("Configura 'Runs' arriba y pulsa **Simular batch**.")
else:
    labels = batch_result["time_labels"]  # Etiquetas de tiempo del lote
    per = batch_result["per_metric"] or {}  # Métricas agregadas
    raw_metrics = sorted(per.keys())
    metrics_avail = [
        mk for mk in raw_metrics
        if not (mk.startswith("arrivals_") or mk.startswith("wait_") or mk.startswith("park_"))
    ]# Filtra métricas base del lote

    if not metrics_avail:
        st.warning("No se detectaron métricas numéricas por tick.")
    else:
        default_idx = metrics_avail.index("occupied") if "occupied" in metrics_avail else 0
        metric_labels = [label_for_metric(mk) for mk in metrics_avail]
        selected_label = st.selectbox("Métrica (batch)", options=metric_labels, index=default_idx)

        inv = invert_label_mapping()
        metric_key = inv.get(selected_label, selected_label)  # Clave interna de la métrica elegida

        series = per[metric_key]
        df_batch = pd.DataFrame({
            "time": labels,
            "Promedio": series["mean"],
            "P50": series["p50"],
            "P95": series["p95"],
        }).set_index("time")  # Marco de datos para graficar

        st.subheader(f"Agregación por tick: {label_for_metric(metric_key)}")
        st.line_chart(df_batch, height=420)

        agg_options = {
            "Media": "mean",
            "Mediana (P50)": "p50",
            "P95": "p95",
            "Desv. estándar": "std",
        }  # Vistas de agregación disponibles

        col_arr, col_park, col_wait = st.columns(3)  # Distribución de tres gráficos

        def _plot_metric_box(col, title, metric_prefix):
            # Grafica una serie agregada según prefijo y tipo de vehículo
            with col:
                st.markdown(f"**{title}**")

                agg_label = st.selectbox(
                    "Vista",
                    list(agg_options.keys()),
                    index=0,
                    key=f"{metric_prefix}_agg_select",
                )
                agg_key = agg_options[agg_label]

                mk = f"{metric_prefix}_{veh_code}"
                if mk not in per:
                    st.info(f"No se encontró la métrica '{mk}' en el resultado del batch.")
                    return

                series_dict = per[mk]
                if agg_key not in series_dict:
                    st.info(f"La métrica '{mk}' no tiene la vista '{agg_key}'.")
                    return

                vals = series_dict[agg_key]
                df_plot = (
                    pd.DataFrame({"time": labels, "valor": vals})
                    .assign(valor=lambda d: d["valor"].round(1))
                    .set_index("time")
                )
                st.line_chart(df_plot, height=280)

        _plot_metric_box(col_arr, "Llegadas de vehículos por hora", "arrivals")
        _plot_metric_box(col_park, "Tiempo estacionado por agente (min)", "park_mean")
        _plot_metric_box(col_wait, "Tiempo de espera antes de parquear (min)", "wait_mean")

# KPIs
if ticks_df is not None and agents_df is not None:
    st.header("Métricas Generales")
    exec_time = st.session_state.get("exec_time")  # Tiempo de ejecución de referencia
    build_kpis(ticks_df, agents_df, exec_time)

    st.markdown("---")
    st.header("Series temporales (una simulación)")
    show_single_run_timeseries(ticks_df, project_root)
else:
    st.info("Escribe el número de días a simular y haz click en 'Simular batch' para correr la simulación.")
