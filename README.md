# Planificador FTTH-PON · Valparaíso

Proyecto del ramo **TEL-317 Redes Ópticas WDM** (USM, 2026-2).
Autores: Manuel De La Hoz y Jesús Bustamante.

Aplicación de escritorio en Python (Tkinter + Matplotlib) para planificar de forma preliminar una red de acceso FTTH sobre XGS-PON (UIT-T G.9807.1) en los cerros y el plan de Valparaíso. A partir de datos locales de OpenStreetMap, la aplicación selecciona la demanda, ubica la OLT, agrupa a los usuarios en splitters, traza las rutas de fibra sobre la red vial y verifica el power budget de cada enlace.

## Qué hace

- **Demanda:** elige unidades residenciales a partir de 1.472 edificios OSM (1.533 unidades) con distribución aleatoria o concentrada y una semilla reproducible. Hay una ampliación experimental opcional con 204 direcciones OSM y 986 puntos hipotéticos sobre calles residenciales.
- **OLT:** la ubica de forma automática (evalúa hasta 13 candidatas sobre la red vial) o deja marcarla en el mapa.
- **Splitters y puertos:** razón 1:16, 1:32 o 1:64, número de puertos PON y agrupación con K-Means.
- **Dos escenarios con la misma demanda y la misma OLT:**
  - **A · Postes OSM:** splitters solo en postes registrados en OpenStreetMap.
  - **B · OSM + nuevos:** además propone soportes nuevos cerca de los centros de demanda.
- **Power budget:** clases N1, N2, E1 y E2, con margen de ingeniería y parámetros ópticos configurables.
- **Resultados:** cobertura, km de fibra (feeder y distribución), causas de no servicio, margen mínimo, mapa por capas, historial de simulaciones y exportación a CSV, JSON y PDF.
- **Ayuda integrada:** cada sección de la interfaz explica los conceptos y supuestos del modelo.

## Requisitos

- Windows con Python 3.10 o superior (se desarrolló con Python 3.14).
- Internet solo para la instalación. La simulación funciona sin conexión porque los datos van incluidos en `data/`.

## Instalación y uso

```bat
cd pon_valparaiso_compartir
INSTALAR.bat    :: crea .venv e instala las dependencias (una sola vez)
INICIAR.bat     :: abre la aplicación
```

En otro sistema operativo:

```bash
cd pon_valparaiso_compartir
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

**Prueba inicial sugerida:** 500 usuarios, semilla 42, OLT automática, splitter 1:32, 64 puertos, clase N1 y margen de 3 dB. Luego presiona **SIMULAR Y COMPARAR**.

Para reproducir el escenario nominal, selecciona las 1.533 unidades residenciales sin activar los edificios sin tipo ni la ampliación.

## Caso de uso: prueba inicial

**1. Configuración.** Al abrir la aplicación, el panel izquierdo trae los parámetros de la prueba inicial y el mapa muestra la demanda seleccionada sobre el área de estudio.

![Pantalla inicial con los parámetros de la prueba](docs/img/01_inicio.jpg)

**2. Resultado del escenario B (OSM + soportes nuevos).** Después de presionar **SIMULAR Y COMPARAR**, el mapa dibuja la OLT, los splitters, el feeder y la distribución. La tabla de la derecha compara ambos escenarios: los dos atienden 497 de 500 unidades, pero B necesita 751,7 km de fibra en vez de 995,9 (un 24,5 % menos) a cambio de proponer 13 soportes nuevos.

![Resultado del escenario B](docs/img/02_resultado_escenario_B.jpg)

**3. Escenario A (solo postes OSM).** Al cambiar a A se ve la misma demanda y la misma OLT, con los splitters restringidos a postes existentes. No se vuelve a calcular nada.

![Resultado del escenario A](docs/img/03_resultado_escenario_A.jpg)

**4. Detalle por splitter.** La pestaña *Splitters* muestra la ocupación, la capacidad por ONU, la distancia máxima y el margen óptico de cada splitter. Las pestañas *Unidades de demanda*, *Historial* y *Proceso* complementan el análisis.

![Tabla de splitters](docs/img/04_tabla_splitters.jpg)

### Reproducibilidad

La versión de scikit-learn puede cambiar la agrupación K-Means y, por lo tanto, los resultados. `requirements.txt` define rangos compatibles. `requirements-lock.txt` fija las versiones exactas con las que se obtuvieron los resultados del informe:

```bash
pip install -r requirements-lock.txt
```

## Estructura

```
pon_valparaiso_compartir/
├── main.py                 # interfaz gráfica, mapa, historial y exportación
├── motor.py                # cálculos: OLT, clustering, rutas y power budget
├── ayuda.py                # textos de la guía integrada
├── data/                   # red vial, edificios, postes y contexto (OSM, oct. 2026)
├── requirements.txt
├── requirements-lock.txt
├── INSTALAR.bat
├── INICIAR.bat
└── LEEME.txt
```

La aplicación crea la carpeta `outputs/` al ejecutarse. Ahí guarda el historial y las exportaciones, y git la ignora. Las capturas de este README están en `docs/img/`, en la raíz del repositorio.

## Limitaciones

- La demanda es potencial y no viene de un censo. Sin la etiqueta `building:flats` se supone una unidad por edificio.
- Los puntos de la ampliación experimental son hipotéticos y no corresponden a viviendas verificadas.
- No se verificó la existencia, propiedad ni disponibilidad física de los postes OSM. Los postes nuevos del escenario B son propuestas.
- El modelo es heurístico: no garantiza el óptimo global ni la factibilidad constructiva.
- Los parámetros ópticos de instalación son supuestos configurables.

## Datos y atribución

Los datos geográficos provienen de © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) y están disponibles bajo la licencia Open Database License (ODbL). Corresponden a extractos locales de octubre de 2026.
