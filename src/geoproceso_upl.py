# -*- coding: utf-8 -*-
"""
geoproceso_upl.py
===================
Geoproceso de asignación de Unidad de Planeamiento Local (UPL) a los predios
de reasentamiento.

Las UPL son la unidad de planeamiento intermedia vigente desde el Decreto 555
de 2021 (nuevo POT de Bogotá), que reemplazó a las antiguas UPZ. Cruza
espacialmente cada predio (por su centroide) con la capa oficial de UPL
(`unidadplaneamientolocal.gpkg`, IDECA/SDP, 33 unidades), y le asigna el
código y nombre de la UPL a la que pertenece.

Esta es la capa de **granularidad territorial intermedia** del pipeline:
más fina que la localidad (20 unidades) pero sin depender de una tabla de
correspondencia UPZ-UPL-Localidad externa, que no fue posible obtener en
formato reutilizable para este ciclo del proyecto.

Estrategia de cruce
--------------------
Idéntica a `geoproceso_localidad.py`, por consistencia metodológica:
1. Cruce directo: centroide del predio DENTRO de un polígono de UPL
   (`predicate="within"`), en el sistema métrico EPSG:3116.
2. Vecino más cercano (`sjoin_nearest`) como respaldo para los predios cuyo
   centroide no cae dentro de ningún polígono de UPL (imprecisión de borde).

Equipo GAB · Caja de la Vivienda Popular · Reto de Datos Abiertos Bogotá 2026
"""

from __future__ import annotations

import warnings

import geopandas as gpd
import pandas as pd

CRS_GEO = "EPSG:4326"
CRS_METRICO = "EPSG:3116"


def asignar_upl(
    predios: gpd.GeoDataFrame,
    upl: gpd.GeoDataFrame,
    col_codigo: str = "CODIGO_UPL",
    col_nombre: str = "NOMBRE",
    col_sector: str = "SECTOR",
) -> gpd.GeoDataFrame:
    """
    Asigna a cada predio la Unidad de Planeamiento Local (UPL) a la que
    pertenece geográficamente.

    Parameters
    ----------
    predios : GeoDataFrame
        Capa de predios (p. ej. reasentamientos), con geometría de polígono.
        Debe tener un CRS definido.
    upl : GeoDataFrame
        Capa de Unidades de Planeamiento Local (`unidadplaneamientolocal.gpkg`,
        IDECA/SDP), con columnas de código, nombre y sector de la UPL.
    col_codigo : str
        Nombre de la columna con el código de la UPL en `upl` (p. ej. "UPL04").
    col_nombre : str
        Nombre de la columna con el nombre de la UPL en `upl`.
    col_sector : str
        Nombre de la columna con el sector agregado de la UPL en `upl`
        (agrupación de varias UPL, p. ej. "Sector Sur Oriente").

    Returns
    -------
    GeoDataFrame
        Copia de `predios` con tres columnas nuevas:
        - `upl_codigo`: código oficial de la UPL (p. ej. "UPL04")
        - `upl_nombre`: nombre de la UPL (p. ej. "Lucero")
        - `upl_sector`: sector agregado de planeación al que pertenece la UPL
        La geometría original de `predios` se conserva sin modificar.
    """
    warnings.filterwarnings("ignore", category=UserWarning)

    if predios.crs is None:
        raise ValueError("La capa de predios no tiene CRS definido.")
    if upl.crs is None:
        raise ValueError("La capa de UPL no tiene CRS definido.")

    # ── 1. Reproyectar ambas capas al CRS métrico para el cruce ──────────────
    predios_m = predios.to_crs(CRS_METRICO).copy()
    upl_m = upl.to_crs(CRS_METRICO).copy()

    n_inv_p = (~predios_m.geometry.is_valid).sum()
    n_inv_u = (~upl_m.geometry.is_valid).sum()
    if n_inv_p > 0:
        predios_m["geometry"] = predios_m.geometry.buffer(0)
    if n_inv_u > 0:
        upl_m["geometry"] = upl_m.geometry.buffer(0)

    # ── 2. Construir centroides de los predios para el cruce ─────────────────
    predios_m["_idx_original"] = range(len(predios_m))
    centroides = predios_m[["_idx_original", "geometry"]].copy()
    centroides["geometry"] = centroides.geometry.centroid
    centroides = gpd.GeoDataFrame(centroides, geometry="geometry", crs=CRS_METRICO)

    upl_subset = upl_m[[col_codigo, col_nombre, col_sector, "geometry"]].rename(
        columns={col_codigo: "upl_codigo", col_nombre: "upl_nombre", col_sector: "upl_sector"}
    )

    # ── 3. Cruce espacial principal: centroide DENTRO de la UPL ──────────────
    cruce = gpd.sjoin(centroides, upl_subset, how="left", predicate="within")
    cruce = cruce.drop(columns=[c for c in cruce.columns if c == "index_right"])
    cruce = cruce.drop_duplicates(subset="_idx_original")

    # ── 4. Fallback: vecino más cercano para los que no cayeron en ninguna
    #      UPL (borde, imprecisión geométrica) ────────────────────────────────
    faltantes_mask = cruce["upl_codigo"].isna()
    n_faltantes = faltantes_mask.sum()
    if n_faltantes > 0:
        cent_faltantes = centroides.loc[faltantes_mask.values, ["_idx_original", "geometry"]]
        cercano = gpd.sjoin_nearest(cent_faltantes, upl_subset, how="left")
        cercano = cercano.drop(columns=[c for c in cercano.columns if c == "index_right"])
        cercano = cercano.drop_duplicates(subset="_idx_original")
        cruce = cruce.set_index("_idx_original")
        cercano = cercano.set_index("_idx_original")
        cruce.update(cercano[["upl_codigo", "upl_nombre", "upl_sector"]])
        cruce = cruce.reset_index()

    # ── 5. Normalizar el nombre de la UPL (mayúsculas, sin tildes) ───────────
    cruce["upl_nombre_norm"] = (
        cruce["upl_nombre"]
        .astype(str)
        .str.upper()
        .str.normalize("NFKD")
        .str.encode("ascii", errors="ignore")
        .str.decode("ascii")
        .str.strip()
    )

    # ── 6. Unir el resultado de vuelta al GeoDataFrame original ──────────────
    resultado = predios.copy()
    resultado = resultado.reset_index(drop=True)
    cruce_ordenado = cruce.sort_values("_idx_original").reset_index(drop=True)
    resultado["upl_codigo"] = cruce_ordenado["upl_codigo"].values
    resultado["upl_nombre"] = cruce_ordenado["upl_nombre_norm"].values
    resultado["upl_sector"] = cruce_ordenado["upl_sector"].values

    n_ok = resultado["upl_codigo"].notna().sum()
    cobertura = n_ok / len(resultado) * 100
    print(
        f"  Geoproceso de UPL: {n_ok:,}/{len(resultado):,} predios asignados "
        f"({cobertura:.1f}% cobertura). Cruce directo: "
        f"{len(resultado) - n_faltantes:,} · Vecino más cercano: {n_faltantes:,}"
    )

    return resultado


def resumen_por_upl(predios_con_upl: gpd.GeoDataFrame) -> pd.DataFrame:
    """
    Genera una tabla resumen del número de predios por UPL asignada.
    Útil para validar el geoproceso y para los filtros del dashboard.
    """
    resumen = (
        predios_con_upl.groupby(["upl_codigo", "upl_nombre", "upl_sector"])
        .size()
        .sort_values(ascending=False)
        .rename("n_predios")
        .reset_index()
    )
    resumen["pct"] = (resumen["n_predios"] / resumen["n_predios"].sum() * 100).round(2)
    return resumen


if __name__ == "__main__":
    # Prueba rápida y autocontenida del geoproceso con los datos del repositorio.
    from pathlib import Path

    RAIZ = Path(__file__).resolve().parent.parent
    ruta_predios = RAIZ / "data" / "raw" / "reasentamientos.gpkg"
    ruta_upl = RAIZ / "data" / "raw" / "unidadplaneamientolocal.gpkg"

    print("Cargando datos de prueba ...")
    predios = gpd.read_file(ruta_predios)
    upl = gpd.read_file(ruta_upl)

    print(f"Predios: {len(predios):,}  ·  UPL: {len(upl):,}")
    resultado = asignar_upl(predios, upl)

    print("\nResumen por UPL (top 15):")
    print(resumen_por_upl(resultado).head(15).to_string(index=False))
