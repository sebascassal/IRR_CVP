# -*- coding: utf-8 -*-
"""
geoproceso_localidad.py
========================
Geoproceso de asignación de localidad a los predios de reasentamiento.

Cruza espacialmente cada predio (por su centroide) con la capa oficial de
localidades de Bogotá (`loca.gpkg`, IDECA), y le asigna el nombre y código de
la localidad a la que pertenece. Esto habilita filtros territoriales
consistentes en el resto del pipeline (piloto por localidad, agregaciones,
tablas de resumen, dashboard).

Estrategia de cruce
--------------------
1. Se usa el **centroide** de cada predio (no el polígono completo) para el
   cruce `within`, evitando ambigüedades cuando un predio queda parcialmente
   sobre dos localidades limítrofes.
2. Los predios cuyo centroide no cae dentro de ningún polígono de localidad
   (por precisión geométrica en el borde) se resuelven con un cruce por
   **vecino más cercano** (`sjoin_nearest`), garantizando cobertura del 100%.
3. Todo el cruce se realiza en el sistema de referencia métrico EPSG:3116
   (MAGNA-SIRGAS Bogotá), para máxima precisión espacial.

Equipo GAB · Caja de la Vivienda Popular · Reto de Datos Abiertos Bogotá 2026
"""

from __future__ import annotations

import warnings

import geopandas as gpd
import pandas as pd

CRS_GEO = "EPSG:4326"
CRS_METRICO = "EPSG:3116"


def asignar_localidad(
    predios: gpd.GeoDataFrame,
    localidades: gpd.GeoDataFrame,
    col_nombre: str = "LocNombre",
    col_codigo: str = "LocCodigo",
) -> gpd.GeoDataFrame:
    """
    Asigna a cada predio la localidad a la que pertenece geográficamente.

    Parameters
    ----------
    predios : GeoDataFrame
        Capa de predios (p. ej. reasentamientos), con geometría de polígono
        o punto. Debe tener un CRS definido.
    localidades : GeoDataFrame
        Capa de localidades de Bogotá (`loca.gpkg`, IDECA), con columnas de
        nombre y código de localidad.
    col_nombre : str
        Nombre de la columna con el nombre de la localidad en `localidades`.
    col_codigo : str
        Nombre de la columna con el código de la localidad en `localidades`.

    Returns
    -------
    GeoDataFrame
        Copia de `predios` con dos columnas nuevas:
        - `localidad_asignada`: nombre de la localidad (mayúsculas, sin tildes)
        - `cod_localidad`: código numérico de la localidad (str, 2 dígitos)
        La geometría original de `predios` se conserva sin modificar.
    """
    warnings.filterwarnings("ignore", category=UserWarning)

    if predios.crs is None:
        raise ValueError("La capa de predios no tiene CRS definido.")
    if localidades.crs is None:
        raise ValueError("La capa de localidades no tiene CRS definido.")

    # ── 1. Reproyectar ambas capas al CRS métrico para el cruce ──────────────
    predios_m = predios.to_crs(CRS_METRICO).copy()
    loca_m = localidades.to_crs(CRS_METRICO).copy()

    # Reparar geometrías inválidas si las hay (frecuente en capas del portal)
    n_inv_p = (~predios_m.geometry.is_valid).sum()
    n_inv_l = (~loca_m.geometry.is_valid).sum()
    if n_inv_p > 0:
        predios_m["geometry"] = predios_m.geometry.buffer(0)
    if n_inv_l > 0:
        loca_m["geometry"] = loca_m.geometry.buffer(0)

    # ── 2. Construir centroides de los predios para el cruce ─────────────────
    predios_m["_idx_original"] = range(len(predios_m))
    centroides = predios_m[["_idx_original", "geometry"]].copy()
    centroides["geometry"] = centroides.geometry.centroid
    centroides = gpd.GeoDataFrame(centroides, geometry="geometry", crs=CRS_METRICO)

    loca_cols = ["_idx_original"] if False else []  # (placeholder, no-op)
    loca_subset = loca_m[[col_nombre, col_codigo, "geometry"]].rename(
        columns={col_nombre: "localidad_asignada", col_codigo: "cod_localidad"}
    )

    # ── 3. Cruce espacial principal: centroide DENTRO de localidad ───────────
    cruce = gpd.sjoin(centroides, loca_subset, how="left", predicate="within")
    cruce = cruce.drop(columns=[c for c in cruce.columns if c == "index_right"])

    # ── 4. Fallback: vecino más cercano para los que no cayeron en ningún
    #      polígono (borde, imprecisión geométrica) ───────────────────────────
    faltantes_mask = cruce["localidad_asignada"].isna()
    n_faltantes = faltantes_mask.sum()
    if n_faltantes > 0:
        cent_faltantes = centroides.loc[faltantes_mask.values, ["_idx_original", "geometry"]]
        cercano = gpd.sjoin_nearest(cent_faltantes, loca_subset, how="left")
        cercano = cercano.drop(columns=[c for c in cercano.columns if c == "index_right"])
        cercano = cercano.drop_duplicates(subset="_idx_original")
        cruce = cruce.set_index("_idx_original")
        cercano = cercano.set_index("_idx_original")
        cruce.update(cercano[["localidad_asignada", "cod_localidad"]])
        cruce = cruce.reset_index()

    # ── 5. Normalizar el nombre de la localidad (mayúsculas, sin tildes) ─────
    cruce["localidad_asignada"] = (
        cruce["localidad_asignada"]
        .astype(str)
        .str.upper()
        .str.normalize("NFKD")
        .str.encode("ascii", errors="ignore")
        .str.decode("ascii")
        .str.strip()
    )
    cruce["cod_localidad"] = cruce["cod_localidad"].astype(str).str.zfill(2)

    # ── 6. Unir el resultado de vuelta al GeoDataFrame original ──────────────
    resultado = predios.copy()
    resultado = resultado.reset_index(drop=True)
    cruce_ordenado = cruce.sort_values("_idx_original").reset_index(drop=True)
    resultado["localidad_asignada"] = cruce_ordenado["localidad_asignada"].values
    resultado["cod_localidad"] = cruce_ordenado["cod_localidad"].values

    n_ok = resultado["localidad_asignada"].notna().sum()
    cobertura = n_ok / len(resultado) * 100
    print(
        f"  Geoproceso de localidad: {n_ok:,}/{len(resultado):,} predios asignados "
        f"({cobertura:.1f}% cobertura). Cruce directo: "
        f"{len(resultado) - n_faltantes:,} · Vecino más cercano: {n_faltantes:,}"
    )

    return resultado


def resumen_por_localidad(predios_con_localidad: gpd.GeoDataFrame) -> pd.DataFrame:
    """
    Genera una tabla resumen del número de predios por localidad asignada.
    Útil para validar el geoproceso y para los filtros posteriores del
    dashboard y la tabla de priorización.
    """
    resumen = (
        predios_con_localidad.groupby("localidad_asignada")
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
    ruta_loca = RAIZ / "data" / "raw" / "loca.gpkg"

    print("Cargando datos de prueba ...")
    predios = gpd.read_file(ruta_predios)
    loca = gpd.read_file(ruta_loca)

    print(f"Predios: {len(predios):,}  ·  Localidades: {len(loca):,}")
    resultado = asignar_localidad(predios, loca)

    print("\nResumen por localidad:")
    print(resumen_por_localidad(resultado).to_string(index=False))
