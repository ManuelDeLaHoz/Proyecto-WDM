# Planificador FTTH-PON · Valparaíso

Proyecto del ramo **TEL-317 Redes Ópticas WDM** (USM, 2026-2).
Autores: Manuel De La Hoz y Jesús Bustamante.

Aplicación de escritorio en Python (Tkinter + Matplotlib) para planificar de forma preliminar una red de acceso FTTH sobre XGS-PON (UIT-T G.9807.1) en los cerros y el plan de Valparaíso. A partir de datos locales de OpenStreetMap, la aplicación selecciona la demanda, ubica la OLT, agrupa a los usuarios en splitters, traza las rutas de fibra sobre la red vial y verifica el presupuesto óptico de cada enlace.

**Resultado principal:** con las 1.533 unidades residenciales, splitter 1:32 y clase N1, se atiende el 99,2 % de la demanda. Permitir soportes nuevos, en vez de usar solo los 70 postes registrados en OSM, reduce la fibra de 3.563 a 2.201 km-fibra (38,2 % menos).

## Qué hace

- **Demanda:** elige unidades a partir de los edificios OSM del área de estudio, con distribución aleatoria o concentrada y una semilla reproducible. Por defecto usa los 1.472 edificios con uso residencial explícito (1.533 unidades). Opcionalmente suma los 17.713 edificios de uso incierto (`building=yes`) o una ampliación experimental con 204 direcciones OSM y 986 puntos hipotéticos sobre calles residenciales.
- **OLT:** la ubica de forma automática o deja marcarla en el mapa.
- **Splitters y puertos:** razón 1:16, 1:32 o 1:64, número de puertos PON y agrupación con K-Means.
- **Dos escenarios con la misma demanda y la misma OLT:**
  - **A · Postes OSM:** splitters solo en postes registrados en OpenStreetMap.
  - **B · OSM + nuevos:** además propone soportes nuevos cerca de los centros de demanda.
- **Presupuesto óptico:** clases N1, N2, E1 y E2, con margen de ingeniería y parámetros ópticos configurables.
- **Resultados:** cobertura, km-fibra (feeder y distribución), comparación con un enlace punto a punto, causas de no servicio, margen mínimo, mapa por capas, historial de simulaciones y exportación a CSV, JSON y PDF.
- **Ayuda integrada:** cada sección de la interfaz explica los conceptos y supuestos del modelo.

## Método

1. **Grafo vial:** red de calles OSM ponderada por el largo real de cada tramo (30.125 nodos y 32.719 tramos en 32,8 km²). Edificios y postes se proyectan al nodo vial más cercano.
2. **Demanda:** una unidad por edificio, o la cantidad indicada en `building:flats`.
3. **OLT automática:** evalúa 13 candidatos (12 centros de K-Means y el centroide de la demanda). Elige el que alcanza más unidades y, en caso de empate, el de menor distancia vial media.
4. **Agrupamiento:** MiniBatch K-Means forma ⌈U/N⌉ grupos (U unidades, splitter 1:N) que indican dónde concentrar cada splitter.
5. **Asignación voraz:** cada splitter recibe hasta N usuarios que cumplan capacidad, presupuesto óptico y una acometida de menos de 120 m hasta la calle.
6. **Rutas:** Dijkstra traza el feeder y la distribución por las calles. Prim se calcula solo como referencia del corredor troncal.

Cada ONU se valida con su propio enlace de largo $d$ (km):

$$L = 0{,}35\,d + L_s + 2(0{,}5) + 4(0{,}1), \qquad L + M \le 29\ \text{dB}, \qquad L \ge 14\ \text{dB}$$

donde $L_s$ es la pérdida del splitter (13,7, 17 o 20,5 dB para 1:16, 1:32 y 1:64), se suman 2 conectores y 4 empalmes, y $M = 3$ dB es el margen de ingeniería. Los límites corresponden a la clase N1. La capacidad por usuario es 9,95 Gb/s / N (0,311 Gb/s con 1:32).

**Definiciones usadas en los resultados:**

- **km-fibra:** suma del largo de cada fibra independiente. Dos fibras que van por la misma calle cuentan dos veces.
- **Punto a punto:** referencia con una fibra dedicada por usuario desde la OLT, por la ruta más corta.
- **Causas de no atención:** sin ruta o acometida mayor a 120 m, distancia mayor a 20 km, presupuesto óptico (falta de potencia o pérdida bajo el mínimo de la clase) y capacidad o asignación.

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

Para reproducir el escenario nominal, presiona **Todas** (1.533 unidades residenciales) sin activar los edificios sin tipo ni la ampliación.

## Caso de uso: prueba inicial

**1. Configuración.** Al abrir la aplicación, el panel izquierdo trae los parámetros de la prueba inicial y el mapa muestra la demanda seleccionada sobre el área de estudio.

![Pantalla inicial con los parámetros de la prueba](docs/img/01_inicio.jpg)

**2. Resultado del escenario B (OSM + soportes nuevos).** Después de presionar **SIMULAR Y COMPARAR**, el mapa dibuja la OLT, los splitters, el feeder y la distribución. La tabla de la derecha compara ambos escenarios: los dos atienden 497 de 500 unidades, pero B necesita 751,7 km-fibra en vez de 995,9 (un 24,5 % menos) a cambio de proponer 13 soportes nuevos.

![Resultado del escenario B](docs/img/02_resultado_escenario_B.jpg)

**3. Escenario A (solo postes OSM).** Al cambiar a A se ve la misma demanda y la misma OLT, con los splitters restringidos a postes existentes. No se vuelve a calcular nada.

![Resultado del escenario A](docs/img/03_resultado_escenario_A.jpg)

**4. Detalle por splitter.** La pestaña *Splitters* muestra la ocupación, la capacidad por ONU, la distancia máxima y el margen óptico de cada splitter. Las pestañas *Unidades de demanda*, *Historial* y *Proceso* complementan el análisis.

![Tabla de splitters](docs/img/04_tabla_splitters.jpg)

## Resultados

### Escenario nominal

1.533 unidades residenciales, splitter 1:32, 64 puertos, clase N1 y margen de 3 dB:

| Métrica | A · postes OSM | B · OSM + nuevos |
|---|---:|---:|
| Unidades atendidas | 1.520 (99,2 %) | 1.520 (99,2 %) |
| Splitters (postes OSM / soportes nuevos) | 48 / 0 | 5 / 43 |
| Fibra PON (km-fibra) | 3.563 | 2.201 |
| Diferencia con punto a punto (2.832 km-fibra) | +25,8 % | −22,3 % |
| Corredor vial usado (km) | 155,4 | 147,1 |
| Distancia máxima OLT–ONU (km) | 11,9 | 12,2 |
| Margen mínimo sobre los 3 dB (dB) | 3,44 | 3,32 |

Las 13 unidades no atendidas están a más de 120 m de una calle del grafo; ninguna se rechaza por potencia. En A, los splitters quedan concentrados en los postes del Plan, lejos de los cerros, por lo que A usa incluso más fibra que el enlace punto a punto. En B los soportes nuevos quedan cerca de la demanda y la fibra baja un 38,2 %.

### Sensibilidad

Variando un parámetro a la vez desde el escenario nominal (unidades atendidas de 1.533):

| Configuración | A | B | Límite |
|---|---:|---:|---|
| 1:16, 96 puertos | 1.120 | 1.520 | postes en A: 70 × 16 |
| 1:32, 64 puertos | 1.520 | 1.520 | ninguno |
| 1:32, 32 puertos | 1.024 | 1.024 | puertos: 32 × 32 |
| 1:64, 32 puertos | 1.520 | 1.520 | ninguno, pero con margen de 0,26 dB (A) y 0,01 dB (B) |
| 1:64, 32 puertos, margen 6 dB | 648 | 1.039 | potencia: el alcance cae a unos 3 km |
| 1:64, 32 puertos, clase E1, margen 6 dB | 1.520 | 1.520 | ninguno |

### Escalabilidad

Con los edificios de uso incierto incluidos y 256 puertos 1:32, A nunca supera las 70 × 32 = 2.240 unidades, porque está limitado por los postes OSM. B atiende más del 99,7 % de la demanda hasta 8.000 unidades, y su ahorro de fibra frente al enlace punto a punto pasa de 44 % (500 unidades) a 72 % (8.000 unidades).

![Escalabilidad de los escenarios A y B](docs/img/05_escalabilidad.png)

Con la ampliación experimental, una demanda de 1.500 unidades (842 residenciales y 658 puntos complementarios) se atiende en 1.483 casos; las 17 restantes no tienen acceso vial.

## Reproducibilidad

Los resultados son deterministas: la demanda se sortea con una semilla (42 por defecto) y K-Means usa una semilla fija. Aun así, la versión de scikit-learn cambia cómo agrupa K-Means. `requirements.txt` define rangos compatibles, y `requirements-lock.txt` fija las versiones exactas (scikit-learn 1.7.2, NumPy 2.5.4, SciPy 1.18.1):

```bash
pip install -r requirements-lock.txt
```

Se verificó que, con esas versiones, el motor reproduce exactamente todas las cifras de la sección anterior, y que el caso de 500 usuarios da los mismos números en Windows y en Linux. Con scikit-learn 1.9.1, el escenario nominal de B usa 1.874 km-fibra en vez de 2.201; la cobertura y la conclusión no cambian.

## Estructura

```
pon_valparaiso_compartir/
├── main.py                 # interfaz gráfica, mapa, historial y exportación
├── motor.py                # cálculos: OLT, clustering, rutas y presupuesto óptico
├── ayuda.py                # textos de la guía integrada
├── data/                   # red vial, edificios, postes y contexto (OSM, oct. 2026)
├── requirements.txt
├── requirements-lock.txt
├── INSTALAR.bat
├── INICIAR.bat
└── LEEME.txt
```

La aplicación crea la carpeta `outputs/` al ejecutarse. Ahí guarda el historial y las exportaciones, y git la ignora. Las imágenes de este README están en `docs/img/`, en la raíz del repositorio.

## Limitaciones

- La demanda es potencial y no viene de un censo. Sin la etiqueta `building:flats` se supone una unidad por edificio.
- Los puntos de la ampliación experimental son hipotéticos y no corresponden a viviendas verificadas.
- No se verificó la existencia, propiedad ni disponibilidad física de los postes OSM. Los soportes nuevos del escenario B son propuestas.
- El modelo es heurístico: no garantiza el óptimo global ni la factibilidad constructiva.
- El grafo no considera pendientes del terreno ni canalizaciones existentes, y km-fibra no equivale a costo.
- Los parámetros ópticos de instalación son supuestos configurables.

## Datos y atribución

Los datos geográficos provienen de © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) y están disponibles bajo la licencia Open Database License (ODbL). Corresponden a extractos locales de octubre de 2026.
