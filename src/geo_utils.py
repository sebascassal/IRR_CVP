"""
src/geo_utils.py

Funciones geoespaciales reutilizables: cálculo de distancia, cruces
espaciales (spatial joins) e integración de fuentes con distinto
sistema de referencia.

Usado en notebooks 02_transformacion.ipynb y 03_integracion_espacial.ipynb
"""

import math
import geopandas as gpd
import pandas as pd
from shapely.geometry import Point


# Sistema de coordenadas proyectado recomendado para Bogotá D.C.
# MAGNA-SIRGAS / Bogotá (unidades en metros) — necesario para que los
# cálculos de área y distancia sean correctos. EPSG:4326 (lat/lon) no
# debe usarse para medir distancias porque sus unidades son grados.
CRS_METRICO_BOGOTA = 'EPSG:3116'
CRS_GEOGRAFICO = 'EPSG:4326'


def distancia_haversine_m(lat1: float, lon1: float,
                           lat2: float, lon2: float) -> float:
    """
    Calcula la distancia en metros entre dos puntos GPS usando la
    fórmula de Haversine. Se usa cuando se trabaja con coordenadas
    sueltas (no GeoDataFrame), por ejemplo al leer un KMZ.

    Para cálculos masivos sobre GeoDataFrames es preferible usar
    `calcular_distancia_a_punto`, que aprovecha el CRS proyectado y es
    más rápido sobre grandes volúmenes de datos.
    """
    R = 6_371_000  # radio de la Tierra en metros
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def calcular_distancia_a_punto(gdf: gpd.GeoDataFrame,
                                lat_referencia: float,
                                lon_referencia: float) -> gpd.GeoDataFrame:
    """
    Calcula la distancia en metros de cada geometría del GeoDataFrame a
    un punto de referencia (por ejemplo, un predio reasentado), usando
    el CRS proyectado de Bogotá para precisión métrica real.

    Agrega dos columnas nuevas: 'dist_m' y 'minutos_caminando'
    (estimado a 80 metros/minuto, velocidad peatonal promedio).
    """
    gdf = gdf.copy()

    # Reproyectar a CRS métrico si no lo está
    if gdf.crs is None or gdf.crs.to_string() != CRS_METRICO_BOGOTA:
        gdf = gdf.to_crs(CRS_METRICO_BOGOTA)

    punto_ref = gpd.GeoSeries(
        [Point(lon_referencia, lat_referencia)], crs=CRS_GEOGRAFICO
    ).to_crs(CRS_METRICO_BOGOTA).iloc[0]

    gdf['dist_m'] = gdf.geometry.distance(punto_ref).round(1)
    gdf['minutos_caminando'] = (gdf['dist_m'] / 80).round(1)

    return gdf.to_crs(CRS_GEOGRAFICO)  # devolver en lat/lon para consistencia


def cruce_espacial_contiene(gdf_puntos: gpd.GeoDataFrame,
                             gdf_poligonos: gpd.GeoDataFrame,
                             nombre_capa_poligonos: str = 'capa') -> gpd.GeoDataFrame:
    """
    Cruce espacial: determina qué puntos (ej. predios reasentados) caen
    dentro de polígonos de otra capa (ej. Polígono de Monitoreo de
    Informalidad de la SDP).

    Agrega una columna booleana 'en_<nombre_capa_poligonos>' al
    GeoDataFrame de puntos.

    Este es el mecanismo central de INTEGRACIÓN DE FUENTES del proyecto:
    permite cruzar el inventario CVP de predios reasentados con la capa
    SDP de zonas bajo presión de ocupación informal, sin que ambas
    fuentes compartan un identificador común — el cruce se hace por
    ubicación geográfica, no por llave tabular.
    """
    # Asegurar mismo CRS antes del cruce — requisito de GeoPandas
    gdf_puntos = gdf_puntos.to_crs(CRS_GEOGRAFICO)
    gdf_poligonos = gdf_poligonos.to_crs(CRS_GEOGRAFICO)

    col_resultado = f'en_{nombre_capa_poligonos}'

    # sjoin con predicate='within': True si el punto está dentro del polígono
    cruce = gpd.sjoin(
        gdf_puntos, gdf_poligonos[['geometry']],
        how='left', predicate='within'
    )
    # sjoin agrega 'index_right' cuando hay coincidencia; si es NaN, no hubo cruce
    gdf_puntos[col_resultado] = cruce['index_right'].notna().values

    n_dentro = gdf_puntos[col_resultado].sum()
    print(f"[cruce_espacial_contiene] {n_dentro} de {len(gdf_puntos)} predios "
          f"están dentro de '{nombre_capa_poligonos}'")

    return gdf_puntos


def cruce_por_chip(gdf_izquierda: gpd.GeoDataFrame,
                    df_derecha: pd.DataFrame,
                    col_chip_izq: str = 'chip',
                    col_chip_der: str = 'chip',
                    columnas_a_traer: list = None) -> gpd.GeoDataFrame:
    """
    Cruce tabular por identificador catastral CHIP. Se usa para integrar
    el inventario CVP de reasentamiento con la tabla de predios de
    UAECD (Catastro) o el inventario de bienes fiscales de DADEP.

    IMPORTANTE — limitación documentada: la fuente CVP no siempre trae
    el campo CHIP poblado, porque su captura histórica se hizo por
    dirección. Cuando esto ocurre, el cruce queda como NaN en las
    columnas nuevas y debe resolverse por geocodificación de dirección
    (no implementado en este módulo — ver docs/diccionario_variables.md).
    """
    if columnas_a_traer is None:
        columnas_a_traer = [c for c in df_derecha.columns if c != col_chip_der]

    gdf_izquierda = gdf_izquierda.copy()
    df_derecha = df_derecha[[col_chip_der] + columnas_a_traer].copy()
    df_derecha = df_derecha.rename(columns={col_chip_der: col_chip_izq})

    resultado = gdf_izquierda.merge(df_derecha, on=col_chip_izq, how='left')

    n_con_match = resultado[columnas_a_traer[0]].notna().sum() if columnas_a_traer else 0
    print(f"[cruce_por_chip] {n_con_match} de {len(resultado)} predios "
          f"encontraron coincidencia por CHIP "
          f"({n_con_match/len(resultado)*100:.1f}% de cobertura)")

    return resultado


def calcular_buffer_metros(gdf: gpd.GeoDataFrame, radio_m: float) -> gpd.GeoDataFrame:
    """
    Genera un buffer (zona de influencia) en metros alrededor de cada
    geometría, reproyectando temporalmente al CRS métrico para que el
    radio sea exacto y devolviendo el resultado en EPSG:4326.
    """
    gdf_metrico = gdf.to_crs(CRS_METRICO_BOGOTA)
    gdf_metrico['geometry'] = gdf_metrico.geometry.buffer(radio_m)
    return gdf_metrico.to_crs(CRS_GEOGRAFICO)
