# Diccionario de variables

Definición de cada columna usada a lo largo del pipeline del IRR, su fuente de
origen, y el tratamiento aplicado en caso de valores nulos o ausencia de la fuente.

---

## Variables de identificación y geoproceso

| Variable | Fuente | Tipo | Descripción | Tratamiento si falta |
|---|---|---|---|---|
| `ID_Reasentamientos` | CVP / IDECA | texto | Identificador del registro de reasentamiento | Requerido; sin tratamiento de nulos |
| `Estado` | CVP / IDECA | entero | Fase administrativa: 1=En proceso, 2=Terminado, 3=Cierre s/reasentamiento, 4=Adquisición IDIGER | Requerido para el filtro de universo |
| `estado_label` | *(derivada)* | texto | Etiqueta legible del campo Estado (solo 2 y 4) | Se calcula con `.map()` sobre `Estado` |
| `geometry` | CVP / IDECA | geometría (MultiPolygon) | Ubicación geográfica del predio | Registro descartado si es nula; reparado con `buffer(0)` si es inválida |
| `localidad_asignada` | **loca.gpkg (IDECA)** — geoproceso | texto | Localidad de Bogotá asignada por cruce espacial (centroide del predio) | Ver `src/geoproceso_localidad.py`: cruce directo `within`, fallback `sjoin_nearest` — cobertura 100% |
| `cod_localidad` | **loca.gpkg (IDECA)** — geoproceso | texto (2 dígitos) | Código numérico oficial de la localidad | Asignado junto con `localidad_asignada` |
| `upl_codigo` | **unidadplaneamientolocal.gpkg (IDECA/SDP)** — geoproceso | texto | Código oficial de la Unidad de Planeamiento Local (p. ej. "UPL04") asignada por cruce espacial | Ver `src/geoproceso_upl.py`: mismo método que localidad — cruce directo `within`, fallback `sjoin_nearest` — cobertura 100% |
| `upl_nombre` | **unidadplaneamientolocal.gpkg (IDECA/SDP)** — geoproceso | texto | Nombre de la UPL (p. ej. "Lucero"). Es la **capa de granularidad territorial** del pipeline | Asignado junto con `upl_codigo` |
| `upl_sector` | **unidadplaneamientolocal.gpkg (IDECA/SDP)** — geoproceso | texto | Sector agregado de planeación al que pertenece la UPL (agrupación de varias UPL, p. ej. "Sector Sur Oriente") | Asignado junto con `upl_codigo` |

---

## Factores del IRR

| Variable | Fuente | Tipo | Descripción | Tratamiento si falta |
|---|---|---|---|---|
| `f1_intensidad_ocupacion` | SDP — Polígono Monitoreo Informalidad | float [0,1] | Suma normalizada de ocupación provisional + en proceso, por cruce espacial `within` | 0 si el predio no cae en ningún polígono de monitoreo |
| `ocupacion_activa` | *(derivada de F1)* | float | Suma cruda antes de normalizar | — |
| `f2_ciudadano_upz` | NUSE 123 + PQRSD, agregados por localidad | float [0,1] | Señal ciudadana de invasión: 70% NUSE + 30% PQRSD, normalizada por el máximo del piloto | 0 si la localidad no tiene registros en ninguna fuente |
| `f3_estado_temprano` | CVP / IDECA | binaria {0,1} | 1 si `Estado`=4 (Adquisición IDIGER) | Requerido; se calcula directamente de `Estado` |
| `f4_lote_grande` | *(derivada de geometría)* | binaria {0,1} | 1 si `area_m2` > mediana del piloto | Requiere geometría válida |
| `area_m2` | *(derivada de geometría, EPSG:3116)* | float | Área real del predio en metros cuadrados | Calculada con `.geometry.area` tras reproyección |
| `f5_ausencia_legalizacion` | SDP/IDECA — Barrio Legalizado | float [0,1] | 1 − (nº barrios legalizados en radio 300m / máximo del piloto) | 0.5 (valor neutro) si la capa no está disponible |
| `n_barrios_leg_300m` | *(derivada de F5)* | entero | Conteo crudo de barrios legalizados en el buffer | — |
| `f6_polo_atraccion` | SDHT — Barrio Proceso Formalización | binaria {0,1} | 1 si hay un barrio en formalización a ≤200m (vecino más cercano) | 0 si la capa no está disponible |
| `dist_barrio_for_m` | *(derivada de F6)* | float (metros) | Distancia al barrio en formalización más cercano | — |
| `f7_presion_estrato_renorm` | UAECD — Estratificación Manzana | float [0,1] | Proporción de manzanas E1-E2 en radio 500m, renormalizada al rango efectivo del piloto | 0.5 (valor neutro) si la capa no está disponible |
| `f7_estrato_raw` | *(derivada de F7, antes de renormalizar)* | float [0,1] | Proporción cruda sin renormalizar | — |
| `f8_dist_vial` | SDP/IDU — Malla Vial Intermedia | float [0,1] | Distancia a la vía más cercana (vecino más cercano) / percentil 95 | 0.4 (valor neutro) si la capa no está disponible |
| `dist_vial_m` | *(derivada de F8)* | float (metros) | Distancia cruda a la malla vial | — |

---

## Resultado del índice

| Variable | Tipo | Descripción |
|---|---|---|
| `IRR` | float [0,1] | Suma ponderada de los 8 factores: `F1·0.23 + F2·0.18 + F3·0.20 + F4·0.13 + F5·0.06 + F6·0.09 + F7·0.07 + F8·0.04` |
| `alerta` | texto | ROJO (IRR>0.65) / AMARILLO (0.35<IRR≤0.65) / VERDE (IRR≤0.35) |

---

## Nota técnica sobre geometrías de línea

Las funciones que usan capas de tipo `LineString`/`MultiLineString` (F6 con barrios de
formalización — polígonos — y F8 con malla vial — líneas) usan `sjoin_nearest` en vez de
`unary_union + distance`. Además, **no se aplica `buffer(0)`** a la malla vial: esa operación es
un truco válido únicamente para reparar polígonos autointersectados, pero aplicada a geometrías de
línea produce geometrías vacías y corrompe el cálculo de distancias sin generar un error visible.
Ver `docs/metodologia_IRR.md`, Sección 4.8, para el detalle completo de este hallazgo técnico.
