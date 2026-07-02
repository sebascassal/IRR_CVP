"""
src/senal_ciudadana_upz.py

Módulo de construcción de la señal ciudadana a escala UPZ.

PROPÓSITO Y LÓGICA GENERAL:
─────────────────────────────────────────────────────────────────────────────
El Factor 2 del IRR — Señal Ciudadana — es la integración de dos fuentes
de denuncia ciudadana que revelan presión de ocupación informal ANTES de
que ocurra una reocupación formal detectable:

  NUSE 123   → llamadas de emergencia tipificadas como
               "INVASIÓN DE TERRENO O EDIFICIO" (dataset C4 Bogotá).
               Ventana temporal: 2023–presente (presión reciente, no
               histórico acumulado desde 2015).

  PQRSD      → peticiones del subtema "Espacio Público: Invasión,
               Ocupación..." de la plataforma Bogotá Te Escucha.

ESCALA DE ANÁLISIS: UPZ (Unidad de Planeamiento Zonal)
─────────────────────────────────────────────────────────────────────────────
El NUSE 123 viene pre-agregado por localidad/UPZ/mes y trae el campo
COD_UPZ. Este código numérico es el que IDECA usa en la capa oficial de
límites de UPZ (dataset "Unidad de Planeamiento Zonal. Bogotá D.C."),
lo que permite:

  1. Construir una tabla de señal ciudadana por UPZ (este módulo).
  2. Cruzar esa tabla con la capa oficial de polígonos UPZ (spatial join).
  3. Asignar a cada predio CVP la señal de su UPZ de pertenencia.

Esto mantiene la capilaridad territorial real del dato (21 UPZ distintas
en el piloto) en vez de colapsarla a las 3 localidades.

El PQRSD no trae UPZ — se integra a nivel de localidad y se distribuye
uniformemente entre las UPZ de esa localidad ponderada por su volumen
de llamadas 123 (no por partes iguales), para preservar la señal de UPZ
que el dato sí tiene.
"""

import pandas as pd
import geopandas as gpd
import unicodedata
import warnings

warnings.filterwarnings('ignore')

# ─── Constantes ────────────────────────────────────────────────────────────
ANIO_MINIMO_NUSE       = 2023
TIPO_NUSE_INVASION     = 'INVASIÓN DE TERRENO O EDIFICIO'
PESO_NUSE_EN_CIUDADANO = 0.70
PESO_PQRSD_EN_CIUDADANO = 0.30

# Códigos de UPZ que NUSE registra como "sin localización" — excluir del cruce
CODIGOS_SIN_LOCALIZACION = {'UPZ999', 'UPZ993', 'UPZ994', 'UPZ995', 'UPZ996'}


# ─── Utilidades ────────────────────────────────────────────────────────────
def _norm(s: str) -> str:
    if not isinstance(s, str):
        return ''
    return ''.join(
        c for c in unicodedata.normalize('NFD', s)
        if unicodedata.category(c) != 'Mn'
    ).upper().strip()


def _extraer_cod_upz_num(cod_str: str) -> float:
    """
    Convierte 'UPZ67' → 67, 'UPR3' → 3, etc.
    Devuelve NaN si no se puede extraer un entero.
    El campo numérico resultante es la llave de unión con la capa IDECA
    de límites UPZ, cuyo campo de código suele ser entero o string '67'.
    """
    import re
    match = re.search(r'(\d+)', str(cod_str))
    return float(match.group(1)) if match else float('nan')


# ─── PASO 1: Señal NUSE 123 por UPZ ───────────────────────────────────────
def construir_senal_nuse_por_upz(ruta_csv: str) -> pd.DataFrame:
    """
    Lee el CSV de llamadas NUSE 123 (pre-filtrado al tipo de invasión
    o en formato crudo) y devuelve una tabla con la señal agregada
    por UPZ para el piloto (San Cristóbal, Usme, Ciudad Bolívar),
    filtrada a partir de ANIO_MINIMO_NUSE.

    Retorna
    -------
    pandas.DataFrame con columnas:
        localidad_norm, upz_nombre, cod_upz_str, cod_upz_num,
        n_llamadas_123_upz, n_meses_activos
    """
    # Lectura robusta: detecta separador y encoding
    try:
        df = pd.read_csv(ruta_csv, encoding='latin-1', sep=';', dtype=str)
        if 'CANT_INCIDENTES' not in df.columns:
            raise ValueError
    except (ValueError, UnicodeDecodeError):
        df = pd.read_csv(ruta_csv, encoding='utf-8', sep=',', dtype=str)

    df['CANT_INCIDENTES'] = pd.to_numeric(df['CANT_INCIDENTES'], errors='coerce').fillna(0)
    df['ANIO'] = pd.to_numeric(df['ANIO'], errors='coerce')
    df['loc_norm'] = df['LOCALIDAD'].apply(_norm)
    df['upz_norm'] = df['UPZ'].apply(_norm)

    # Filtrar al tipo de invasión si la columna existe (formato crudo)
    if 'TIPO_DETALLE' in df.columns:
        df = df[df['TIPO_DETALLE'] == TIPO_NUSE_INVASION].copy()

    # Filtrar: piloto + años recientes + excluir sin localización
    localidades_piloto = {'SAN CRISTOBAL', 'USME', 'CIUDAD BOLIVAR'}
    df = df[
        df['loc_norm'].isin(localidades_piloto) &
        (df['ANIO'] >= ANIO_MINIMO_NUSE) &
        (~df['COD_UPZ'].isin(CODIGOS_SIN_LOCALIZACION))
    ].copy()

    df['cod_upz_num'] = df['COD_UPZ'].apply(_extraer_cod_upz_num)

    tabla = df.groupby(
        ['loc_norm', 'upz_norm', 'COD_UPZ', 'cod_upz_num']
    ).agg(
        n_llamadas_123_upz=('CANT_INCIDENTES', 'sum'),
        n_meses_activos=('MES', 'nunique')
    ).reset_index()

    tabla.columns = [
        'localidad_norm', 'upz_nombre', 'cod_upz_str',
        'cod_upz_num', 'n_llamadas_123_upz', 'n_meses_activos'
    ]
    tabla = tabla.sort_values('n_llamadas_123_upz', ascending=False).reset_index(drop=True)

    n_total = tabla['n_llamadas_123_upz'].sum()
    print(
        f"[senal_nuse_por_upz] {len(tabla)} UPZ con señal de invasión | "
        f"{n_total:.0f} incidentes totales ({ANIO_MINIMO_NUSE}–presente)"
    )
    return tabla


# ─── PASO 2: Señal PQRSD — distribuir a UPZ ponderada por llamadas 123 ────
def distribuir_pqrsd_a_upz(ruta_pqrsd: str,
                             tabla_nuse_upz: pd.DataFrame) -> pd.DataFrame:
    """
    El PQRSD no trae UPZ. Esta función lo agrega por localidad y luego
    distribuye ese conteo entre las UPZ de la misma localidad en
    proporción a sus llamadas NUSE 123.

    Justificación del método:
    ─────────────────────────
    Una distribución uniforme (PQRSD / n_UPZ) asumiría que todas las UPZ
    de una localidad tienen la misma presión de invasión, lo cual
    contradice lo que el NUSE ya revela. Distribuir en proporción a las
    llamadas 123 preserva la estructura intra-localidad que el NUSE sí
    puede medir con mayor granularidad.

    Retorna
    -------
    tabla_nuse_upz enriquecida con columna 'n_pqrsd_upz_estimado'
    """
    pqrsd = pd.read_csv(ruta_pqrsd)
    pqrsd['loc_norm'] = (
        pqrsd['NOMBRE_LOCALIDAD']
        .str.replace('ALCALDIA LOCAL DE ', '', regex=False)
        .apply(_norm)
    )
    pqrsd_por_loc = pqrsd.groupby('loc_norm').size().rename('n_pqrsd_loc')

    tabla = tabla_nuse_upz.copy()
    # Total de llamadas 123 por localidad (denominador de la distribución)
    total_123_por_loc = tabla.groupby('localidad_norm')['n_llamadas_123_upz'].transform('sum')
    tabla['_peso_distribucion'] = (
        tabla['n_llamadas_123_upz'] / total_123_por_loc
    ).fillna(0)

    tabla['n_pqrsd_loc'] = tabla['localidad_norm'].map(pqrsd_por_loc).fillna(0)
    tabla['n_pqrsd_upz_estimado'] = (
        tabla['n_pqrsd_loc'] * tabla['_peso_distribucion']
    ).round(2)

    tabla = tabla.drop(columns=['_peso_distribucion', 'n_pqrsd_loc'])

    print(
        f"[distribuir_pqrsd_a_upz] PQRSD distribuido a {len(tabla)} UPZ "
        f"por localidad en proporción a llamadas NUSE 123"
    )
    return tabla


# ─── PASO 3: Subíndice de señal ciudadana por UPZ ─────────────────────────
def calcular_subindice_ciudadano_upz(tabla: pd.DataFrame) -> pd.DataFrame:
    """
    Combina NUSE 123 y PQRSD en un único subíndice ciudadano por UPZ,
    normalizado 0–1 contra el máximo observado en el piloto.

    ALGORITMO (explícito):
    ─────────────────────────────────────────────────────────────────
    1. tasa_123_upz   = n_llamadas_123_upz / n_meses_activos
       (intensidad mensual, no conteo acumulado bruto)
    2. pqrsd_upz_pond = n_pqrsd_upz_estimado  (ya ponderada en paso 2)
    3. raw_ciudadano  = tasa_123_upz × 0.70 + pqrsd_upz_pond × 0.30
    4. f_ciudadano_upz = raw_ciudadano / max(raw_ciudadano)  → [0,1]

    La normalización es intra-piloto (relativa al máximo del universo
    evaluado). Si el piloto se amplía a más localidades, el máximo puede
    cambiar y el factor se recalibra automáticamente.
    ─────────────────────────────────────────────────────────────────
    """
    tabla = tabla.copy()
    tabla['n_meses_activos'] = tabla['n_meses_activos'].replace(0, 1)  # evitar /0
    tabla['tasa_123_upz'] = (
        tabla['n_llamadas_123_upz'] / tabla['n_meses_activos']
    ).round(3)

    tabla['raw_ciudadano'] = (
        tabla['tasa_123_upz']            * PESO_NUSE_EN_CIUDADANO +
        tabla['n_pqrsd_upz_estimado']    * PESO_PQRSD_EN_CIUDADANO
    ).round(3)

    max_raw = tabla['raw_ciudadano'].max()
    tabla['f_ciudadano_upz'] = (
        (tabla['raw_ciudadano'] / max_raw) if max_raw > 0
        else tabla['raw_ciudadano'] * 0
    ).round(3)

    print("\n[calcular_subindice_ciudadano_upz] Subíndice ciudadano por UPZ:")
    print(tabla[['localidad_norm','upz_nombre',
                  'n_llamadas_123_upz','tasa_123_upz',
                  'n_pqrsd_upz_estimado','f_ciudadano_upz']]
          .to_string(index=False))
    return tabla


# ─── PASO 4: Cruce espacial UPZ → predio ──────────────────────────────────
def asignar_upz_a_predios(gdf_predios: gpd.GeoDataFrame,
                            gdf_upz: gpd.GeoDataFrame,
                            col_cod_upz_ideca: str = 'UPlCodigo') -> gpd.GeoDataFrame:
    """
    Asigna a cada predio CVP el código y nombre de UPZ al que pertenece
    mediante cruce espacial (centroide del predio dentro del polígono UPZ).

    Parámetros
    ──────────
    gdf_predios : GeoDataFrame de predios CVP (geometría MultiPolygon)
    gdf_upz     : GeoDataFrame oficial de límites UPZ descargado de IDECA
    col_cod_upz_ideca : nombre del campo de código UPZ en la capa IDECA
        (varía según versión — típicamente 'UPlCodigo', 'CODIGO_UPZ' o 'COD_UPZ')

    Retorna
    ───────
    gdf_predios enriquecido con columnas:
        cod_upz_num  (entero)
        nombre_upz   (texto)
    """
    gdf_predios = gdf_predios.to_crs('EPSG:4326')
    gdf_upz     = gdf_upz.to_crs('EPSG:4326')

    # Usar centroide para el cruce — más robusto cuando los polígonos de
    # predio pueden cruzar límites de UPZ (situación común en límites de ladera)
    predios_pts = gdf_predios.copy()
    predios_pts['_geom_orig'] = predios_pts.geometry
    predios_pts['geometry']   = predios_pts.geometry.centroid
    predios_pts = predios_pts.set_geometry('geometry')

    # Detectar el campo de nombre de UPZ en la capa IDECA
    # (puede ser 'UPlNombre', 'NOMBRE_UPZ', 'NOMBRE', etc.)
    candidatos_nombre = [c for c in gdf_upz.columns
                         if 'nombre' in c.lower() or 'name' in c.lower()]
    col_nombre_upz = candidatos_nombre[0] if candidatos_nombre else gdf_upz.columns[1]
    print(f"[asignar_upz_a_predios] Columnas UPZ detectadas: "
          f"código='{col_cod_upz_ideca}', nombre='{col_nombre_upz}'")

    cruce = gpd.sjoin(
        predios_pts[['geometry']],
        gdf_upz[[col_cod_upz_ideca, col_nombre_upz, 'geometry']],
        how='left', predicate='within'
    )

    gdf_out = gdf_predios.copy()
    gdf_out['cod_upz_num']  = pd.to_numeric(
        cruce[col_cod_upz_ideca].values, errors='coerce'
    )
    gdf_out['nombre_upz']   = cruce[col_nombre_upz].values

    n_ok   = gdf_out['cod_upz_num'].notna().sum()
    n_miss = gdf_out['cod_upz_num'].isna().sum()
    print(f"[asignar_upz_a_predios] {n_ok}/{len(gdf_out)} predios con UPZ asignada "
          f"({n_miss} sin cruce — predios en borde o sin cobertura de la capa)")

    return gdf_out


# ─── PASO 5: Vincular subíndice UPZ → predio ──────────────────────────────
def vincular_senal_ciudadana_a_predios(gdf_predios: gpd.GeoDataFrame,
                                        tabla_upz: pd.DataFrame) -> gpd.GeoDataFrame:
    """
    Une el subíndice ciudadano calculado por UPZ a cada predio,
    usando cod_upz_num como llave (generada por asignar_upz_a_predios).

    Predios sin código UPZ (borde, sin cobertura) reciben
    f_ciudadano_upz = 0 con advertencia — no se infiere su valor,
    se documenta el vacío.
    """
    gdf = gdf_predios.copy()
    tabla_join = tabla_upz[['cod_upz_num','f_ciudadano_upz',
                              'n_llamadas_123_upz','tasa_123_upz',
                              'n_pqrsd_upz_estimado']].copy()

    gdf = gdf.merge(tabla_join, on='cod_upz_num', how='left')
    gdf['f_ciudadano_upz'] = gdf['f_ciudadano_upz'].fillna(0)

    n_sin_senal = (gdf['f_ciudadano_upz'] == 0).sum()
    print(f"[vincular_senal_ciudadana_a_predios] "
          f"{len(gdf) - n_sin_senal} predios con señal ciudadana UPZ asignada | "
          f"{n_sin_senal} con f_ciudadano_upz=0 (sin cruce UPZ o UPZ sin llamadas)")
    return gdf


# ─── ORQUESTADOR COMPLETO ─────────────────────────────────────────────────
def construir_factor_ciudadano_upz(ruta_nuse: str,
                                    ruta_pqrsd: str,
                                    gdf_predios: gpd.GeoDataFrame,
                                    gdf_upz: gpd.GeoDataFrame,
                                    col_cod_upz_ideca: str = 'UPlCodigo') -> gpd.GeoDataFrame:
    """
    Función orquestadora que ejecuta los 5 pasos en secuencia y retorna
    el GeoDataFrame de predios enriquecido con el factor ciudadano a
    escala UPZ.

    Uso en el notebook 03_integracion_espacial.ipynb:
    ─────────────────────────────────────────────────
    from senal_ciudadana_upz import construir_factor_ciudadano_upz

    predios_con_ciudadano = construir_factor_ciudadano_upz(
        ruta_nuse   = '../data/raw/nuse_123_invasion_terreno.csv',
        ruta_pqrsd  = '../data/raw/pqrsd_invasion_espacio_publico.csv',
        gdf_predios = predios_piloto,
        gdf_upz     = gpd.read_file('../data/raw/upz_bogota.gpkg'),
        col_cod_upz_ideca = 'UPlCodigo'  # ajustar al campo real de la capa IDECA
    )
    """
    print("=== CONSTRUYENDO FACTOR DE SEÑAL CIUDADANA POR UPZ ===\n")

    tabla_nuse = construir_senal_nuse_por_upz(ruta_nuse)
    tabla_enriq = distribuir_pqrsd_a_upz(ruta_pqrsd, tabla_nuse)
    tabla_final = calcular_subindice_ciudadano_upz(tabla_enriq)

    gdf_con_upz = asignar_upz_a_predios(gdf_predios, gdf_upz, col_cod_upz_ideca)
    gdf_con_senal = vincular_senal_ciudadana_a_predios(gdf_con_upz, tabla_final)

    print("\n=== FACTOR CIUDADANO POR UPZ INTEGRADO ===")
    return gdf_con_senal, tabla_final
