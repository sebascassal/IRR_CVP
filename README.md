# Sistema de Alerta Temprana de Reocupación de Predios (IRR)

**Caja de la Vivienda Popular (CVP) · Dirección de Reasentamientos · Contrato 296/2026**
**Reto de Datos Abiertos Bogotá 2026**
**Propuesta del Equipo GAB**

---

## 1. Descripción del problema abordado

Cuando la Caja de la Vivienda Popular (CVP) reasienta a una familia que habita en una zona de
**Alto Riesgo No Mitigable (ARNM)**, el predio que la familia desocupa entra en un ciclo
administrativo de transferencia entre cuatro instituciones —**CVP → DADEP → SDA → IDIGER**— que
puede tardar varios meses en completarse. Durante ese intervalo, el predio permanece vacío, sin uso
definitivo y **sin un procedimiento formal de seguimiento post-entrega**.

La consecuencia observable es que **algunos predios recuperados son reocupados ilegalmente** antes
de que el Estado complete el ciclo de saneamiento, lo que reinicia desde cero el proceso de
desalojo, adquisición y aseguramiento del predio.

**Pregunta analítica:**
> ¿Qué predios recuperados por reasentamiento en zonas ARNM presentan mayor probabilidad de ser
> reocupados ilegalmente durante el período de transferencia institucional, y en qué orden deben
> priorizarse las visitas de verificación del equipo de Reasentamientos?

**Solución propuesta:**
El **Índice de Riesgo de Reocupación (IRR)** combina ocho factores de riesgo —derivados de nueve
fuentes de datos públicas— para asignar a cada predio un puntaje entre 0 y 1, traducido en un
semáforo operativo:

| Nivel | Rango IRR | Protocolo |
|-------|-----------|-----------|
| 🔴 ROJO | IRR > 0.65 | Visita de verificación **inmediata** |
| 🟡 AMARILLO | 0.35 < IRR ≤ 0.65 | Seguimiento **mensual** |
| 🟢 VERDE | IRR ≤ 0.35 | Seguimiento **semestral** |

---

## 2. Fuentes de datos utilizadas

Todas las fuentes provienen del portal **[Datos Abiertos Bogotá](https://datosabiertos.bogota.gov.co)**.
El repositorio es **autocontenido**: los once datasets están incluidos en `data/raw/` y pueden
también descargarse nuevamente del portal (ver `data/README.md`).

| # | Dataset | Entidad | Registros | Uso en el pipeline |
|---|---------|---------|-----------|---------------------|
| 1 | Reasentamiento Humano por ARNM | CVP / IDECA | 19.520 | Universo + F3 |
| 2 | **Localidades de Bogotá (`loca.gpkg`)** | IDECA | 20 | **Geoproceso de localidad** |
| 3 | **Unidades de Planeamiento Local (`unidadplaneamientolocal.gpkg`)** | IDECA / SDP | 33 | **Geoproceso de UPL — granularidad territorial** |
| 4 | Polígono de Monitoreo de Informalidad Urbana | SDP | 281 | F1 (23%) |
| 5 | Llamadas NUSE 123 — C4 Bogotá (filtrado a invasión) | Sec. Seguridad | 2.831 | F2 (18%, 70%) |
| 6 | PQRSD / Derechos de petición (filtrado a invasión/ocupación) | Sec. General | 551 | F2 (18%, 30%) |
| 7 | Barrio Legalizado Bogotá D.C. | SDP / IDECA | 1.769 | F5 (6%) |
| 8 | Barrio en Proceso de Formalización | SDHT | 65 | F6 (9%) |
| 9 | Estratificación Socioeconómica por Manzana | UAECD / SDP | 44.260 | F7 (7%) |
| 10 | Malla Vial Intermedia — POT D.555/2021 | SDP / IDU | 13.272 | F8 (4%) |
| 11 | Subsidio Mi Casa Ya Distrital | SDHT | 245 | Nota contextual (no entra al IRR) |

---

## 3. Metodología general del análisis

### 3.1 Geoproceso territorial: localidad y UPL

Antes de cualquier cálculo, cada uno de los 19.520 predios se cruza espacialmente con **dos**
capas territoriales oficiales:

1. **Localidad** (`src/geoproceso_localidad.py`): cruce con `loca.gpkg` (IDECA, 20 localidades).
   Es el nivel administrativo principal de la ciudad y define el filtro del piloto.
2. **UPL — Unidad de Planeamiento Local** (`src/geoproceso_upl.py`): cruce con
   `unidadplaneamientolocal.gpkg` (IDECA/SDP, 33 unidades). Las UPL son la unidad de planeamiento
   intermedia vigente desde el **Decreto 555 de 2021** (nuevo POT de Bogotá), que reemplazó a las
   antiguas UPZ. Se usan como la **capa de granularidad territorial** del pipeline: son más finas
   que la localidad y permiten distinguir sub-zonas dentro de una misma localidad.

   > **Nota metodológica**: se evaluó usar la tabla de correspondencia UPZ→UPL→Localidad para
   > preservar la granularidad de las antiguas 112 UPZ, pero la fuente de referencia no estuvo
   > disponible en un formato reutilizable en este ciclo del proyecto (enlace privado sin acceso
   > público). Se optó por usar **UPL como capa de granularidad territorial única**, que es además
   > la unidad de planeamiento vigente y oficial del POT actual.

**Estrategia de cruce** (idéntica para ambos geoprocesos):
1. Cruce directo: centroide del predio DENTRO de un polígono (`predicate="within"`), en CRS
   métrico EPSG:3116.
2. Vecino más cercano (`sjoin_nearest`) como respaldo para los predios cuyo centroide no cae
   dentro de ningún polígono (imprecisión de borde).
3. **Resultado: 100% de cobertura** en ambos geoprocesos — 19.517 predios por cruce directo,
   3 por vecino más cercano, sobre 19.520 totales.

### 3.2 Universo y piloto

- **Universo CVP**: 19.520 predios.
- **Elegibles** (Estado 2 = Reasentamiento Terminado, Estado 4 = Adquisición IDIGER): 12.377.
- **Piloto** (3 localidades: San Cristóbal, Usme, Ciudad Bolívar): **10.145 predios**.
- **Granularidad UPL en el piloto**: **8 UPL distintas** dentro de las 3 localidades —
  Arborizadora, Lucero, Cuenca del Tunjuelo y Tunjuelito (Ciudad Bolívar); San Cristóbal y
  Cerros Orientales (San Cristóbal); Usme-Entrenubes y Rafael Uribe (Usme, predios de borde).

### 3.3 Los ocho factores del IRR

| Factor | Descripción | Fuente | Peso |
|--------|-------------|--------|------|
| F1 | Intensidad de ocupación informal en el sector | SDP (polígono monitoreo) | 0.23 |
| F2 | Señal ciudadana de invasión (NUSE 123 + PQRSD), por localidad | Sec. Seguridad / Sec. General | 0.18 |
| F3 | Fase administrativa temprana (Adquisición IDIGER) | CVP (campo Estado) | 0.20 |
| F4 | Tamaño del lote (mayor a la mediana) | Geometría del predio | 0.13 |
| F5 | Ausencia de barrios legalizados circundantes (300 m) | Barrio Legalizado | 0.06 |
| F6 | Polo de atracción por barrio en formalización (200 m) | Barrio en Formalización | 0.09 |
| F7 | Presión de demanda por estrato 1–2, renormalizado (500 m) | Estratificación Manzana | 0.07 |
| F8 | Distancia a la malla vial (menor control) | Malla Vial Intermedia | 0.04 |

**Fórmula:**
```
IRR = F1·0.23 + F2·0.18 + F3·0.20 + F4·0.13 + F5·0.06 + F6·0.09 + F7·0.07 + F8·0.04
```

> El cálculo del IRR **no depende de la UPL** — la UPL es una capa de metadatos territoriales que
> se asigna a cada predio para habilitar filtros y agregaciones más finas (dashboard, tablas de
> resumen), no un factor del índice.

### 3.4 Validación estadística de los pesos

Los pesos fueron validados con tres métodos aplicados sobre los 10.145 predios del piloto
(ver `docs/diagnostico_estadistico.html`):

- **PCA**: 3 componentes con eigenvalor λ > 1 explican ~63% de la varianza — confirma que los
  factores no son redundantes.
- **Regresión Logística Ridge**: AUC-ROC ≈ 0.9999 (advertencia: el umbral 0.65 fue definido por
  diseño, no inferido de datos externos).
- **Random Forest**: destaca F3 (fase administrativa) como el factor más discriminante empírico.

### 3.5 Resultados del piloto

| Nivel | Predios | % |
|-------|---------|---|
| 🔴 ROJO | 823 | 8.1 % |
| 🟡 AMARILLO | 7.232 | 71.3 % |
| 🟢 VERDE | 2.090 | 20.6 % |

**Predios ROJO por localidad**: Ciudad Bolívar (760, tasa 10.5%), Usme (17, tasa 2.2%),
San Cristóbal (46, tasa 2.1%).

**Lectura con granularidad UPL** (lo que la localidad por sí sola no revela):

| UPL | Localidad | Predios | ROJO | Tasa |
|-----|-----------|---------|------|------|
| Arborizadora | Ciudad Bolívar | 4.298 | 567 | 13.2% |
| **Cuenca del Tunjuelo** | Ciudad Bolívar | 207 | 76 | **36.7%** |
| Lucero | Ciudad Bolívar | 2.699 | 117 | 4.3% |
| San Cristóbal | San Cristóbal | 1.263 | 39 | 3.1% |

Cuenca del Tunjuelo tiene la tasa de riesgo más alta del piloto (36.7%), un hallazgo que queda
completamente invisible si solo se mira Ciudad Bolívar de forma agregada (10.5%). Esta es
precisamente la ganancia de conservar la granularidad UPL.

### 3.6 Sistema de referencia espacial

- **EPSG:4326** (WGS84): almacenamiento e intercambio.
- **EPSG:3116** (MAGNA-SIRGAS / Bogotá): cálculos métricos (distancias, áreas, buffers).

---

## 4. Instrucciones para ejecutar el código

### Opción A — Google Colab, clonando desde GitHub (recomendada)

**No requiere montar Google Drive.** El notebook clona el repositorio directamente desde GitHub
en la máquina virtual de Colab.

1. Abrir [Google Colab](https://colab.research.google.com) → `Archivo → Abrir notebook → GitHub`,
   o subir manualmente `notebooks/IRR_Sistema_Alerta_Temprana_CVP_2026.ipynb`.
2. En la primera celda de parámetros, reemplazar `REPO_URL` por la URL real de este repositorio:
   ```python
   REPO_URL = "https://github.com/<usuario>/IRR-alerta-reocupacion.git"
   ```
3. Ejecutar todas las celdas en orden (`Entorno de ejecución → Ejecutar todo`). El notebook clona
   el repositorio, instala dependencias, carga los datos incluidos y ejecuta el pipeline completo.

### Opción B — Entorno local con conda

```bash
git clone https://github.com/<usuario>/IRR-alerta-reocupacion.git
cd IRR-alerta-reocupacion

conda env create -f environment.yml
conda activate irr-cvp

python scripts/modelo_irr.py --raw data/raw --out outputs
```

### Opción C — Entorno local con pip

```bash
git clone https://github.com/<usuario>/IRR-alerta-reocupacion.git
cd IRR-alerta-reocupacion

python -m venv venv
source venv/bin/activate        # En Windows: venv\Scripts\activate
pip install -r requirements.txt

python scripts/modelo_irr.py --raw data/raw --out outputs
```

El script imprime en consola el progreso de cada paso (los dos geoprocesos, los ocho factores, el
IRR) y genera todos los productos en `outputs/` y `data/processed/`.

### Ver el dashboard

El dashboard interactivo **no requiere ejecución**: abrir directamente `outputs/dashboard_IRR.html`
en cualquier navegador moderno (requiere conexión a internet para el mapa base). Permite filtrar
por nivel de alerta, enfocar por **UPL** (granularidad fina) o por **localidad** (agregado), rotar
las prioridades de visita de 10 en 10, marcar predios como visitados y exportar la selección a CSV.

### Ejecutar las pruebas de los geoprocesos

```bash
python src/geoproceso_localidad.py
python src/geoproceso_upl.py
```

---

## 5. Estructura del repositorio

```
IRR-alerta-reocupacion/
│
├── README.md                     Este archivo
├── requirements.txt              Dependencias pip
├── environment.yml               Entorno conda
├── LICENSE                       Licencia MIT
├── CITATION.cff                  Metadatos de citación
├── .gitignore
│
├── data/
│   ├── README.md                 Instrucciones de acceso y descarga de datos
│   ├── raw/                      Datasets originales (incluidos, 11 archivos)
│   │   ├── reasentamientos.gpkg
│   │   ├── loca.gpkg                          ← Localidades (geoproceso)
│   │   ├── unidadplaneamientolocal.gpkg       ← UPL (geoproceso, granularidad)
│   │   ├── poligono_monitoreo.gpkg
│   │   ├── nuse_123_invasion_terreno.csv
│   │   ├── pqrsd_invasion_espacio_publico.csv
│   │   ├── barriolegalizado.gpkg
│   │   ├── barrio_proceso_formalizacion.gpkg
│   │   ├── manzanaestratificacion.gpkg
│   │   ├── mallavialintermedia.gpkg
│   │   └── subsidio-mi-casa-ya-distrital.xlsx
│   └── processed/                Datos con localidad, UPL e IRR calculados
│       ├── piloto_IRR_completo.gpkg
│       └── piloto_IRR_completo.csv
│
├── notebooks/
│   └── IRR_Sistema_Alerta_Temprana_CVP_2026.ipynb   Pipeline completo, clona desde GitHub
│
├── scripts/
│   └── modelo_irr.py             Pipeline ejecutable end-to-end (sin Jupyter)
│
├── src/                          Módulos reutilizables
│   ├── __init__.py
│   ├── geoproceso_localidad.py   Asignación de localidad (cruce espacial)
│   ├── geoproceso_upl.py         Asignación de UPL — granularidad territorial (cruce espacial)
│   ├── modelo_irr.py             Cálculo de los 8 factores y ensamblaje del IRR
│   ├── limpieza.py                Normalización y validación
│   ├── geo_utils.py              Utilidades geoespaciales
│   └── senal_ciudadana_upz.py    Utilidades de señal ciudadana (referencia histórica)
│
├── outputs/                      Productos generados
│   ├── dashboard_IRR.html        Dashboard interactivo (filtros por UPL y localidad)
│   ├── tabla_priorizacion_IRR.xlsx   Incluye hojas Resumen por localidad y Resumen por UPL
│   ├── predios_alerta_roja.geojson
│   ├── piloto_IRR_completo.geojson
│   ├── diagnostico_estadistico.png
│   └── resultados_ejecucion.json
│
└── docs/                         Documentación y entregables
    ├── metodologia_IRR.md        Documento metodológico detallado
    ├── diccionario_variables.md  Diccionario de campos y factores
    ├── diagnostico_estadistico.html
    ├── infografia_IRR.html
    ├── formulario_caracterizacion.docx
    ├── nota_tecnica_integracion.docx
    └── resultados_IRR.json
```

---

## Créditos

**Equipo GAB** — Caja de la Vivienda Popular, Dirección de Reasentamientos.
Reto de Datos Abiertos Bogotá 2026. Bogotá D.C., 2026.

Datos: portal [Datos Abiertos Bogotá](https://datosabiertos.bogota.gov.co), bajo licencia de uso
abierto de las entidades del Distrito Capital.
