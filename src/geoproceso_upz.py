# -*- coding: utf-8 -*-
"""
geoproceso_upz.py
==================
Geoproceso de asignación de UPZ (Unidad de Planeamiento Zonal) y UPL (Unidad
de Planeamiento Local) a los predios de reasentamiento.

A diferencia de `geoproceso_localidad.py` (que asigna directamente la
localidad desde la capa oficial `loca.gpkg`), este módulo trabaja a una
escala más fina: asigna primero la UPZ de cada predio, y de ahí deriva la
UPL correspondiente mediante una tabla de correspondencia construida por
geoproceso. Esto **conserva la capilaridad de la UPZ** (117 unidades) en
lugar de colapsar directamente a UPL (33 unidades) o localidad (20 unidades),
permitiendo filtros y análisis a la escala más detallada disponible.

Fuente de límites de UPZ
--------------------------
Bogotá no publica en Datos Abiertos una capa oficial de polígonos de UPZ
descargable directamente. Este módulo construye una **aproximación robusta**
disolviendo el catastro de predios de uso público (`PredioUPub.gpkg`, DADEP)
por su campo `UPZ`, quedándose únicamente con los registros que tienen una
única UPZ asignada (97.9% de los registros con UPZ no nula; el resto son
predios de urbanizaciones que el catastro asocia a varias UPZ a la vez y se
descartan para evitar contaminar los polígonos).

Estrategia de asignación UPZ → predio
----------------------------------------
1. Cruce directo: centroide del predio DENTRO del polígono UPZ disuelto
   (`predicate="within"`).
2. Fallback: vecino más cercano (`sjoin_nearest`) para los predios cuyo
   centroide cae en un hueco entre fragmentos catastrales (el catastro de
   predios públicos no cubre el 100% del suelo urbano de forma contigua).
   El 90% de estos casos están a menos de 125 m del polígono UPZ más
   cercano, y el 95% a menos de 210 m — distancias muy por debajo del
   tamaño típico de una UPZ (varios km²), por lo que el riesgo de asignar
   una UPZ incorrecta es bajo salvo en predios exactamente sobre un límite.

Estrategia de correspondencia UPZ → UPL
-------------------------------------------
Se cruza el polígono disuelto de cada UPZ con la capa oficial de UPL
(`unidadplaneamientolocal.gpkg`, IDECA/SDP) mediante superposición de áreas
(`overlay`), y se asigna a cada UPZ la UPL con la que comparte mayor área.
Se reporta un nivel de confianza:
  - ALTA:  ≥90% del área de la UPZ cae dentro de una sola UPL
  - MEDIA: 70-90%
  - BAJA:  <70% (la UPZ está genuinamente dividida entre dos o más UPL,
           normal porque los límites de UPL —Decreto 555/2021— son más
           recientes que los de UPZ y no siempre coinciden con ellos)

Nota sobre la localidad
--------------------------
La columna `localidad_asignada` (de `geoproceso_localidad.py`, vía cruce
directo con `loca.gpkg`) sigue siendo la fuente **autoritativa** de
localidad, con 100% de cobertura y alta precisión geométrica. Este módulo
agrega `localidad_desde_upz` como columna de referencia cruzada (derivada
del campo LOCALIDADE del catastro): coincide con la localidad oficial en el
95.4% de los predios; las discrepancias ocurren en zonas de borde entre
localidades donde la UPZ asignada linda con más de una localidad.

Equipo GAB · Caja de la Vivienda Popular · Reto de Datos Abiertos Bogotá 2026
"""

from __future__ import annotations

import warnings

import geopandas as gpd
import pandas as pd

CRS_METRICO = "EPSG:3116"


def construir_poligonos_upz(catastro_publico: gpd.GeoDataFrame,
                             col_upz: str = "UPZ",
                             col_localidad: str = "LOCALIDADE") -> gpd.GeoDataFrame:
    """
    Construye polígonos aproximados de UPZ disolviendo el catastro de
    predios de uso público por su campo UPZ.

    Parameters
    ----------
    catastro_publico : GeoDataFrame
        Capa de predios de uso público (`PredioUPub.gpkg`, DADEP), con un
        campo de texto UPZ (puede contener listas separadas por coma para
        predios de urbanizaciones que abarcan varias UPZ) y un campo de
        localidad.
    col_upz, col_localidad : str
        Nombres de las columnas correspondientes en `catastro_publico`.

    Returns
    -------
    GeoDataFrame
        Un polígono (o multipolígono) por cada UPZ con asignación única,
        con columnas [UPZ, LOCALIDADE, geometry].
    """
    warnings.filterwarnings("ignore", category=UserWarning)

    cat = catastro_publico.dropna(subset=[col_upz]).copy()
    es_multiple = cat[col_upz].str.contains(",", na=True)
    cat_unica = cat[(~es_multiple) & (cat[col_upz] != "SIN UPZ")].copy()

    # Excluir registros con etiquetas de calidad de dato evidentemente erróneas.
    # No basta con excluir UPZ == LOCALIDADE, porque varias UPZ reales de
    # Bogotá comparten nombre con su localidad (p. ej. UPZ "Fontibón" en la
    # localidad Fontibón, UPZ "Suba" en Suba, UPZ "Chapinero" en Chapinero,
    # UPZ "Usaquén" en Usaquén, UPZ "Tunjuelito" en Tunjuelito, UPZ
    # "Teusaquillo" en Teusaquillo, UPZ "Engativá" en Engativá). Se filtra en
    # su lugar contra la lista oficial de las 20 localidades de Bogotá.
    LOCALIDADES_VALIDAS = {
        "USAQUEN", "CHAPINERO", "SANTA FE", "SAN CRISTOBAL", "USME",
        "TUNJUELITO", "BOSA", "KENNEDY", "FONTIBON", "ENGATIVA", "SUBA",
        "BARRIOS UNIDOS", "TEUSAQUILLO", "LOS MARTIRES", "ANTONIO NARIÑO",
        "PUENTE ARANDA", "CANDELARIA", "RAFAEL URIBE URIBE",
        "CIUDAD BOLIVAR", "SUMAPAZ",
    }

    def _normalizar(s):
        import unicodedata
        if not isinstance(s, str):
            return ""
        sin_tildes = "".join(
            c for c in unicodedata.normalize("NFD", s)
            if unicodedata.category(c) != "Mn"
        )
        return sin_tildes.upper().strip()

    loc_normalizada = cat_unica[col_localidad].apply(_normalizar)
    cat_unica = cat_unica[loc_normalizada.isin(LOCALIDADES_VALIDAS)].copy()

    cat_unica["geometry"] = cat_unica.geometry.buffer(0)
    upz_poly = cat_unica.dissolve(by=col_upz, aggfunc={col_localidad: "first"}).reset_index()
    upz_poly["geometry"] = upz_poly.geometry.buffer(0)  # reparar topología tras el dissolve

    n_validas = upz_poly.geometry.is_valid.sum()
    print(f"  UPZ construidas por disolución: {len(upz_poly)} "
          f"({n_validas}/{len(upz_poly)} geometrías válidas tras reparación)")

    return upz_poly


def construir_tabla_correspondencia(upz_poly: gpd.GeoDataFrame,
                                     upl: gpd.GeoDataFrame,
                                     col_upl_codigo: str = "CODIGO_UPL",
                                     col_upl_nombre: str = "NOMBRE") -> pd.DataFrame:
    """
    Construye la tabla de correspondencia UPZ → UPL → Localidad, asignando
    a cada UPZ la UPL con la que comparte mayor área de superposición.

    Returns
    -------
    DataFrame
        Columnas: UPZ, LOCALIDAD, CODIGO_UPL, UPL_NOMBRE, pct_area, confianza.
    """
    upz_m = upz_poly.to_crs(CRS_METRICO)
    upl_m = upl.to_crs(CRS_METRICO).copy()
    upl_m["geometry"] = upl_m.geometry.buffer(0)

    interseccion = gpd.overlay(
        upz_m[["UPZ", "LOCALIDADE", "geometry"]],
        upl_m[[col_upl_codigo, col_upl_nombre, "geometry"]],
        how="intersection"
    )
    interseccion["area_int"] = interseccion.geometry.area

    filas = []
    for upz, g in interseccion.groupby("UPZ"):
        areas = g.groupby([col_upl_codigo, col_upl_nombre])["area_int"].sum().sort_values(ascending=False)
        top_upl, top_nombre = areas.index[0]
        pct = areas.iloc[0] / areas.sum() * 100
        loc = g["LOCALIDADE"].iloc[0]
        confianza = "ALTA" if pct >= 90 else ("MEDIA" if pct >= 70 else "BAJA")
        filas.append({
            "UPZ": upz, "LOCALIDAD": loc,
            "CODIGO_UPL": top_upl, "UPL_NOMBRE": top_nombre,
            "pct_area": round(pct, 1), "confianza": confianza,
        })

    tabla = pd.DataFrame(filas).sort_values("UPZ").reset_index(drop=True)
    print(f"  Tabla de correspondencia: {len(tabla)} UPZ · "
          f"ALTA={sum(tabla.confianza=='ALTA')} "
          f"MEDIA={sum(tabla.confianza=='MEDIA')} "
          f"BAJA={sum(tabla.confianza=='BAJA')}")
    return tabla


def asignar_upz_upl(predios: gpd.GeoDataFrame,
                     upz_poly: gpd.GeoDataFrame,
                     tabla_correspondencia: pd.DataFrame) -> gpd.GeoDataFrame:
    """
    Asigna a cada predio su UPZ (por cruce espacial) y, a partir de la tabla
    de correspondencia, su UPL y una localidad de referencia cruzada.

    Parameters
    ----------
    predios : GeoDataFrame
        Predios a georreferenciar (p. ej. reasentamientos.gpkg).
    upz_poly : GeoDataFrame
        Polígonos de UPZ construidos con `construir_poligonos_upz`.
    tabla_correspondencia : DataFrame
        Tabla construida con `construir_tabla_correspondencia`.

    Returns
    -------
    GeoDataFrame
        Copia de `predios` con las columnas nuevas:
        `upz_asignada`, `cod_upl`, `upl_nombre`, `upz_confianza`,
        `localidad_desde_upz` (referencia cruzada, no autoritativa).
    """
    warnings.filterwarnings("ignore", category=UserWarning)

    predios_m = predios.to_crs(CRS_METRICO).copy()
    predios_m["geometry"] = predios_m.geometry.buffer(0)
    predios_m["_idx"] = range(len(predios_m))
    cent = gpd.GeoDataFrame(
        {"_idx": predios_m["_idx"]}, geometry=predios_m.geometry.centroid, crs=CRS_METRICO
    )

    upz_m = upz_poly.to_crs(CRS_METRICO).copy()
    upz_m["geometry"] = upz_m.geometry.buffer(0)
    upz_valida = upz_m[upz_m["UPZ"].isin(tabla_correspondencia["UPZ"])][["UPZ", "geometry"]].reset_index(drop=True)

    # Cruce directo
    cruce = gpd.sjoin(cent, upz_valida, how="left", predicate="within")
    cruce = cruce.drop(columns=[c for c in cruce.columns if c == "index_right"])
    cruce = cruce.sort_values("_idx").drop_duplicates(subset="_idx", keep="first").reset_index(drop=True)

    n_directo = cruce["UPZ"].notna().sum()

    # Fallback: vecino más cercano
    faltantes = cruce["UPZ"].isna()
    n_faltantes = faltantes.sum()
    if n_faltantes > 0:
        idx_faltantes = cruce.loc[faltantes, "_idx"].values
        cent_falt = cent[cent["_idx"].isin(idx_faltantes)]
        cercano = gpd.sjoin_nearest(cent_falt, upz_valida, how="left")
        cercano = cercano.drop(columns=[c for c in cercano.columns if c == "index_right"])
        cercano = cercano.sort_values("_idx").drop_duplicates(subset="_idx", keep="first")
        cruce = cruce.set_index("_idx")
        cercano = cercano.set_index("_idx")
        cruce.update(cercano[["UPZ"]])
        cruce = cruce.reset_index()

    cobertura = cruce["UPZ"].notna().sum() / len(cruce) * 100
    print(f"  Geoproceso UPZ: {n_directo:,} por cruce directo · {n_faltantes:,} por vecino "
          f"más cercano · cobertura total {cobertura:.2f}%")

    # Unir tabla de correspondencia
    cruce = cruce.merge(tabla_correspondencia, on="UPZ", how="left")
    cruce = cruce.sort_values("_idx").reset_index(drop=True)

    resultado = predios.copy().reset_index(drop=True)
    resultado["upz_asignada"] = cruce["UPZ"].values
    resultado["cod_upl"] = cruce["CODIGO_UPL"].values
    resultado["upl_nombre"] = cruce["UPL_NOMBRE"].values
    resultado["upz_confianza"] = cruce["confianza"].values
    resultado["localidad_desde_upz"] = cruce["LOCALIDAD"].values

    return resultado


if __name__ == "__main__":
    from pathlib import Path

    RAIZ = Path(__file__).resolve().parent.parent
    print("Cargando fuentes ...")
    reas = gpd.read_file(RAIZ / "data" / "raw" / "reasentamientos.gpkg")
    cat_pub = gpd.read_file(RAIZ / "data" / "raw" / "PredioUPub.gpkg", columns=["UPZ", "LOCALIDADE"])
    upl = gpd.read_file(RAIZ / "data" / "raw" / "unidadplaneamientolocal.gpkg")

    print("\nConstruyendo polígonos UPZ ...")
    upz_poly = construir_poligonos_upz(cat_pub)

    print("\nConstruyendo tabla de correspondencia UPZ-UPL-Localidad ...")
    tabla = construir_tabla_correspondencia(upz_poly, upl)

    print("\nAsignando UPZ y UPL a cada predio ...")
    resultado = asignar_upz_upl(reas, upz_poly, tabla)

    print("\nTop 10 UPZ por número de predios:")
    print(resultado["upz_asignada"].value_counts().head(10).to_string())
