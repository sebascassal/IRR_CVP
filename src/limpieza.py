"""
src/limpieza.py

Funciones de limpieza de datos para el Sistema de Alerta Temprana de
Reocupación de Predios — CVP.

Estas funciones se usan en el notebook 01_limpieza_datos.ipynb y están
separadas en este módulo para que sean reutilizables, testeables y
auditables de forma independiente al notebook.
"""

import unicodedata
import re
import geopandas as gpd
import pandas as pd


# ============================================================
# NORMALIZACIÓN DE TEXTO
# ============================================================

def normalizar_texto(texto: str) -> str:
    """
    Normaliza cadenas de texto provenientes de fuentes distritales:
    - Quita tildes y diacríticos (las fuentes mezclan 'BOGOTA' / 'BOGOTÁ')
    - Convierte a mayúsculas (estándar de las capas IDECA)
    - Colapsa espacios múltiples
    - Quita espacios al inicio/final

    Parámetros
    ----------
    texto : str
        Cadena de texto sin normalizar, puede venir con valores nulos.

    Retorna
    -------
    str
        Texto normalizado, o cadena vacía si la entrada no es texto válido.
    """
    if not isinstance(texto, str) or texto.strip() == '':
        return ''
    # Quitar tildes: descompone caracteres unicode y filtra los acentos
    texto_sin_tildes = ''.join(
        c for c in unicodedata.normalize('NFD', texto)
        if unicodedata.category(c) != 'Mn'
    )
    texto_limpio = re.sub(r'\s+', ' ', texto_sin_tildes).strip().upper()
    return texto_limpio


def normalizar_localidad(nombre_localidad: str) -> str:
    """
    Normaliza el nombre de localidad a una lista controlada de valores,
    porque las distintas fuentes (CVP, SDP, DADEP, UAECD) no siempre
    usan la misma grafía ('CIUDAD BOLIVAR' vs 'C. BOLIVAR' vs 'Cdad Bolivar').

    Solo se mapean las tres localidades del alcance del piloto; cualquier
    otro valor se devuelve normalizado pero sin forzar a estas tres.
    """
    texto = normalizar_texto(nombre_localidad)
    mapa_localidades = {
        'SAN CRISTOBAL':   'SAN CRISTOBAL',
        'SAN CRISTOBAL SUR': 'SAN CRISTOBAL',
        'USME':            'USME',
        'CIUDAD BOLIVAR':  'CIUDAD BOLIVAR',
        'C BOLIVAR':       'CIUDAD BOLIVAR',
        'CDAD BOLIVAR':    'CIUDAD BOLIVAR',
    }
    return mapa_localidades.get(texto, texto)


# ============================================================
# VALIDACIÓN Y LIMPIEZA DE GEOMETRÍAS
# ============================================================

def validar_geometrias(gdf: gpd.GeoDataFrame, nombre_capa: str = '') -> gpd.GeoDataFrame:
    """
    Valida y repara geometrías de un GeoDataFrame:
    - Elimina registros sin geometría (nulos)
    - Repara geometrías inválidas con buffer(0), técnica estándar en
      GeoPandas para corregir auto-intersecciones sin alterar la forma
    - Reporta cuántos registros fueron afectados (para trazabilidad)

    Parámetros
    ----------
    gdf : geopandas.GeoDataFrame
        Capa a validar.
    nombre_capa : str
        Nombre descriptivo de la capa, solo para los mensajes de log.

    Retorna
    -------
    geopandas.GeoDataFrame
        Capa con geometrías válidas únicamente.
    """
    n_inicial = len(gdf)

    # 1. Eliminar geometrías nulas
    gdf = gdf[gdf.geometry.notna()].copy()
    n_sin_nulos = len(gdf)

    # 2. Reparar geometrías inválidas (auto-intersecciones, anillos mal
    #    cerrados) — patrón estándar: buffer(0) fuerza una reconstrucción
    #    topológica válida sin cambiar el área visualmente
    mask_invalidas = ~gdf.geometry.is_valid
    n_invalidas = mask_invalidas.sum()
    if n_invalidas > 0:
        gdf.loc[mask_invalidas, 'geometry'] = (
            gdf.loc[mask_invalidas, 'geometry'].buffer(0)
        )

    print(f"[validar_geometrias] {nombre_capa}: "
          f"{n_inicial} registros → {n_sin_nulos} con geometría válida "
          f"({n_inicial - n_sin_nulos} nulos eliminados, "
          f"{n_invalidas} geometrías reparadas)")

    return gdf


def estandarizar_crs(gdf: gpd.GeoDataFrame, crs_destino: str = 'EPSG:4326') -> gpd.GeoDataFrame:
    """
    Reproyecta un GeoDataFrame al sistema de coordenadas estándar del
    proyecto. Se usa EPSG:4326 (WGS84, lat/lon) como estándar de
    intercambio entre fuentes, y EPSG:3116 (MAGNA-SIRGAS / Bogotá) para
    cálculos métricos de distancia y área — ver geo_utils.py.

    Si la capa no tiene CRS definido, se asume EPSG:4326 (comportamiento
    típico de exportaciones GeoJSON del portal distrital) y se advierte
    al usuario en vez de fallar silenciosamente.
    """
    if gdf.crs is None:
        print("[estandarizar_crs] ADVERTENCIA: la capa no tiene CRS definido. "
              "Se asume EPSG:4326 sin reproyectar.")
        gdf = gdf.set_crs(crs_destino)
    elif gdf.crs.to_string() != crs_destino:
        gdf = gdf.to_crs(crs_destino)
    return gdf


# ============================================================
# MANEJO DE DUPLICADOS Y NULOS
# ============================================================

def eliminar_duplicados_espaciales(gdf: gpd.GeoDataFrame,
                                    col_id: str,
                                    tolerancia_m: float = 5.0) -> gpd.GeoDataFrame:
    """
    Elimina duplicados que comparten el mismo identificador de predio
    (CHIP o ID interno), conservando el registro con la fecha de
    actualización más reciente si existe la columna 'fecha_actualizacion'.

    La tolerancia espacial no se aplica geométricamente en esta función
    (eso se resuelve en el cruce espacial de geo_utils.py); aquí solo se
    deduplica por identificador exacto, que es el caso más común en las
    capas IDECA cuando un predio aparece dos veces por error de carga.
    """
    n_inicial = len(gdf)

    if 'fecha_actualizacion' in gdf.columns:
        gdf = gdf.sort_values('fecha_actualizacion', ascending=False)

    gdf = gdf.drop_duplicates(subset=[col_id], keep='first')

    n_final = len(gdf)
    print(f"[eliminar_duplicados_espaciales] {n_inicial} → {n_final} registros "
          f"({n_inicial - n_final} duplicados eliminados por '{col_id}')")
    return gdf


def reportar_nulos(df: pd.DataFrame, nombre_capa: str = '') -> pd.DataFrame:
    """
    Genera un reporte de valores nulos por columna, ordenado de mayor a
    menor porcentaje de faltantes. Se usa como evidencia documentada del
    proceso de limpieza (requisito del entregable).

    Retorna
    -------
    pandas.DataFrame
        Tabla resumen con columnas: columna, n_nulos, pct_nulos
    """
    n_total = len(df)
    reporte = pd.DataFrame({
        'columna': df.columns,
        'n_nulos': df.isnull().sum().values,
    })
    reporte['pct_nulos'] = (reporte['n_nulos'] / n_total * 100).round(2)
    reporte = reporte.sort_values('pct_nulos', ascending=False).reset_index(drop=True)

    print(f"[reportar_nulos] {nombre_capa}: {n_total} registros totales")
    print(reporte[reporte['n_nulos'] > 0].to_string(index=False))

    return reporte


# ============================================================
# FILTRO TERRITORIAL DEL PILOTO
# ============================================================

LOCALIDADES_PILOTO = ['SAN CRISTOBAL', 'USME', 'CIUDAD BOLIVAR']


def filtrar_localidades_piloto(gdf: gpd.GeoDataFrame,
                                col_localidad: str = 'localidad') -> gpd.GeoDataFrame:
    """
    Filtra el GeoDataFrame a las tres localidades del alcance del piloto
    (San Cristóbal, Usme, Ciudad Bolívar), aplicando primero la
    normalización de nombres para evitar pérdida de registros por
    diferencias de grafía entre fuentes.
    """
    gdf = gdf.copy()
    gdf['_localidad_norm'] = gdf[col_localidad].apply(normalizar_localidad)
    n_antes = len(gdf)
    gdf_filtrado = gdf[gdf['_localidad_norm'].isin(LOCALIDADES_PILOTO)].copy()
    gdf_filtrado = gdf_filtrado.drop(columns=['_localidad_norm'])

    print(f"[filtrar_localidades_piloto] {n_antes} → {len(gdf_filtrado)} registros "
          f"en {LOCALIDADES_PILOTO}")
    return gdf_filtrado
