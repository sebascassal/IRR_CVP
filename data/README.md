# Carpeta `data/`

Esta carpeta contiene los datos del **Sistema de Alerta Temprana de Reocupación de Predios (IRR)**.

El repositorio es **autocontenido**: los 10 datasets necesarios ya están incluidos en `data/raw/`.
Todos provienen de fuentes públicas y **pueden descargarse nuevamente** desde el portal de
**Datos Abiertos Bogotá** (`https://datosabiertos.bogota.gov.co`).

---

## Estructura

```
data/
├── raw/          Datos originales, tal como se descargan del portal (incluidos en el repo)
└── processed/    Datos procesados: localidad asignada + factores + IRR calculado
```

---

## `data/raw/` — Datasets de entrada (incluidos en el repositorio)

| Archivo incluido | Dataset original | Entidad | Registros |
|------------------|------------------|---------|-----------|
| `reasentamientos.gpkg` | Reasentamiento Humano por Alto Riesgo No Mitigable | CVP / IDECA | 19.520 |
| `loca.gpkg` | Límites de Localidades de Bogotá D.C. | IDECA | 20 |
| `unidadplaneamientolocal.gpkg` | Unidad de Planeamiento Local (UPL), POT Decreto 555/2021 | IDECA / SDP | 33 |
| `poligono_monitoreo.gpkg` | Polígono de Monitoreo de Informalidad Urbana | SDP | 281 |
| `nuse_123_invasion_terreno.csv` | Llamadas NUSE 123 — C4 Bogotá (filtradas a invasión, ≥2023) | Sec. Seguridad | 2.831 |
| `pqrsd_invasion_espacio_publico.csv` | Derechos de petición / PQRSD (filtrados a invasión/ocupación) | Sec. General | 551 |
| `barriolegalizado.gpkg` | Barrio Legalizado Bogotá D.C. | SDP / IDECA | 1.769 |
| `barrio_proceso_formalizacion.gpkg` | Barrio en Proceso de Formalización | SDHT | 65 |
| `manzanaestratificacion.gpkg` | Estratificación Socioeconómica por Manzana | UAECD / SDP | 44.260 |
| `mallavialintermedia.gpkg` | Malla Vial Intermedia — POT Decreto 555/2021 | SDP / IDU | 13.272 |
| `subsidio-mi-casa-ya-distrital.xlsx` | Subsidio Mi Casa Ya Distrital *(nota contextual)* | SDHT | 245 |

> **`loca.gpkg`** y **`unidadplaneamientolocal.gpkg`** son las capas centrales de los **dos
> geoprocesos territoriales** del pipeline (`src/geoproceso_localidad.py` y
> `src/geoproceso_upl.py`): se cruzan espacialmente con cada predio de `reasentamientos.gpkg` para
> determinar a qué localidad y a qué UPL pertenece, respectivamente. La **UPL (Unidad de
> Planeamiento Local)** es la unidad de planeamiento intermedia vigente desde el Decreto 555 de
> 2021 (reemplazó a las antiguas UPZ) y se usa como la **capa de granularidad territorial** del
> pipeline — habilita filtros más finos que la sola localidad en el dashboard y las tablas de
> resumen.

> **Nota sobre UPZ**: se evaluó incorporar una tabla de correspondencia UPZ→UPL→Localidad para
> preservar la granularidad de las 112 antiguas UPZ dentro de la UPL, pero la fuente de referencia
> proporcionada no estuvo disponible en formato reutilizable (enlace privado de Google Drive sin
> permisos públicos, y el recurso equivalente del portal de Datos Abiertos solo está disponible en
> formatos binarios comprimidos no descargables por las herramientas de este pipeline). Se decidió
> usar **UPL como la única capa de granularidad territorial**, que además es la unidad de
> planeamiento oficial y vigente del POT actual.

> **NUSE 123 y PQRSD**: los archivos originales del portal pesan ~107 MB y ~18 MB respectivamente.
> Los archivos incluidos en este repositorio ya están **filtrados** al tipo de incidente/subtema
> relacionado con invasión u ocupación indebida, para mantener el repositorio liviano.

---

## Cómo descargar los datos del portal Datos Abiertos Bogotá

1. Ingresar a **https://datosabiertos.bogota.gov.co**
2. Buscar cada dataset por su nombre exacto (columna "Dataset original" de la tabla anterior).
3. Descargar en formato **GPKG** o **SHP** (geoespaciales) o **CSV/XLSX** (tabulares).
4. Guardar los archivos en `data/raw/` con los nombres indicados en la columna "Archivo incluido".
5. Si se descargan NUSE 123 o PQRSD sin filtrar, aplicar el mismo filtro documentado en
   `src/modelo_irr.py` (función `calcular_f2`) antes de ejecutar el pipeline, o simplemente
   ejecutar el notebook/script: ambos manejan el filtrado si se les provee el archivo completo
   con las mismas columnas.

> Los nombres de las capas en el portal pueden variar ligeramente. La búsqueda por palabras clave
> ("reasentamiento", "localidades", "estratificación manzana", "malla vial intermedia",
> "barrio legalizado") permite ubicarlas.

---

## `data/processed/` — Datos generados por el pipeline

| Archivo | Descripción |
|---------|-------------|
| `piloto_IRR_completo.gpkg` | 10.145 predios del piloto (San Cristóbal, Usme, Ciudad Bolívar) con localidad asignada, los 8 factores, el IRR y la clasificación de alerta. Incluye geometría (EPSG:4326). |
| `piloto_IRR_completo.csv` | Misma información sin geometría, para inspección tabular rápida. |

Estos archivos se **regeneran automáticamente** al ejecutar el notebook o el script
`scripts/modelo_irr.py`. Se incluyen ya calculados para permitir usar el dashboard y las
visualizaciones sin necesidad de reprocesar.

---

## Sistemas de referencia espacial (CRS)

- **EPSG:4326** (WGS84): almacenamiento e intercambio de todas las capas finales.
- **EPSG:3116** (MAGNA-SIRGAS / Bogotá): cálculos métricos (distancias, áreas, buffers).
- Las capas originales del portal vienen en CRS heterogéneos (MAGNA-Bogotá local `PCS_CarMAGBOG`,
  EPSG:4686, EPSG:4326); el pipeline las homologa automáticamente a EPSG:3116 antes de cada cruce
  espacial.

---

## Licencia de los datos

Todos los datasets son de **uso abierto** bajo los términos de la política de datos abiertos del
Distrito Capital de Bogotá. La atribución corresponde a cada entidad productora indicada en las
tablas anteriores.
