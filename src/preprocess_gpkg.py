"""
Módulo de preprocesamiento de datos GPKG para el simulador de estacionamiento.

Este módulo convierte un archivo GPKG con datos de oferta y demanda en los archivos
CSV necesarios para ejecutar el simulador.

Insumos requeridos:
    - Archivo GPKG: debe contener una capa con datos de oferta/demanda
      - Debe incluir la columna 'prob_parqueo' para filas con tipo_parqueo='prohibido_parquear'
      - Esta columna indica la proporción de capacidad de prohibido_parquear que se usa realmente
    - proporciones_conductuales.csv: archivo con proporciones de clusters conductuales
      por hexágono y tipo de vehículo

Archivos CSV generados:
    - palanca_controles.csv: controles de multas por hexágono, tipo de vehículo y franja
    - oferta_tarifas_hexagonos_tipologias.csv: tarifas por hexágono, tipología y franja
    - oferta_tarifas_hexagonos.csv: tarifas agregadas por hexágono y franja
    - oferta_zer_lote.csv: oferta de ZER y OffStreet por hexágono y tipo de vehículo
    - oferta_via_nr.csv: oferta de vía no regulada en vehículos equivalentes
      (incluye tanto Unregulated como prohibido_parquear, ajustado por prob_parqueo)
    - demanda_llegadas_con_perfil_conductual.csv: demanda con distribución de clusters
    - tiempos_parqueo.csv: tiempos promedio de parqueo por hexágono, tipología y franja
"""
import hashlib
import fiona
import geopandas as gpd
import pandas as pd
import numpy as np
import re
import gc
from pathlib import Path
from typing import Optional, Dict, Tuple

# Factores de equivalencia para vehículos (Unregulated)
FACTORES_EQUIVALENTES = {
    "auto": 1.0,
    "moto": 0.2,
    "camion": 2.5,
    "bus": 2.5,
}

def _fast_file_fingerprint(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """
    Fingerprint rápido: sha256 del (size + first 1MB + last 1MB).
    Suficiente para diferenciar gpkg grandes sin leerlos completos.
    """
    h = hashlib.sha256()
    size = path.stat().st_size
    h.update(str(size).encode("utf-8"))

    with path.open("rb") as f:
        head = f.read(chunk_size)
        h.update(head)
        if size > chunk_size:
            f.seek(max(0, size - chunk_size))
            tail = f.read(chunk_size)
            h.update(tail)

    return h.hexdigest()[:16]

def load_gpkg_data(
    gpkg_path: Path,
    use_cache: bool = True,
    force_reload: bool = False
) -> pd.DataFrame:
    """
    Carga datos desde un archivo GPKG, usando caché Parquet si está disponible.
    
    Args:
        gpkg_path: Ruta al archivo GPKG
        use_cache: Si True, intenta usar/cargar caché Parquet
        force_reload: Si True, fuerza la recarga desde GPKG incluso si existe caché
        
    Returns:
        DataFrame con los datos del GPKG (sin geometría)
    """
    gpkg_path = Path(gpkg_path)
    if not gpkg_path.exists():
        raise FileNotFoundError(f"Archivo GPKG no encontrado: {gpkg_path}")
    
    # Detectar la capa
    layers = fiona.listlayers(gpkg_path)
    if not layers:
        raise ValueError(f"No se encontraron capas en el archivo GPKG: {gpkg_path}")
    layer = layers[0]
    
    # Ruta del caché Parquet
    parquet_path = gpkg_path.with_suffix(".parquet")
    
    # Cargar desde caché o GPKG
    if use_cache and not force_reload and parquet_path.exists():
        print(f"Leyendo desde caché Parquet: {parquet_path}")
        tabla_datos = pd.read_parquet(parquet_path)
    else:
        print(f"Leyendo desde GPKG (capa: {layer})...")
        tabla_datos = gpd.read_file(
            gpkg_path,
            layer=layer,
            ignore_geometry=True
        )
        
        # Guardar caché si está habilitado
        if use_cache:
            tabla_datos.to_parquet(parquet_path, index=False)
            print(f"Caché Parquet guardado en: {parquet_path}")
    
    print(f"Datos cargados: {len(tabla_datos)} filas")
    return tabla_datos


def prepare_base_dataframe(tabla_datos: pd.DataFrame) -> pd.DataFrame:
    """
    Prepara el DataFrame base: mapea tipos de parqueo y crea IDs de parqueadero.
    
    Args:
        tabla_datos: DataFrame original del GPKG
        
    Returns:
        DataFrame preparado con columnas mapeadas
    """
    df = tabla_datos.copy()
    
    # Crear id_parqueadero
    df['prefijo'] = df['tipo_parqueo'].apply(lambda x: x.split('_')[0].upper())
    df['contador'] = df.groupby('tipo_parqueo', observed=True).cumcount() + 1
    df['id_parqueadero'] = df.apply(
        lambda row: f"{row['prefijo']}_{row['contador']:03d}", axis=1
    )
    df = df.drop(['prefijo', 'contador'], axis=1)
    
    # Copiar celdas_camion a celdas_bus si no existe
    if 'celdas_bus' not in df.columns and 'celdas_camion' in df.columns:
        df['celdas_bus'] = df['celdas_camion']
    
    # Mapear tipos de parqueo
    if 'tipo_parqueo' in df.columns:
        if not isinstance(df['tipo_parqueo'].dtype, pd.CategoricalDtype):
            df['tipo_parqueo'] = df['tipo_parqueo'].astype('category')
        
        mapeo_renombre = {
            'parqueadero_fueraVia': 'OffStreet',
            'via_gratis': 'Unregulated',
            'zer': 'ZER',
            'prohibido_parquear': 'prohibido_parquear'
        }
        df['tipo_parqueo'] = df['tipo_parqueo'].cat.rename_categories(mapeo_renombre)
        
        # Eliminar filas con tipo_parqueo nulo
        df = df.dropna(subset=['tipo_parqueo'])
    
    # Optimizar tipos de datos
    if 'ID_hexa' in df.columns:
        df = df.dropna(subset=['ID_hexa'])
        if df['ID_hexa'].max() < 32768:
            df['ID_hexa'] = df['ID_hexa'].astype('int16')
        else:
            df['ID_hexa'] = df['ID_hexa'].astype('int64')
    
    for col in ['nombre_comuna', 'tipo_parqueo']:
        if col in df.columns and df[col].dtype == 'object':
            df[col] = df[col].astype('category')
    
    for col in ['ancho_calzada', 'length_m']:
        if col in df.columns and df[col].dtype == 'float64':
            df[col] = df[col].astype('float32')
    
    for col in ['celdas_auto', 'celdas_moto', 'celdas_camion', 'celdas_bus']:
        if col in df.columns and df[col].dtype == 'int64':
            max_val = df[col].max()
            if max_val < 128:
                df[col] = df[col].astype('int8')
            elif max_val < 32768:
                df[col] = df[col].astype('int16')
    
    return df


def generate_controles_csv(
    tabla_datos: pd.DataFrame,
    output_path: Path,
    prob_multa_default: float = 0.03,
    multa_default: float = 700000.0
) -> None:
    """
    Genera el archivo de controles de multas (palanca_controles.csv).
    
    Args:
        tabla_datos: DataFrame con datos de capacidad
        output_path: Ruta donde guardar el CSV
        prob_multa_default: Probabilidad de multa por defecto
        multa_default: Valor de multa por defecto
    """
    def generar_franjas_5min():
        """Genera todas las franjas HHMM en pasos de 5 minutos (24h)."""
        return [f"{h:02d}{m:02d}" for h in range(24) for m in range(0, 60, 5)]
    
    vehic_cols = {
        "Auto": "celdas_auto",
        "Moto": "celdas_moto",
        "Camion": "celdas_camion",
        "Bus": "celdas_bus",
    }
    
    pares_hex_veh = []
    
    for veh_label, col_celdas in vehic_cols.items():
        if col_celdas not in tabla_datos.columns:
            continue
        
        hex_con_cupos = (
            tabla_datos.loc[tabla_datos[col_celdas] > 0, "ID_hexa"]
            .dropna()
            .astype("int64")
            .unique()
        )
        
        if len(hex_con_cupos) == 0:
            continue
        
        df_par = pd.DataFrame({
            "id_hexagono": hex_con_cupos,
            "tipo_vehiculo": veh_label,
        })
        pares_hex_veh.append(df_par)
    
    if not pares_hex_veh:
        df_controles = pd.DataFrame(
            columns=["id_hexagono", "tipo_vehiculo", "franja", "prob_multa", "valor_multa"]
        )
        df_controles.to_csv(output_path, index=False)
        return
    
    df_pairs = pd.concat(pares_hex_veh, ignore_index=True).drop_duplicates()
    
    franjas_5min = generar_franjas_5min()
    df_franjas = pd.DataFrame({"franja": franjas_5min})
    
    df_pairs["key"] = 1
    df_franjas["key"] = 1
    
    df_controles = df_pairs.merge(df_franjas, on="key").drop(columns="key")
    df_controles["prob_multa"] = float(prob_multa_default)
    df_controles["valor_multa"] = float(multa_default)
    
    df_controles = df_controles.sort_values(
        ["id_hexagono", "tipo_vehiculo", "franja"]
    ).reset_index(drop=True)
    
    df_controles.to_csv(output_path, index=False)
    print(f"✓ Controles guardados: {output_path} ({len(df_controles)} filas)")



def construir_tarifas_y_oferta(
    tabla_datos: pd.DataFrame,
    factores_equivalentes: Dict[str, float]
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Construye las tablas de tarifas y oferta desde los datos de cupos.
    
    Nota: La oferta de vía no regulada (df_oferta_nr) incluye tanto "Unregulated"
    como "prohibido_parquear". Para "prohibido_parquear", se aplica la columna
    prob_parqueo si existe para ajustar la capacidad real utilizada.
    
    IMPORTANTE: prob_parqueo es un atributo de fila (varía por segmento vial).
    Se aplica por fila antes de agregar por hexágono, permitiendo que diferentes
    segmentos viales dentro del mismo hexágono tengan diferentes propensiones
    a ser usados para parqueo.
    
    Returns:
        Tupla con (df_tarifas_tipologias, df_tarifas_hexagonos, df_oferta_lote, df_oferta_nr)
    """
    cap_cols = ["celdas_auto", "celdas_moto", "celdas_camion", "celdas_bus"]
    
    # En la función previa prepare_base_dataframe, se crea la columna celdas_bus si no existe
    # siempre que en su lugar exista la columna celdas_camion. Sin embargo, si ninguna de las
    # dos columnas existiere, se deberá agregar una columna con capacidad 0 para el vehículo 
    # correspondiente. Lo mismo aplica para las demás columnas de capacidad.

    for col in cap_cols:
        if col not in tabla_datos.columns:
            tabla_datos[col] = 0
    
    columnas_tarifa = [c for c in tabla_datos.columns if c.startswith("TarifaHoraria")]
    # Se requiere filtro de posibles columnas que vienen sin franja horaria.
    columnas_a_filtrar = [col for col in columnas_tarifa if not re.match(r'TarifaHoraria_[a-z]+_\d{4}$', col)]
    columnas_tarifa = [col for col in columnas_tarifa if col not in columnas_a_filtrar]
    
    if not columnas_tarifa:
        raise ValueError("No se encontraron columnas que comiencen por 'TarifaHoraria'.")
    
    tabla_datos[cap_cols] = tabla_datos[cap_cols].fillna(0).astype("float64")
    tabla_datos[columnas_tarifa] = tabla_datos[columnas_tarifa].astype("float64")
    
    # Mapear columnas de tarifa a tipo de vehículo
    veh_by_col: Dict[str, str] = {}
    cols_por_veh: Dict[str, list] = {}
    
    for col in columnas_tarifa:
        rest = col.replace("TarifaHoraria", "", 1).lstrip("_")
        partes = rest.split("_", 2)
        if len(partes) < 2:
            raise ValueError(
                f"No se pudo parsear tipo_vehiculo y franja para: {col}"
            )
        veh_raw = partes[0]
        veh = veh_raw.title()
        
        veh_by_col[col] = veh
        cols_por_veh.setdefault(veh, []).append(col)
    
    # Agregar por (ID_hexa, tipo_parqueo)
    group_cols = ["ID_hexa", "tipo_parqueo"]
    
    # NOTA: prob_parqueo es un atributo de fila (varía por segmento vial)
    # No se incluye en la agregación, se mantiene en tabla_datos original
    # para ser aplicado por fila en el cálculo de oferta vía no regulada
    agg_dict = {col: "sum" for col in cap_cols}
    
    df_agg = (
        tabla_datos
        .groupby(group_cols, observed=True, dropna=False)
        .agg(agg_dict)
    )
    
    # Tarifas ponderadas por cupos
    for veh, cols_veh in cols_por_veh.items():
        if not cols_veh:
            continue
        
        cap_col = f"celdas_{veh.lower()}"
        if cap_col not in tabla_datos.columns:
            continue
        
        cols_needed = group_cols + [cap_col] + cols_veh
        tmp = tabla_datos[cols_needed].copy()
        tmp[cap_col] = tmp[cap_col].fillna(0.0)
        tmp[cols_veh] = tmp[cols_veh].mul(tmp[cap_col], axis=0)
        
        grouped = (
            tmp
            .groupby(group_cols, observed=True, dropna=False)
            .sum()
        )
        
        w_sum = grouped[cap_col].replace(0, np.nan)
        weighted_sum = grouped[cols_veh]
        avg = weighted_sum.div(w_sum, axis=0)
        
        df_agg = df_agg.join(avg, how="left")
    
    df_agg = df_agg.reset_index()
    
    # Convertir a formato largo
    id_vars_agg = ["ID_hexa", "tipo_parqueo"] + cap_cols
    
    df_long = df_agg[id_vars_agg + columnas_tarifa].melt(
        id_vars=id_vars_agg,
        value_vars=columnas_tarifa,
        var_name="col_tarifa",
        value_name="tarifa_hr"
    )
    
    sufijo = df_long["col_tarifa"].str.replace("TarifaHoraria", "", regex=False)
    df_long["tipo_vehiculo"] = (
        sufijo.str.extract(r"([A-Za-z]+)", expand=False)
        .str.title()
    )
    df_long["franja"] = sufijo.str.extract(r"_(\d+)$", expand=False)
    
    map_celdas = {
        "Auto": "celdas_auto",
        "Moto": "celdas_moto",
        "Camion": "celdas_camion",
        "Bus": "celdas_bus",
    }
    
    df_long["cupos"] = 0.0
    for veh, col_cap in map_celdas.items():
        mask = df_long["tipo_vehiculo"] == veh
        df_long.loc[mask, "cupos"] = df_long.loc[mask, col_cap].fillna(0.0)
    
    df_long = df_long[df_long["cupos"] > 0].copy()
    
    # Tarifas por tipología
    df_tip = df_long.copy()
    df_tip.rename(
        columns={
            "ID_hexa": "id_hexagono",
            "tipo_parqueo": "tipologia_parqueadero",
        },
        inplace=True,
    )
    
    # Tarifas para Unregulated y prohibido_parquear deben ser 0.0
    mask_unreg = df_tip["tipologia_parqueadero"] == "Unregulated"
    mask_prohibido = df_tip["tipologia_parqueadero"] == "prohibido_parquear"
    df_tip.loc[mask_unreg, "tarifa_hr"] = 0.0
    df_tip.loc[mask_prohibido, "tarifa_hr"] = 0.0
    
    df_tarifas_tipologias = (
        df_tip[["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "tarifa_hr"]]
        .sort_values(["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja"])
        .reset_index(drop=True)
    )
    
    # Tarifas por hexágono (solo ZER + OffStreet)
    df_legales = df_long[df_long["tipo_parqueo"].isin(["OffStreet", "ZER"])].copy()
    
    if df_legales.empty:
        df_tarifas_hexagonos = pd.DataFrame(
            columns=["id_hexagono", "tipo_vehiculo", "franja", "tarifa_hr"]
        )
    else:
        df_legales["weighted"] = df_legales["tarifa_hr"] * df_legales["cupos"]
        
        group_cols_hex = ["ID_hexa", "tipo_vehiculo", "franja"]
        df_hex = (
            df_legales
            .groupby(group_cols_hex, observed=True, dropna=False)
            .agg(
                sum_weighted=("weighted", "sum"),
                sum_cupos=("cupos", "sum"),
            )
            .reset_index()
        )
        
        df_hex = df_hex[df_hex["sum_cupos"] > 0]
        df_hex["tarifa_hr"] = df_hex["sum_weighted"] / df_hex["sum_cupos"]
        
        df_tarifas_hexagonos = df_hex[["ID_hexa", "tipo_vehiculo", "franja", "tarifa_hr"]].copy()
        df_tarifas_hexagonos.rename(columns={"ID_hexa": "id_hexagono"}, inplace=True)
        
        df_tarifas_hexagonos = (
            df_tarifas_hexagonos
            .sort_values(["id_hexagono", "tipo_vehiculo", "franja"])
            .reset_index(drop=True)
        )
    
    # Oferta ZER / OffStreet
    df_cap_leg = df_agg[df_agg["tipo_parqueo"].isin(["OffStreet", "ZER"])].copy()
    
    if df_cap_leg.empty:
        df_oferta_lote = pd.DataFrame(
            columns=["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"]
        )
    else:
        df_largo_cap = df_cap_leg.melt(
            id_vars=["ID_hexa", "tipo_parqueo"],
            value_vars=cap_cols,
            var_name="columna_original",
            value_name="cupos"
        )
        
        patron_vehiculo = r"celdas_([a-z]+)"
        df_largo_cap["tipo_vehiculo"] = (
            df_largo_cap["columna_original"]
            .str.extract(patron_vehiculo, flags=re.IGNORECASE, expand=False)
            .str.title()
            .astype("category")
        )
        
        df_largo_cap.rename(
            columns={
                "ID_hexa": "id_hexagono",
                "tipo_parqueo": "tipologia_parqueadero",
            },
            inplace=True,
        )
        
        df_oferta_lote = df_largo_cap[
            ["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "cupos"]
        ].copy()
    
    # Oferta Unregulated + prohibido_parquear (vehículos equivalentes)
    # Incluir ambos tipos de parqueo en la oferta de vía no regulada
    # IMPORTANTE: Usar tabla_datos original (no df_agg) para preservar prob_parqueo por fila
    df_unreg_cap = tabla_datos[
        tabla_datos["tipo_parqueo"].isin(["Unregulated", "prohibido_parquear"])
    ].copy()
    
    if df_unreg_cap.empty:
        df_oferta_nr = pd.DataFrame(
            {"id_hexagono": [], "vehiculos_equivalentes": []}
        )
    else:
        # Calcular vehículos equivalentes por fila (antes de aplicar prob_parqueo)
        # Cada fila representa un segmento vial con su propia capacidad
        df_unreg_cap["vehiculos_equivalentes"] = 0.0
        
        for tipo, factor in factores_equivalentes.items():
            col_celda = f"celdas_{tipo}"
            if col_celda in df_unreg_cap.columns:
                df_unreg_cap["vehiculos_equivalentes"] += (
                    df_unreg_cap[col_celda].fillna(0) * factor
                )
        
        # Aplicar prob_parqueo por fila (antes de agregar)
        # prob_parqueo es un atributo de fila que varía por segmento vial
        # Si la columna prob_parqueo existe, usarla; si no, asumir 1.0 (100%)
        if "prob_parqueo" in df_unreg_cap.columns:
            mask_prohibido = df_unreg_cap["tipo_parqueo"] == "prohibido_parquear"
            # Para prohibido_parquear, aplicar prob_parqueo por fila
            # Cada segmento vial tiene su propia propensión a ser usado
            df_unreg_cap.loc[mask_prohibido, "vehiculos_equivalentes"] = (
                df_unreg_cap.loc[mask_prohibido, "vehiculos_equivalentes"] *
                df_unreg_cap.loc[mask_prohibido, "prob_parqueo"].fillna(1.0)
            )
            # Para Unregulated, no aplicar prob_parqueo (mantener valor calculado)
            # Unregulated siempre se usa al 100% de su capacidad
        else:
            # Si no existe la columna prob_parqueo, asumir 1.0 para todos
            # (comportamiento por defecto si no se proporciona)
            pass
        
        # Agregar por hexágono sumando vehículos equivalentes ya ajustados por fila
        # Los vehículos equivalentes ya tienen aplicado prob_parqueo por fila
        df_oferta_nr = (
            df_unreg_cap
            .groupby("ID_hexa", observed=True, dropna=True)["vehiculos_equivalentes"]
            .sum()
            .reset_index()
        )
        
        df_oferta_nr.rename(columns={"ID_hexa": "id_hexagono"}, inplace=True)
    
    return df_tarifas_tipologias, df_tarifas_hexagonos, df_oferta_lote, df_oferta_nr


def desagregar_tarifas_15_a_5(
    df: pd.DataFrame,
    id_cols: list,
    col_franja: str = "franja",
) -> pd.DataFrame:
    """Desagrega tarifas de franjas de 15 minutos a 5 minutos."""
    def shift_franja(series: pd.Series, offset_min: int) -> pd.Series:
        s = series.astype(str).str.zfill(4)
        h = s.str.slice(0, 2).astype(int)
        m = s.str.slice(2, 4).astype(int)
        
        total = h * 60 + m + offset_min
        h_new = (total // 60) % 24
        m_new = total % 60
        
        return h_new.astype(str).str.zfill(2) + m_new.astype(str).str.zfill(2)
    
    offsets = [0, 5, 10]
    dfs = []
    
    for off in offsets:
        tmp = df.copy()
        tmp[col_franja] = shift_franja(tmp[col_franja], off)
        dfs.append(tmp)
    
    df_5 = pd.concat(dfs, ignore_index=True)
    
    df_5 = (
        df_5
        .sort_values(id_cols + [col_franja])
        .reset_index(drop=True)
    )
    return df_5


def process_demand_data(
    tabla_datos: pd.DataFrame,
    proporciones_path: Path,
    output_path: Path,
    random_seed: int = 42
) -> None:
    """
    Procesa los datos de demanda y genera el CSV con perfiles conductuales.
    
    Args:
        tabla_datos: DataFrame con datos de demanda (incluye todos los tipos_parqueo)
        proporciones_path: Ruta al archivo de proporciones conductuales
        output_path: Ruta donde guardar el CSV de demanda procesada
        random_seed: Semilla para la generación aleatoria de clusters
    """
    # NO filtrar prohibido_parquear - incluir todos los tipos de parqueo en la demanda
    tabla_datos_demanda = tabla_datos.copy()
    
    # Agregar demanda por (ID_hexa, tipo_parqueo)
    # Validación híbrida: filtrar solo columnas con formato pred_demanda_{tipo}_{HHMM}
    patron_columna_valida = r'^pred_demanda_[A-Za-z]+_\d{4}$'
    columnas_candidatas = [
        col for col in tabla_datos_demanda.columns
        if col.startswith("pred_demanda") and "pred_tiempo_min" not in col
    ]
    
    # Filtrar solo columnas con formato válido (debe tener franja horaria)
    columnas_demanda = [
        col for col in columnas_candidatas
        if re.match(patron_columna_valida, col, re.IGNORECASE)
    ]
    
    # Logging de columnas excluidas para diagnóstico
    columnas_excluidas = [col for col in columnas_candidatas if col not in columnas_demanda]
    if columnas_excluidas:
        print(f"⚠️ Columnas de demanda excluidas (formato inválido): {columnas_excluidas}")
    
    if not columnas_demanda:
        raise ValueError("No se encontraron columnas de demanda válidas (pred_demanda_{tipo}_{HHMM})")
    
    GRUPO_DEMANDA = ["ID_hexa", "tipo_parqueo"]
    
    cols_temp_demanda = GRUPO_DEMANDA + columnas_demanda
    temp_df_demanda = tabla_datos_demanda[cols_temp_demanda].copy()
    
    df_demanda_agregada = (
        temp_df_demanda
        .groupby(GRUPO_DEMANDA, observed=True, dropna=False)
        .sum()
        .reset_index()
    )
    
    del temp_df_demanda
    gc.collect()
    
    # Agregar por ID_hexa solamente (sumar todos los tipos_parqueo)
    df_demanda_por_hexa = (
        df_demanda_agregada[[ "ID_hexa"] + columnas_demanda]
        .groupby("ID_hexa", observed=True)
        .sum()
        .reset_index()
    )
    
    # Convertir a formato largo
    id_vars_demanda = ["ID_hexa"]
    
    df_long = pd.melt(
        df_demanda_por_hexa,
        id_vars=id_vars_demanda,
        value_vars=columnas_demanda,
        var_name="columna_original",
        value_name="cantidad"
    )
    
    # Extraer tipo_vehiculo y franja
    patron_vehiculo_general = r'[a-z]+_([a-z]+)_(?:(\d{4}))$'
    df_long["tipo_vehiculo"] = (
        df_long["columna_original"]
        .str.extract(patron_vehiculo_general, flags=re.IGNORECASE)[0]
        .str.title()
        .astype("category")
    )
    df_long["franja"] = (
        df_long["columna_original"]
        .str.extract(patron_vehiculo_general, flags=re.IGNORECASE)[1]
        .astype("category")
    )
    
    # Validación posterior: filtrar filas inválidas
    # 1. Debe tener franja horaria válida
    filas_antes = len(df_long)
    df_long = df_long[df_long["franja"].notna()].copy()
    if len(df_long) < filas_antes:
        print(f"⚠️ Filas excluidas por franja inválida: {filas_antes - len(df_long)}")
    
    # 2. Tipo de vehículo debe ser válido
    tipos_validos = ["Auto", "Moto", "Bus", "Camion"]
    filas_antes = len(df_long)
    tipos_invalidos = df_long[~df_long["tipo_vehiculo"].isin(tipos_validos)]["tipo_vehiculo"].unique()
    df_long = df_long[df_long["tipo_vehiculo"].isin(tipos_validos)].copy()
    if len(df_long) < filas_antes:
        print(f"⚠️ Filas excluidas por tipo de vehículo inválido: {filas_antes - len(df_long)} (tipos: {tipos_invalidos})")
    
    df_long = df_long[["ID_hexa", "tipo_vehiculo", "franja", "cantidad"]].copy()
    df_long["cantidad"] = df_long["cantidad"].astype("int16")
    
    # Desagregar de 15 min a 5 min
    def calcular_nueva_franja(franja_15min, offset_min):
        try:
            franja_15min = str(int(franja_15min)).zfill(4)
        except:
            franja_15min = str(franja_15min).zfill(4)
        
        H = int(franja_15min[:2])
        M = int(franja_15min[2:])
        
        total_minutos = H * 60 + M + offset_min
        H_nueva = total_minutos // 60 % 24
        M_nueva = total_minutos % 60
        
        return f"{H_nueva:02d}{M_nueva:02d}"
    
    def desagregar_demanda_ajustada_aleatoria(df_demanda):
        df = df_demanda.copy()
        df['cantidad'] = df['cantidad'].astype(float)
        
        df['cantidad_base'] = np.floor(df['cantidad'] / 3).astype('Int64')
        df['residuo'] = (df['cantidad'] % 3).astype('Int64')
        
        residuo_indices = np.array([0, 1, 2])
        np.random.seed(random_seed)
        patrones_aleatorios = np.apply_along_axis(
            np.random.permutation, 1,
            np.tile(residuo_indices, (len(df), 1))
        )
        
        dataframes_5min = []
        offsets = [0, 5, 10]
        
        for i, offset in enumerate(offsets):
            df_temp = df.copy()
            patron_ajuste = patrones_aleatorios[:, i] < df_temp['residuo'].to_numpy()
            ajuste_np = patron_ajuste.astype(np.int64)
            df_temp['ajuste'] = pd.Series(ajuste_np).astype('Int64')
            df_temp['cantidad_final'] = df_temp['cantidad_base'] + df_temp['ajuste']
            df_temp['franja'] = df_temp['franja'].apply(
                lambda x: calcular_nueva_franja(x, offset)
            )
            dataframes_5min.append(df_temp)
        
        df_demanda_5min = pd.concat(dataframes_5min, ignore_index=True)
        
        df_demanda_5min_final = df_demanda_5min[
            ['ID_hexa', 'tipo_vehiculo', 'franja', 'cantidad_final']
        ].rename(columns={'cantidad_final': 'cantidad_5min'})
        
        df_demanda_5min_final['cantidad_5min'] = (
            df_demanda_5min_final['cantidad_5min'].astype('Int64')
        )
        
        return df_demanda_5min_final.sort_values(
            by=['ID_hexa', 'tipo_vehiculo', 'franja']
        ).reset_index(drop=True)
    
    df_demanda_5min = desagregar_demanda_ajustada_aleatoria(df_long)
    df_demanda_5min = (df_demanda_5min.
    rename(columns={'cantidad_5min': 'cantidad','ID_hexa': 'id_hexagono'}))
    
    # Cargar proporciones conductuales
    if not proporciones_path.exists():
        raise FileNotFoundError(
            f"Archivo de proporciones conductuales no encontrado: {proporciones_path}"
        )
    
    proporciones_conductuales = pd.read_csv(proporciones_path, sep=",")
    
    # Preparar proporciones
    df_prop_pivot = proporciones_conductuales.pivot_table(
        index=['id_hexagono', 'tipo_vehiculo'],
        columns='cluster_id',
        values='proporcion',
        fill_value=0
    ).reset_index()
    
    # Merge con demanda
    df_demanda_prop = (
        df_demanda_5min
        .merge(df_prop_pivot, on=['id_hexagono', 'tipo_vehiculo'], how='left')
    )
    
    cluster_cols = [col for col in df_demanda_prop.columns if col.startswith("CLUSTER_")]
    
    df_demanda_prop[cluster_cols] = (
        df_demanda_prop[cluster_cols]
        .astype(float)
        .fillna(0.0)
    )
    
    # Normalizar proporciones
    mask_zeros = df_demanda_prop[cluster_cols].sum(axis=1) == 0
    df_demanda_prop.loc[mask_zeros, cluster_cols] = 0.25
    
    suma_filas = df_demanda_prop[cluster_cols].sum(axis=1)
    df_demanda_prop[cluster_cols] = df_demanda_prop[cluster_cols].div(suma_filas, axis=0)
    
    df_demanda_prop['cantidad'] = np.round(df_demanda_prop['cantidad']).astype(int)
    
    # Generar muestras de cluster_id
    n = df_demanda_prop['cantidad'].to_numpy(dtype=np.int64)
    P = df_demanda_prop[cluster_cols].to_numpy(dtype=float)
    
    row_sums = P.sum(axis=1)
    valid_prob = row_sums > 0
    
    P_norm = np.zeros_like(P)
    P_norm[valid_prob] = P[valid_prob] / row_sums[valid_prob, None]
    
    idx_valid = np.where(valid_prob)[0]
    P_valid = P_norm[idx_valid]
    P_round = np.round(P_valid, 12)
    
    P_unique, inv = np.unique(P_round, axis=0, return_inverse=True)
    
    rng = np.random.default_rng(random_seed)
    K = P_unique.shape[1]
    
    def multinomial_vec(ns, p, rng):
        ns = ns.astype(np.int64)
        n_rows = ns.shape[0]
        out = np.zeros((n_rows, K), dtype=np.int64)
        
        remaining_n = ns.copy()
        remaining_prob = 1.0
        
        for j in range(K - 1):
            if remaining_prob <= 0:
                break
            
            if remaining_prob > 0:
                pj = p[j] / remaining_prob
            else:
                pj = 0.0
            
            pj = float(np.clip(pj, 0.0, 1.0))
            kj = rng.binomial(remaining_n, pj)
            out[:, j] = kj
            remaining_n = remaining_n - kj
            remaining_prob -= p[j]
        
        out[:, K - 1] = remaining_n
        return out
    
    counts = np.zeros_like(P_norm, dtype=np.int64)
    
    for k, p in enumerate(P_unique):
        mask_rows = (inv == k)
        rows_idx = idx_valid[mask_rows]
        ns = n[rows_idx]
        
        if not np.any(ns > 0):
            continue
        
        counts_block = multinomial_vec(ns, p, rng)
        counts[rows_idx, :] = counts_block
    
    df_counts = pd.DataFrame(
        counts,
        columns=cluster_cols,
        index=df_demanda_prop.index
    )
    
    # Unir y convertir a formato largo
    df_salida_wide = pd.concat(
        [df_demanda_prop[['id_hexagono', 'tipo_vehiculo', 'franja']], df_counts],
        axis=1
    )
    
    df_final = df_salida_wide.melt(
        id_vars=['id_hexagono', 'tipo_vehiculo', 'franja'],
        var_name='cluster_id',
        value_name='cantidad'
    )
    
    df_final['cantidad'] = df_final['cantidad'].astype('Int64')
    
    df_final = (
        df_final
        .sort_values(['id_hexagono', 'tipo_vehiculo', 'franja', 'cluster_id'])
        .reset_index(drop=True)
    )
    
    # Filtrar filas con cantidad > 0
    df_final = df_final[df_final['cantidad'] > 0].copy()
    
    df_final.to_csv(output_path, index=False)
    print(f"✓ Demanda con perfiles guardada: {output_path} ({len(df_final)} filas)")


def process_parking_times(
    tabla_datos: pd.DataFrame,
    output_path: Path
) -> None:
    """
    Procesa los tiempos de parqueo y genera el CSV correspondiente.
    
    Args:
        tabla_datos: DataFrame con datos de tiempos
        output_path: Ruta donde guardar el CSV
    """
    # Validación híbrida: filtrar solo columnas con formato pred_tiempo_min_{tipo}_{HHMM}
    patron_columna_valida = r'^pred_tiempo_min_[A-Za-z]+_\d{4}$'
    columnas_candidatas = [
        col for col in tabla_datos.columns
        if col.startswith("pred_tiempo_min")
    ]
    
    # Filtrar solo columnas con formato válido (debe tener franja horaria)
    columnas_tiempo = [
        col for col in columnas_candidatas
        if re.match(patron_columna_valida, col, re.IGNORECASE)
    ]
    
    # Logging de columnas excluidas para diagnóstico
    columnas_excluidas = [col for col in columnas_candidatas if col not in columnas_tiempo]
    if columnas_excluidas:
        print(f"⚠️ Columnas de tiempo excluidas (formato inválido): {columnas_excluidas}")
    
    if not columnas_tiempo:
        raise ValueError("No se encontraron columnas de tiempo válidas (pred_tiempo_min_{tipo}_{HHMM})")
    
    GRUPO_TIEMPO = ["ID_hexa", "tipo_parqueo"]
    
    cols_temp_tiempo = GRUPO_TIEMPO + columnas_tiempo
    temp_df_tiempo = tabla_datos[cols_temp_tiempo].copy()
    
    df_tiempo_agregado = (
        temp_df_tiempo
        .groupby(GRUPO_TIEMPO, observed=True, dropna=False)
        .agg({col: "mean" for col in columnas_tiempo})
        .reset_index()
    )
    
    del temp_df_tiempo
    gc.collect()
    
    # Convertir a formato largo
    id_vars_tiempos = ["ID_hexa", "tipo_parqueo"]
    
    df_long = pd.melt(
        df_tiempo_agregado,
        id_vars=id_vars_tiempos,
        value_vars=columnas_tiempo,
        var_name="columna_original",
        value_name="valor"
    )
    
    patron_vehiculo_general = r'[a-z]+_([a-z]+)_(?:(\d{4}))$'
    df_long["tipo_vehiculo"] = (
        df_long["columna_original"]
        .str.extract(patron_vehiculo_general, flags=re.IGNORECASE)[0]
        .str.title()
        .astype("category")
    )
    df_long["franja"] = (
        df_long["columna_original"]
        .str.extract(patron_vehiculo_general, flags=re.IGNORECASE)[1]
        .astype("category")
    )
    
    # Validación posterior: filtrar filas inválidas
    # 1. Debe tener franja horaria válida
    filas_antes = len(df_long)
    df_long = df_long[df_long["franja"].notna()].copy()
    if len(df_long) < filas_antes:
        print(f"⚠️ Filas de tiempo excluidas por franja inválida: {filas_antes - len(df_long)}")
    
    # 2. Tipo de vehículo debe ser válido
    tipos_validos = ["Auto", "Moto", "Bus", "Camion"]
    filas_antes = len(df_long)
    tipos_invalidos = df_long[~df_long["tipo_vehiculo"].isin(tipos_validos)]["tipo_vehiculo"].unique()
    df_long = df_long[df_long["tipo_vehiculo"].isin(tipos_validos)].copy()
    if len(df_long) < filas_antes:
        print(f"⚠️ Filas de tiempo excluidas por tipo de vehículo inválido: {filas_antes - len(df_long)} (tipos: {tipos_invalidos})")
    
    df_tiempos = df_long[["ID_hexa", "tipo_parqueo", "tipo_vehiculo", "franja", "valor"]].copy()
    
    # Desagregar de 15 min a 5 min
    def calcular_nueva_franja(franja_15min, offset_min):
        try:
            franja_15min = str(int(franja_15min)).zfill(4)
        except:
            franja_15min = str(franja_15min).zfill(4)
        
        H = int(franja_15min[:2])
        M = int(franja_15min[2:])
        
        total_minutos = H * 60 + M + offset_min
        H_nueva = total_minutos // 60 % 24
        M_nueva = total_minutos % 60
        
        return f"{H_nueva:02d}{M_nueva:02d}"
    
    def desagregar_valores_15min_a_5min(df_15min):
        df = df_15min.copy()
        df["valor"] = df["valor"].astype(float)
        
        dataframes_5min = []
        offsets = [0, 5, 10]
        
        for offset in offsets:
            df_temp = df.copy()
            df_temp["franja"] = df_temp["franja"].apply(
                lambda x: calcular_nueva_franja(x, offset)
            )
            dataframes_5min.append(df_temp)
        
        df_5min = pd.concat(dataframes_5min, ignore_index=True)
        
        df_5min = (
            df_5min
            .sort_values(["ID_hexa", "tipo_parqueo", "tipo_vehiculo", "franja"])
            .reset_index(drop=True)
        )
        
        return df_5min
    
    df_tiempos_5min = desagregar_valores_15min_a_5min(df_tiempos)
    
    # Filtrar prohibido_parquear y renombrar columnas
    df_tiempos_5min = df_tiempos_5min[
        df_tiempos_5min["tipo_parqueo"] != 'prohibido_parquear'
    ].copy()
    
    df_tiempos_5min.columns = [
        "id_hexagono", "tipologia_parqueadero", "tipo_vehiculo", "franja", "valor"
    ]
    
    df_tiempos_5min.to_csv(output_path, index=False)
    print(f"✓ Tiempos de parqueo guardados: {output_path} ({len(df_tiempos_5min)} filas)")


def preprocess_gpkg(
    gpkg_path: Path,
    proporciones_path: Path,
    output_dir: Path,
    use_cache: bool = True,
    force_reload: bool = False,
    random_seed: int = 42
) -> None:
    """
    Función principal que procesa el GPKG y genera todos los CSVs necesarios.
    
    Args:
        gpkg_path: Ruta al archivo GPKG de entrada
        proporciones_path: Ruta al archivo CSV de proporciones conductuales
        output_dir: Directorio donde guardar los archivos CSV generados
        use_cache: Si True, usa caché Parquet si está disponible
        force_reload: Si True, fuerza la recarga desde GPKG
        random_seed: Semilla para generación aleatoria de clusters
        
    Archivos generados:
        - palanca_controles.csv
        - oferta_tarifas_hexagonos_tipologias.csv
        - oferta_tarifas_hexagonos.csv
        - oferta_zer_lote.csv
        - oferta_via_nr.csv
        - demanda_llegadas_con_perfil_conductual.csv
        - tiempos_parqueo.csv
    """
    gpkg_path = Path(gpkg_path)
    proporciones_path = Path(proporciones_path)
    output_dir = Path(output_dir)
    
    # Validar insumos
    if not gpkg_path.exists():
        raise FileNotFoundError(f"Archivo GPKG no encontrado: {gpkg_path}")
    
    if not proporciones_path.exists():
        raise FileNotFoundError(
            f"Archivo de proporciones no encontrado: {proporciones_path}"
        )
    
    # Crear directorio de salida si no existe
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print("=" * 60)
    print("PREPROCESAMIENTO DE DATOS GPKG")
    print("=" * 60)
    
    # 1. Cargar datos GPKG
    print("\n[1/7] Cargando datos desde GPKG...")
    tabla_datos = load_gpkg_data(gpkg_path, use_cache=use_cache, force_reload=force_reload)
    
    # 2. Preparar DataFrame base
    print("\n[2/7] Preparando DataFrame base...")
    tabla_datos = prepare_base_dataframe(tabla_datos)
    
    # 3. Generar controles
    print("\n[3/7] Generando controles de multas...")
    generate_controles_csv(
        tabla_datos,
        output_dir / "palanca_controles.csv"
    )
    
    # 4. Construir tarifas y oferta
    print("\n[4/7] Construyendo tarifas y oferta...")
    df_tarifas_tipologias, df_tarifas_hexagonos, df_oferta_lote, df_oferta_nr = (
        construir_tarifas_y_oferta(tabla_datos, FACTORES_EQUIVALENTES)
    )
    
    # Desagregar tarifas a 5 minutos
    df_tarifas_tipologias_5 = desagregar_tarifas_15_a_5(
        df_tarifas_tipologias,
        id_cols=["id_hexagono", "tipologia_parqueadero", "tipo_vehiculo"],
        col_franja="franja",
    )
    
    df_tarifas_hexagonos_5 = desagregar_tarifas_15_a_5(
        df_tarifas_hexagonos,
        id_cols=["id_hexagono", "tipo_vehiculo"],
        col_franja="franja",
    )
    
    # Guardar tarifas y oferta
    df_tarifas_tipologias_5.to_csv(
        output_dir / "oferta_tarifas_hexagonos_tipologias.csv",
        index=False
    )
    print(f"✓ Tarifas por tipología guardadas: {len(df_tarifas_tipologias_5)} filas")
    
    df_tarifas_hexagonos_5.to_csv(
        output_dir / "oferta_tarifas_hexagonos.csv",
        index=False
    )
    print(f"✓ Tarifas por hexágono guardadas: {len(df_tarifas_hexagonos_5)} filas")
    
    df_oferta_lote.to_csv(
        output_dir / "oferta_zer_lote.csv",
        index=False
    )
    print(f"✓ Oferta ZER/Lote guardada: {len(df_oferta_lote)} filas")
    
    df_oferta_nr.to_csv(
        output_dir / "oferta_via_nr.csv",
        index=False
    )
    print(f"✓ Oferta vía no regulada guardada: {len(df_oferta_nr)} filas")
    
    # 5. Procesar demanda
    print("\n[5/7] Procesando demanda con perfiles conductuales...")
    process_demand_data(
        tabla_datos,
        proporciones_path,
        output_dir / "demanda_llegadas_con_perfil_conductual.csv",
        random_seed=random_seed
    )
    
    # 6. Procesar tiempos de parqueo
    print("\n[6/7] Procesando tiempos de parqueo...")
    process_parking_times(
        tabla_datos,
        output_dir / "tiempos_parqueo.csv"
    )
    
    print("\n" + "=" * 60)
    print("PREPROCESAMIENTO COMPLETADO")
    print("=" * 60)
    print(f"\nArchivos generados en: {output_dir}")
    print("\nArchivos CSV generados:")
    print("  - palanca_controles.csv")
    print("  - oferta_tarifas_hexagonos_tipologias.csv")
    print("  - oferta_tarifas_hexagonos.csv")
    print("  - oferta_zer_lote.csv")
    print("  - oferta_via_nr.csv")
    print("  - demanda_llegadas_con_perfil_conductual.csv")
    print("  - tiempos_parqueo.csv")


if __name__ == "__main__":
    # Ejemplo de uso
    import sys
    
    if len(sys.argv) < 4:
        print("Uso: python preprocess_gpkg.py <gpkg_path> <proporciones_path> <output_dir>")
        sys.exit(1)
    
    gpkg_path = Path(sys.argv[1])
    proporciones_path = Path(sys.argv[2])
    output_dir = Path(sys.argv[3])
    
    preprocess_gpkg(gpkg_path, proporciones_path, output_dir)

