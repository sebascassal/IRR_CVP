# -*- coding: utf-8 -*-
"""
modelo_irr.py
==============
Módulo principal del Índice de Riesgo de Reocupación (IRR).

Contiene las funciones que calculan los ocho factores de riesgo y ensamblan
el índice final, a partir de las capas geoespaciales crudas del portal de
Datos Abiertos Bogotá.

Equipo GAB · Caja de la Vivienda Popular · Reto de Datos Abiertos Bogotá 2026
"""

from __future__ import annotations

import unicodedata
import warnings

import geopandas as gpd
import numpy as np
import pandas as pd

CRS_GEO = "EPSG:4326"
CRS_METRICO = "EPSG:3116"

# Pesos del IRR (validados con PCA + Regresión Logística Ridge + Random Forest)
PESOS_IRR = {
    "f1_intensidad_ocupacion":   0.23,
    "f2_ciudadano_upz":          0.18,
    "f3_estado_temprano":        0.20,
    "f4_lote_grande":            0.13,
    "f5_ausencia_legalizacion":  0.06,
    "f6_polo_atraccion":         0.09,
    "f7_presion_estrato_renorm": 0.07,
    "f8_dist_vial":              0.04,
}

UMBRAL_ROJO = 0.65
UMBRAL_AMARILLO = 0.35

LOCALIDADES_PILOTO = {"SAN CRISTOBAL", "USME", "CIUDAD BOLIVAR"}


def normalizar_texto(s: str) -> str:
    """Elimina tildes, convierte a mayúsculas y recorta espacios."""
    if not isinstance(s, str):
        return ""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", s)
        if unicodedata.category(c) != "Mn"
    )
    return sin_tildes.upper().strip()


def clasificar_alerta(irr: float) -> str:
    """Traduce el valor del IRR al semáforo de alerta."""
    if irr > UMBRAL_ROJO:
        return "ROJO"
    if irr > UMBRAL_AMARILLO:
        return "AMARILLO"
    return "VERDE"


# ─────────────────────────────────────────────────────────────────────────────
# FACTOR F1 — Intensidad de ocupación informal
# ─────────────────────────────────────────────────────────────────────────────
def calcular_f1(piloto_m: gpd.GeoDataFrame, poligono_monitoreo: gpd.GeoDataFrame,
                 cent_m: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Cruza el centroide del predio con el Polígono de Monitoreo de Informalidad (SDP)."""
    pol_m = poligono_monitoreo.to_crs(CRS_METRICO).copy()
    pol_m["geometry"] = pol_m.geometry.buffer(0)

    cruce = gpd.sjoin(
        cent_m.reset_index(drop=True),
        pol_m[["ocuprovisi", "ocueproces", "geometry"]],
        how="left", predicate="within"
    )
    agg = cruce.groupby("i").agg(
        ocuprovisi=("ocuprovisi", "max"), ocueproces=("ocueproces", "max")
    ).reindex(range(len(piloto_m))).fillna(0)

    piloto_m["ocupacion_activa"] = agg["ocuprovisi"].values + agg["ocueproces"].values
    mx = piloto_m["ocupacion_activa"].max()
    piloto_m["f1_intensidad_ocupacion"] = (
        piloto_m["ocupacion_activa"] / mx if mx > 0 else 0
    ).round(3)
    return piloto_m


# ─────────────────────────────────────────────────────────────────────────────
# FACTOR F2 — Señal ciudadana de invasión (NUSE 123 + PQRSD), por localidad
# ─────────────────────────────────────────────────────────────────────────────
def calcular_f2(piloto_m: gpd.GeoDataFrame, nuse: pd.DataFrame,
                 pqrsd: pd.DataFrame) -> gpd.GeoDataFrame:
    """
    Combina llamadas NUSE 123 (70%) y peticiones PQRSD (30%) tipificadas como
    invasión/ocupación, agregadas por localidad y normalizadas a [0,1].

    Nota metodológica: la señal se agrega a escala de LOCALIDAD (no UPZ),
    porque el geoproceso de este pipeline asigna localidad a cada predio
    (ver `geoproceso_localidad.py`). Esto reduce la granularidad de F2 a
    un valor por localidad. Una mejora futura es incorporar la capa oficial
    de límites UPZ para recuperar granularidad intralocal.
    """
    nuse = nuse.copy()
    nuse["loc_norm"] = nuse["LOCALIDAD"].apply(normalizar_texto)
    nuse_loc = nuse.groupby("loc_norm")["CANT_INCIDENTES"].sum().rename("n_nuse")

    pqrsd = pqrsd.copy()
    pqrsd["loc_norm"] = (
        pqrsd["NOMBRE_LOCALIDAD"].astype(str)
        .str.replace("ALCALDIA LOCAL DE ", "", regex=False)
        .apply(normalizar_texto)
    )
    pqrsd_loc = pqrsd.groupby("loc_norm").size().rename("n_pqrsd")

    tabla = pd.DataFrame({"n_nuse": nuse_loc, "n_pqrsd": pqrsd_loc}).fillna(0)
    tabla["f2_raw"] = tabla["n_nuse"] * 0.70 + tabla["n_pqrsd"] * 0.30
    mx = tabla["f2_raw"].max()
    tabla["f2_ciudadano"] = (tabla["f2_raw"] / mx if mx > 0 else 0).round(3)

    piloto_m["f2_ciudadano_upz"] = (
        piloto_m["localidad_asignada"].map(tabla["f2_ciudadano"]).fillna(0)
    )
    return piloto_m


# ─────────────────────────────────────────────────────────────────────────────
# FACTOR F3 — Fase administrativa temprana
# ─────────────────────────────────────────────────────────────────────────────
def calcular_f3(piloto_m: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Variable binaria: 1 si el predio está en Estado 4 (Adquisición IDIGER)."""
    piloto_m["f3_estado_temprano"] = (piloto_m["Estado"] == 4).astype(int)
    return piloto_m


# ─────────────────────────────────────────────────────────────────────────────
# FACTOR F4 — Tamaño del lote
# ─────────────────────────────────────────────────────────────────────────────
def calcular_f4(piloto_m: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Variable binaria: 1 si el área del predio supera la mediana del piloto."""
    piloto_m["area_m2"] = piloto_m.geometry.area.round(1)
    mediana = piloto_m["area_m2"].median()
    piloto_m["f4_lote_grande"] = (piloto_m["area_m2"] > mediana).astype(int)
    return piloto_m


# ─────────────────────────────────────────────────────────────────────────────
# FACTOR F5 — Ausencia de legalización circundante (radio 300 m)
# ─────────────────────────────────────────────────────────────────────────────
def calcular_f5(piloto_m: gpd.GeoDataFrame, barrio_legalizado: gpd.GeoDataFrame,
                 cent_m: gpd.GeoDataFrame, radio: int = 300) -> gpd.GeoDataFrame:
    """Cuenta barrios legalizados en un radio dado; relación inversa con el riesgo."""
    bl_m = barrio_legalizado.to_crs(CRS_METRICO).copy()
    bl_m["geometry"] = bl_m.geometry.buffer(0)

    buf = gpd.GeoDataFrame(
        {"i": range(len(piloto_m))},
        geometry=cent_m.geometry.buffer(radio), crs=CRS_METRICO
    )
    j = gpd.sjoin(buf, bl_m[["geometry"]], how="left", predicate="intersects")
    n_b = j.groupby("i").size().reindex(range(len(piloto_m))).fillna(0)

    piloto_m["n_barrios_leg_300m"] = n_b.values
    mx = piloto_m["n_barrios_leg_300m"].max()
    piloto_m["f5_ausencia_legalizacion"] = (
        1 - piloto_m["n_barrios_leg_300m"] / mx if mx > 0 else 0
    ).round(3)
    return piloto_m


# ─────────────────────────────────────────────────────────────────────────────
# FACTOR F6 — Polo de atracción por barrio en formalización (radio 200 m)
# ─────────────────────────────────────────────────────────────────────────────
def calcular_f6(piloto_m: gpd.GeoDataFrame, barrio_formalizacion: gpd.GeoDataFrame,
                 cent_m: gpd.GeoDataFrame, radio: int = 200) -> gpd.GeoDataFrame:
    """Variable binaria: 1 si hay un barrio en proceso de formalización cercano."""
    bf_m = barrio_formalizacion.to_crs(CRS_METRICO).copy()
    bf_m = bf_m[["geometry"]].reset_index(drop=True)
    bf_m["geometry"] = bf_m.geometry.buffer(0)

    nearest = gpd.sjoin_nearest(cent_m, bf_m, how="left", distance_col="dist_barrio_for_m")
    nearest = nearest.sort_values("dist_barrio_for_m").drop_duplicates(subset="i", keep="first")
    nearest = nearest.sort_values("i")

    piloto_m["dist_barrio_for_m"] = nearest["dist_barrio_for_m"].values.round(1)
    piloto_m["f6_polo_atraccion"] = (piloto_m["dist_barrio_for_m"] <= radio).astype(int)
    return piloto_m


# ─────────────────────────────────────────────────────────────────────────────
# FACTOR F7 — Presión de demanda estrato 1-2 (radio 500 m), renormalizado
# ─────────────────────────────────────────────────────────────────────────────
def calcular_f7(piloto_m: gpd.GeoDataFrame, estratificacion: gpd.GeoDataFrame,
                 cent_m: gpd.GeoDataFrame, radio: int = 500) -> gpd.GeoDataFrame:
    """
    Proporción de manzanas de estrato 1-2 en un radio dado. Se renormaliza en
    el rango efectivo real del piloto (no [0,1] teórico), porque el
    diagnóstico estadístico mostró que la variable puede estar comprimida.
    """
    est_m = estratificacion.to_crs(CRS_METRICO).copy()
    est_m["geometry"] = est_m.geometry.buffer(0)
    mz12 = est_m[est_m["ESTRATO"].isin([1, 2])]

    buf = gpd.GeoDataFrame(
        {"i": range(len(piloto_m))},
        geometry=cent_m.geometry.buffer(radio), crs=CRS_METRICO
    )
    j_tot = gpd.sjoin(buf, est_m[["geometry"]], how="left", predicate="intersects")
    j_12 = gpd.sjoin(buf, mz12[["geometry"]], how="left", predicate="intersects")
    n_tot = j_tot.groupby("i").size().reindex(range(len(piloto_m))).fillna(1)
    n_12 = j_12.groupby("i").size().reindex(range(len(piloto_m))).fillna(0)

    f7_raw = (n_12 / n_tot).values.round(3)
    piloto_m["f7_estrato_raw"] = f7_raw

    rmin, rmax = f7_raw.min(), f7_raw.max()
    rango = (rmax - rmin) if (rmax - rmin) > 0 else 1
    piloto_m["f7_presion_estrato_renorm"] = (
        (piloto_m["f7_estrato_raw"] - rmin) / rango
    ).clip(0, 1).round(3)
    return piloto_m


# ─────────────────────────────────────────────────────────────────────────────
# FACTOR F8 — Distancia a la malla vial intermedia
# ─────────────────────────────────────────────────────────────────────────────
def calcular_f8(piloto_m: gpd.GeoDataFrame, malla_vial: gpd.GeoDataFrame,
                 cent_m: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Distancia del predio a la vía más cercana, normalizada por el percentil 95.

    Usa `sjoin_nearest` (no `unary_union` + `distance`) porque la malla vial
    intermedia del portal contiene topología que puede invalidar la unión
    geométrica global; `sjoin_nearest` es robusto a ese problema y además
    más eficiente para capas de líneas con miles de segmentos.
    """
    # NOTA: no se aplica buffer(0) aquí — la malla vial es de tipo LineString y
    # buffer(0) sobre líneas produce geometrías vacías (el truco de reparación
    # buffer(0) solo es válido para polígonos autointersectados).
    mv_m = malla_vial.to_crs(CRS_METRICO).copy()
    mv_m = mv_m[["geometry"]].reset_index(drop=True)

    nearest = gpd.sjoin_nearest(cent_m, mv_m, how="left", distance_col="dist_vial_m")
    nearest = nearest.sort_values("dist_vial_m").drop_duplicates(subset="i", keep="first")
    nearest = nearest.sort_values("i")

    piloto_m["dist_vial_m"] = nearest["dist_vial_m"].values.round(1)
    p95 = np.percentile(piloto_m["dist_vial_m"], 95)
    piloto_m["f8_dist_vial"] = np.clip(piloto_m["dist_vial_m"] / p95, 0, 1).round(3)
    return piloto_m


# ─────────────────────────────────────────────────────────────────────────────
# ENSAMBLAJE DEL ÍNDICE
# ─────────────────────────────────────────────────────────────────────────────
def calcular_irr(piloto: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Calcula el IRR y la alerta a partir de los ocho factores ya presentes."""
    faltantes = [f for f in PESOS_IRR if f not in piloto.columns]
    if faltantes:
        raise ValueError(f"Faltan columnas de factores: {faltantes}")

    piloto = piloto.copy()
    piloto["IRR"] = sum(piloto[f] * w for f, w in PESOS_IRR.items())
    piloto["IRR"] = piloto["IRR"].clip(0, 1).round(3)
    piloto["alerta"] = piloto["IRR"].apply(clasificar_alerta)
    return piloto


def pipeline_completo(
    reasentamientos: gpd.GeoDataFrame,
    localidades: gpd.GeoDataFrame,
    upl: gpd.GeoDataFrame,
    poligono_monitoreo: gpd.GeoDataFrame,
    nuse: pd.DataFrame,
    pqrsd: pd.DataFrame,
    barrio_legalizado: gpd.GeoDataFrame,
    barrio_formalizacion: gpd.GeoDataFrame,
    estratificacion: gpd.GeoDataFrame,
    malla_vial: gpd.GeoDataFrame,
    localidades_piloto: set = None,
) -> gpd.GeoDataFrame:
    """
    Ejecuta el pipeline completo: geoproceso de localidad y de UPL, filtro de
    universo y piloto, cálculo de los ocho factores, y ensamblaje del IRR.

    La UPL (Unidad de Planeamiento Local) es la capa de granularidad
    territorial intermedia del pipeline: más fina que la localidad, y es la
    unidad de planeamiento vigente desde el Decreto 555 de 2021 (reemplazó a
    las antiguas UPZ).

    Returns
    -------
    GeoDataFrame
        Piloto con todas las columnas de factores, IRR y alerta, en CRS
        EPSG:4326.
    """
    from geoproceso_localidad import asignar_localidad
    from geoproceso_upl import asignar_upl

    warnings.filterwarnings("ignore", category=UserWarning)
    if localidades_piloto is None:
        localidades_piloto = LOCALIDADES_PILOTO

    print("  [1/10] Geoproceso: asignando localidad a cada predio ...")
    reas = asignar_localidad(reasentamientos, localidades)

    print("  [2/10] Geoproceso: asignando UPL a cada predio (granularidad territorial) ...")
    reas = asignar_upl(reas, upl)

    print("  [3/10] Filtrando universo (Estado 2 y 4) y piloto territorial ...")
    universo = reas[reas["Estado"].isin([2, 4])].copy()
    universo["estado_label"] = universo["Estado"].map(
        {2: "Reasentamiento Terminado", 4: "Adquisición IDIGER"})
    piloto = universo[universo["localidad_asignada"].isin(localidades_piloto)].copy()
    piloto = piloto.reset_index(drop=True)
    print(f"        Piloto: {len(piloto):,} predios en {sorted(localidades_piloto)}")
    print(f"        UPL distintas en el piloto: {piloto['upl_codigo'].nunique()}")

    piloto_m = piloto.to_crs(CRS_METRICO)
    piloto_m["geometry"] = piloto_m.geometry.buffer(0)
    cent_m = gpd.GeoDataFrame(
        {"i": range(len(piloto_m))}, geometry=piloto_m.geometry.centroid, crs=CRS_METRICO
    )

    print("  [4/10] Factor F1 — intensidad de ocupación informal ...")
    piloto_m = calcular_f1(piloto_m, poligono_monitoreo, cent_m)

    print("  [5/10] Factor F2 — señal ciudadana (NUSE 123 + PQRSD) ...")
    piloto_m = calcular_f2(piloto_m, nuse, pqrsd)

    print("  [6/10] Factor F3 — fase administrativa temprana ...")
    piloto_m = calcular_f3(piloto_m)

    print("  [7/10] Factor F4 — tamaño del lote ...")
    piloto_m = calcular_f4(piloto_m)

    print("  [8/10] Factor F5 — ausencia de legalización circundante ...")
    piloto_m = calcular_f5(piloto_m, barrio_legalizado, cent_m)

    print("  [9/10] Factor F6 — polo de atracción por formalización ...")
    piloto_m = calcular_f6(piloto_m, barrio_formalizacion, cent_m)

    print("  [10/10] Factor F7 — presión de demanda (renormalizado) y F8 — malla vial ...")
    piloto_m = calcular_f7(piloto_m, estratificacion, cent_m)
    piloto_m = calcular_f8(piloto_m, malla_vial, cent_m)

    print("        Calculando el IRR ...")
    piloto_m = calcular_irr(piloto_m)

    return piloto_m.to_crs(CRS_GEO)
