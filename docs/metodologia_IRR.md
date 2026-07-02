# Metodología del Índice de Riesgo de Reocupación (IRR)

**Sistema de Alerta Temprana de Reocupación de Predios**
Equipo GAB · Caja de la Vivienda Popular · Reto de Datos Abiertos Bogotá 2026

---

## 1. Planteamiento

El IRR responde a un vacío operativo concreto: durante el ciclo de transferencia de un predio
recuperado por reasentamiento (CVP → DADEP → SDA → IDIGER), no existe un procedimiento formal de
seguimiento que permita anticipar y prevenir la reocupación ilegal. El índice prioriza, entre miles
de predios, cuáles visitar primero con la capacidad operativa limitada del equipo de campo.

---

## 2. Geoproceso: asignación de localidad y UPL a cada predio

Antes de construir el universo de análisis, cada uno de los 19.520 predios de la capa de
Reasentamiento Humano se cruza espacialmente con **dos** capas territoriales oficiales.

### 2.1 Localidad

Cruce con la capa oficial de **localidades de Bogotá** (`loca.gpkg`, IDECA, 20 localidades),
implementado en `src/geoproceso_localidad.py`. Define el filtro del piloto (3 localidades).

### 2.2 Unidad de Planeamiento Local (UPL)

Cruce con la capa oficial de **Unidades de Planeamiento Local** (`unidadplaneamientolocal.gpkg`,
IDECA/SDP, 33 unidades), implementado en `src/geoproceso_upl.py`. Las UPL son la unidad de
planeamiento intermedia vigente desde el **Decreto 555 de 2021** (nuevo POT de Bogotá "El Renacer
de Bogotá 2022-2035"), que reemplazó a las antiguas 112 UPZ. Se usan como la **capa de
granularidad territorial** del pipeline: dentro del piloto, las 3 localidades se abren en
**8 UPL distintas**, lo que revela variación interna que el nivel de localidad oculta (ver
Sección 7).

**Decisión metodológica sobre UPZ**: se evaluó preservar la granularidad de las antiguas UPZ
mediante una tabla de correspondencia UPZ→UPL→Localidad proporcionada como referencia, pero el
recurso no estuvo disponible en un formato reutilizable dentro de este ciclo del proyecto (enlace
privado sin permisos de acceso público, y la fuente equivalente del portal de Datos Abiertos
Bogotá solo se distribuye en formatos binarios comprimidos —Shapefile en ZIP— que las
herramientas de acceso web de este pipeline no pueden descargar de forma confiable). Se optó por
usar **UPL como la única capa de granularidad territorial**, decisión respaldada por ser además la
unidad de planeamiento oficial y vigente del POT actual — las UPZ fueron formalmente sustituidas.

**Estrategia de cruce** (idéntica para ambos geoprocesos, por consistencia metodológica):
1. **Cruce directo**: se usa el centroide de cada predio y se determina si cae *dentro* del
   polígono de alguna localidad/UPL (`predicate="within"`), en el sistema métrico EPSG:3116.
2. **Vecino más cercano**: los predios cuyo centroide no cae dentro de ningún polígono (por
   imprecisión geométrica de borde) se asignan a la unidad más próxima (`sjoin_nearest`).
3. **Resultado**: cobertura del **100%** en ambos geoprocesos — 19.517 predios por cruce directo,
   3 por vecino más cercano, sobre 19.520 totales.

Este geoproceso doble reemplaza cualquier aproximación previa basada en campos de texto libre o
proxies catastrales, y garantiza que los filtros territoriales (piloto, agregaciones, dashboard)
sean consistentes con los límites administrativos y de planeamiento oficiales de la ciudad.

---

## 3. Construcción del universo de análisis

1. **Fuente base**: dataset de Reasentamiento Humano por ARNM (CVP/IDECA), 19.520 registros.
2. **Geoproceso de localidad** (paso 2 anterior).
3. **Filtro por estado administrativo**: se conservan los predios en Estado 2 (Reasentamiento
   Terminado) y Estado 4 (Adquisición IDIGER), los únicos bajo custodia institucional con riesgo
   real de reocupación → 12.377 predios.
4. **Filtro territorial (piloto)**: San Cristóbal, Usme y Ciudad Bolívar, las tres localidades con
   mayor volumen histórico de reasentamiento por ladera → **10.145 predios**.
5. **Validación geométrica**: se reparan geometrías inválidas con `buffer(0)` (solo en capas de
   polígonos — nunca en capas de líneas, ver nota técnica en la Sección 4.8) y se descartan las
   nulas.

---

## 4. Los ocho factores

Todos los factores se calculan por predio y se normalizan al rango [0,1]. Los cálculos de
distancia, área y buffer se realizan en el sistema métrico **EPSG:3116**.

### 4.1 F1 — Intensidad de ocupación informal (peso 0.23)
Cruce espacial del centroide del predio con el Polígono de Monitoreo de Informalidad (SDP). Se
suman los indicadores de ocupación provisional y en proceso, y se normaliza por el máximo del
piloto.

### 4.2 F2 — Señal ciudadana por localidad (peso 0.18)
Combina dos fuentes, agregadas a escala de **localidad** (no UPZ):
- **NUSE 123** (70%): llamadas de emergencia tipificadas como "Invasión de terreno o edificio",
  filtradas a años ≥ 2023.
- **Derechos de petición / PQRSD** (30%): peticiones ciudadanas filtradas a los subtemas de
  espacio público (invasión, ocupación, perturbación por posesión de hecho).

> **Nota metodológica**: en esta versión del pipeline la señal ciudadana se agrega por localidad,
> consistente con el geoproceso de la Sección 2. Esto reduce la granularidad de F2 a un valor por
> localidad (3 valores distintos en el piloto). Incorporar la capa oficial de límites UPZ
> permitiría recuperar granularidad intralocal en una iteración futura.

### 4.3 F3 — Fase administrativa temprana (peso 0.20)
Variable binaria: 1 si el predio está en Estado 4 (Adquisición IDIGER, fase más temprana y
vulnerable del ciclo), 0 si está en Estado 2 (Terminado).

### 4.4 F4 — Tamaño del lote (peso 0.13)
Variable binaria: 1 si el área del predio (calculada desde su geometría real) supera la mediana del
piloto (~72 m²).

### 4.5 F5 — Ausencia de legalización circundante (peso 0.06)
Se cuentan los barrios legalizados en un radio de 300 m del predio. A mayor número de barrios
formalizados alrededor, mayor control social informal y menor riesgo (relación inversa).

### 4.6 F6 — Polo de atracción por formalización (peso 0.09)
Variable binaria: 1 si existe un barrio en proceso de formalización a 200 m o menos, calculada por
vecino más cercano (`sjoin_nearest`).

### 4.7 F7 — Presión de demanda estrato 1–2, renormalizado (peso 0.07)
Proporción de manzanas de estrato 1 y 2 en un radio de 500 m. El diagnóstico estadístico detectó
que el rango efectivo de esta variable en el piloto no coincide con [0,1] teórico, por lo que se
**renormaliza** en su rango real observado para recuperar poder discriminante.

### 4.8 F8 — Distancia a la malla vial (peso 0.04)
Distancia del predio a la vía más cercana, calculada por vecino más cercano (`sjoin_nearest`) y
normalizada por el percentil 95.

> **Nota técnica de implementación**: F6 y F8 usan `sjoin_nearest` en lugar de
> `unary_union + distance`, y **no aplican** `buffer(0)` a las geometrías de línea de la malla
> vial. La operación `buffer(0)` es un truco válido únicamente para reparar polígonos
> autointersectados; aplicada a geometrías `LineString`/`MultiLineString` produce geometrías vacías
> y corrompe silenciosamente el cálculo de distancias. Esto fue detectado y corregido durante el
> desarrollo del pipeline.

---

## 5. Fórmula del índice

```
IRR = F1·0.23 + F2·0.18 + F3·0.20 + F4·0.13
    + F5·0.06 + F6·0.09 + F7·0.07 + F8·0.04
```

Clasificación en semáforo:

| Nivel | Rango | Acción |
|-------|-------|--------|
| 🔴 ROJO | IRR > 0.65 | Visita inmediata |
| 🟡 AMARILLO | 0.35 < IRR ≤ 0.65 | Seguimiento mensual |
| 🟢 VERDE | IRR ≤ 0.35 | Seguimiento semestral |

---

## 6. Validación estadística de los pesos

Los pesos se ajustaron con tres métodos aplicados sobre los 10.145 predios del piloto.

### Análisis de Componentes Principales (PCA)
Con el criterio de Kaiser (retener componentes con eigenvalor λ > 1), tres componentes explican
aproximadamente el 63% de la varianza total, confirmando que los ocho factores no son redundantes
entre sí y capturan dimensiones distintas del riesgo.

### Regresión Logística Ridge y Random Forest
Ambos modelos se entrenan sobre la variable binaria ROJO/no-ROJO. Coinciden en señalar la fase
administrativa (F3) como el factor de mayor poder discriminante empírico, seguido por el tamaño del
lote (F4) y la intensidad de ocupación (F1).

> **Advertencia metodológica**: los valores altos de AUC-ROC obtenidos son esperables porque el
> umbral de clasificación (0.65) se definió por diseño sobre el mismo índice, no se infirió de datos
> externos. La validación predictiva real requiere un registro histórico de reocupaciones efectivas,
> que constituye la siguiente fase natural del proyecto.

---

## 7. Resultados

| Nivel | Predios | % |
|-------|---------|---|
| 🔴 ROJO | 823 | 8.1 % |
| 🟡 AMARILLO | 7.232 | 71.3 % |
| 🟢 VERDE | 2.090 | 20.6 % |

**Concentración territorial del riesgo (predios ROJO por localidad):**
Ciudad Bolívar (760, tasa 10.5% de sus 7.218 predios), San Cristóbal (46, tasa 2.1%),
Usme (17, tasa 2.2%).

### 7.1 Lo que revela la granularidad UPL

La localidad, por sí sola, agrega demasiado. Al desagregar por UPL (8 unidades en el piloto)
aparece un patrón que la localidad oculta:

| UPL | Localidad | Predios | ROJO | Tasa |
|-----|-----------|---------|------|------|
| Arborizadora | Ciudad Bolívar | 4.298 | 567 | 13.2% |
| **Cuenca del Tunjuelo** | Ciudad Bolívar | 207 | 76 | **36.7%** |
| Lucero | Ciudad Bolívar | 2.699 | 117 | 4.3% |
| San Cristóbal | San Cristóbal | 1.263 | 39 | 3.1% |
| Cerros Orientales | San Cristóbal | 460 | 7 | 1.5% |
| Usme-Entrenubes | San Cristóbal / Usme | 481 | 12 | 2.5% |
| Rafael Uribe | Usme | 723 | 16 | 2.2% |
| Tunjuelito | Ciudad Bolívar | 14 | 1 | 7.1% |

**Cuenca del Tunjuelo** tiene la tasa de riesgo más alta del piloto (36.7%), casi el triple del
promedio agregado de Ciudad Bolívar (10.5%). Este hallazgo es invisible al nivel de localidad —
Ciudad Bolívar promedia todas sus UPL en un solo número que oculta que una de sus zonas concentra
un riesgo desproporcionado. Esta es la ganancia operativa concreta de conservar la granularidad
UPL: permite priorizar visitas por unidad de planeamiento específica, no solo por localidad.

---

## 8. Reproducibilidad

El pipeline completo es reproducible por dos vías equivalentes:

- **Notebook** (`notebooks/IRR_Sistema_Alerta_Temprana_CVP_2026.ipynb`): clona el repositorio
  directamente desde GitHub (sin necesidad de Google Drive), documentado paso a paso, ejecutable
  en Google Colab.
- **Script** (`scripts/modelo_irr.py`): ejecutable desde línea de comandos con un solo comando,
  produce todos los outputs.

Ambos consumen los datos de `data/raw/` (incluidos en el repositorio) y regeneran los productos de
`data/processed/` y `outputs/`. Los módulos reutilizables residen en `src/`, con los dos
geoprocesos territoriales como módulos independientes y documentados
(`geoproceso_localidad.py` y `geoproceso_upl.py`).
