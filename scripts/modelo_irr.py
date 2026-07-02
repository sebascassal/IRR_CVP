#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
modelo_irr.py
=============
Script ejecutable del pipeline completo del Índice de Riesgo de Reocupación (IRR).

Sistema de Alerta Temprana de Reocupación de Predios.
Equipo GAB · Caja de la Vivienda Popular · Reto de Datos Abiertos Bogotá 2026.

Ejecuta, desde cero, todo el proceso:
  1. Geoproceso: asigna a cada predio su localidad (cruce espacial con loca.gpkg)
  2. Filtra el universo (Estado 2 y 4) y el piloto (3 localidades)
  3. Calcula los ocho factores de riesgo (cruces espaciales con las 8 fuentes)
  4. Ensambla el IRR y clasifica la alerta
  5. Exporta los productos a outputs/

USO
---
    python scripts/modelo_irr.py
    python scripts/modelo_irr.py --raw data/raw --out outputs
"""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

try:
    import geopandas as gpd
except ImportError:
    print("ERROR: geopandas no está instalado. Ejecute: pip install -r requirements.txt")
    sys.exit(1)

# Permite importar los módulos de src/ sin necesidad de instalar el paquete
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from modelo_irr import pipeline_completo, CRS_GEO, PESOS_IRR  # noqa: E402


def cargar_fuentes(raw: Path):
    """Carga las nueve fuentes de datos desde data/raw/."""
    print("Cargando fuentes de datos ...")
    fuentes = {}
    fuentes["reasentamientos"] = gpd.read_file(raw / "reasentamientos.gpkg")
    fuentes["localidades"] = gpd.read_file(raw / "loca.gpkg")
    fuentes["upl"] = gpd.read_file(raw / "unidadplaneamientolocal.gpkg")
    fuentes["poligono_monitoreo"] = gpd.read_file(raw / "poligono_monitoreo.gpkg")
    fuentes["nuse"] = pd.read_csv(raw / "nuse_123_invasion_terreno.csv", low_memory=False)
    fuentes["pqrsd"] = pd.read_csv(raw / "pqrsd_invasion_espacio_publico.csv")
    fuentes["barrio_legalizado"] = gpd.read_file(raw / "barriolegalizado.gpkg")
    fuentes["barrio_formalizacion"] = gpd.read_file(raw / "barrio_proceso_formalizacion.gpkg")
    fuentes["estratificacion"] = gpd.read_file(raw / "manzanaestratificacion.gpkg")
    fuentes["malla_vial"] = gpd.read_file(raw / "mallavialintermedia.gpkg")

    for nombre, datos in fuentes.items():
        print(f"  [OK] {nombre:<24} {len(datos):>8,} registros")
    return fuentes


def exportar_resultados(gdf: "gpd.GeoDataFrame", processed: Path, out: Path):
    """Guarda los productos: GeoPackage/CSV procesados y outputs del reto."""
    processed.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    # Datos procesados completos
    gdf.to_file(processed / "piloto_IRR_completo.gpkg", driver="GPKG")
    pd.DataFrame(gdf.drop(columns="geometry")).to_csv(
        processed / "piloto_IRR_completo.csv", index=False, encoding="utf-8-sig")
    print(f"  [OK] data/processed/piloto_IRR_completo.gpkg ({len(gdf):,} predios)")

    # Tabla de priorización (Excel)
    cols_tabla = [c for c in [
        "ID_Reasentamientos", "localidad_asignada", "upl_codigo", "upl_nombre",
        "upl_sector", "estado_label", "area_m2",
        "f1_intensidad_ocupacion", "f2_ciudadano_upz", "f3_estado_temprano",
        "f4_lote_grande", "f5_ausencia_legalizacion", "f6_polo_atraccion",
        "f7_presion_estrato_renorm", "f8_dist_vial", "IRR", "alerta"
    ] if c in gdf.columns]
    tabla = gdf[cols_tabla].sort_values("IRR", ascending=False).reset_index(drop=True)

    ruta_xlsx = out / "tabla_priorizacion_IRR.xlsx"
    with pd.ExcelWriter(ruta_xlsx, engine="openpyxl") as writer:
        tabla.head(50).to_excel(writer, sheet_name="Top 50 ROJO", index=False)
        tabla.to_excel(writer, sheet_name="Completa", index=False)
        resumen_loc = (gdf.groupby("localidad_asignada")
                   .agg(n_total=("IRR", "count"),
                        n_rojo=("alerta", lambda x: (x == "ROJO").sum()),
                        IRR_max=("IRR", "max"), IRR_mediana=("IRR", "median"))
                   .reset_index().sort_values("n_rojo", ascending=False))
        resumen_loc.to_excel(writer, sheet_name="Resumen por localidad", index=False)
        if "upl_nombre" in gdf.columns:
            resumen_upl = (gdf.groupby(["upl_codigo", "upl_nombre", "localidad_asignada"])
                       .agg(n_total=("IRR", "count"),
                            n_rojo=("alerta", lambda x: (x == "ROJO").sum()),
                            IRR_max=("IRR", "max"), IRR_mediana=("IRR", "median"))
                       .reset_index().sort_values("n_rojo", ascending=False))
            resumen_upl.to_excel(writer, sheet_name="Resumen por UPL", index=False)
    print(f"  [OK] outputs/{ruta_xlsx.name}")

    # GeoJSON de predios ROJO
    rojo = gdf[gdf["alerta"] == "ROJO"].to_crs(CRS_GEO)
    rojo.to_file(out / "predios_alerta_roja.geojson", driver="GeoJSON")
    print(f"  [OK] outputs/predios_alerta_roja.geojson ({len(rojo)} predios)")

    # GeoJSON completo
    gdf.to_crs(CRS_GEO).to_file(out / "piloto_IRR_completo.geojson", driver="GeoJSON")
    print(f"  [OK] outputs/piloto_IRR_completo.geojson")

    # Resultados en JSON
    dist = gdf["alerta"].value_counts().to_dict()
    resultados = {
        "n_predios": int(len(gdf)),
        "distribucion": {k: int(v) for k, v in dist.items()},
        "IRR_min": round(float(gdf["IRR"].min()), 3),
        "IRR_mediana": round(float(gdf["IRR"].median()), 3),
        "IRR_max": round(float(gdf["IRR"].max()), 3),
        "pesos_IRR": PESOS_IRR,
        "por_localidad": {
            loc: int((gdf["localidad_asignada"] == loc).sum())
            for loc in gdf["localidad_asignada"].unique()
        },
    }
    with open(out / "resultados_ejecucion.json", "w", encoding="utf-8") as f:
        json.dump(resultados, f, ensure_ascii=False, indent=2)
    print(f"  [OK] outputs/resultados_ejecucion.json")

    return resultados


def main():
    parser = argparse.ArgumentParser(
        description="Pipeline completo del Índice de Riesgo de Reocupación (IRR)")
    parser.add_argument("--raw", default="data/raw", help="Carpeta de datos crudos")
    parser.add_argument("--processed", default="data/processed", help="Carpeta de datos procesados")
    parser.add_argument("--out", default="outputs", help="Carpeta de salida")
    args = parser.parse_args()

    raw = Path(args.raw)
    processed = Path(args.processed)
    out = Path(args.out)

    print("=" * 64)
    print("  ÍNDICE DE RIESGO DE REOCUPACIÓN (IRR) — Pipeline completo")
    print("  Equipo GAB · Caja de la Vivienda Popular · Datos Abiertos 2026")
    print("=" * 64)
    print()

    fuentes = cargar_fuentes(raw)

    print("\nEjecutando el pipeline ...")
    resultado = pipeline_completo(
        fuentes["reasentamientos"], fuentes["localidades"], fuentes["upl"], fuentes["poligono_monitoreo"],
        fuentes["nuse"], fuentes["pqrsd"], fuentes["barrio_legalizado"],
        fuentes["barrio_formalizacion"], fuentes["estratificacion"], fuentes["malla_vial"],
    )

    print(f"\nDistribución final:")
    dist = resultado["alerta"].value_counts()
    for nivel in ["ROJO", "AMARILLO", "VERDE"]:
        n = int(dist.get(nivel, 0))
        print(f"  {nivel:<10} {n:6,} ({n/len(resultado)*100:5.1f}%)")
    print(f"  IRR máximo: {resultado['IRR'].max():.3f}")

    print("\nExportando productos ...")
    resultados = exportar_resultados(resultado, processed, out)

    print("\n" + "=" * 64)
    print("  Pipeline completado con éxito.")
    print(f"  Predios en alerta ROJA: {resultados['distribucion'].get('ROJO', 0)}")
    print("=" * 64)


if __name__ == "__main__":
    main()
