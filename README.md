# Planificador FTTH-PON · Valparaíso

Proyecto del ramo **TEL-317 Redes Ópticas WDM** (USM, 2026-2).
Autores: Manuel De La Hoz y Jesús Bustamante.

Aplicación de escritorio en Python (Tkinter + Matplotlib) para planificar de forma preliminar una red de acceso [FTTH](#g-ftth) sobre [XGS-PON](#g-xgspon) (UIT-T G.9807.1) en los cerros y el plan de Valparaíso. A partir de datos locales de [OpenStreetMap](#g-osm), la aplicación selecciona la demanda, ubica la [OLT](#g-olt), agrupa a los usuarios en [splitters](#g-splitter), traza las rutas de fibra sobre la red vial y verifica el [presupuesto óptico](#g-presupuesto) de cada enlace.

**Resultado principal:** con las 1.533 unidades residenciales, splitter 1:32 y [clase N1](#g-clase), se atiende el 99,2 % de la demanda. Permitir [soportes nuevos](#g-soporte), en vez de usar solo los 70 postes registrados en OSM, reduce la fibra de 3.563 a 2.201 [km-fibra](#g-kmfibra) (38,2 % menos).

> ¿Alguna palabra desconocida? Los términos con enlace llevan a su definición en el [Glosario](#glosario), al final de esta página.

## Qué hace

- **Demanda:** elige unidades a partir de los edificios OSM del área de estudio, con distribución aleatoria o concentrada y una [semilla](#g-semilla) reproducible. Por defecto usa los 1.472 edificios con uso residencial explícito (1.533 unidades). Opcionalmente suma los 17.713 edificios de uso incierto ([`building=yes`](#g-tags)) o una ampliación experimental con 204 direcciones OSM y 986 puntos hipotéticos sobre calles residenciales.
- **OLT:** la ubica de forma automática o deja marcarla en el mapa.
- **Splitters y puertos:** razón 1:16, 1:32 o 1:64, número de [puertos PON](#g-puerto) y agrupación con [K-Means](#g-kmeans).
- **Dos escenarios con la misma demanda y la misma OLT:**
  - **A · Postes OSM:** splitters solo en [postes registrados en OpenStreetMap](#g-soporte).
  - **B · OSM + nuevos:** además propone soportes nuevos cerca de los centros de demanda.
- **Presupuesto óptico:** clases N1, N2, E1 y E2, con [margen de ingeniería](#g-margen) y parámetros ópticos configurables.
- **Resultados:** cobertura, km-fibra ([feeder](#g-feeder) y [distribución](#g-distribucion)), comparación con un enlace [punto a punto](#g-p2p), causas de no servicio, margen mínimo, mapa por capas, historial de simulaciones y exportación a CSV, JSON y PDF.
- **Ayuda integrada:** cada sección de la interfaz explica los conceptos y supuestos del modelo.

## Método

1. **Grafo vial:** red de calles OSM ponderada por el largo real de cada tramo (30.125 nodos y 32.719 tramos en 32,8 km²). Edificios y postes se proyectan al nodo vial más cercano.
2. **Demanda:** una unidad por edificio, o la cantidad indicada en [`building:flats`](#g-tags).
3. **OLT automática:** evalúa 13 candidatos (12 centros de K-Means y el centroide de la demanda). Elige el que alcanza más unidades y, en caso de empate, el de menor distancia vial media.
4. **Agrupamiento:** [MiniBatch K-Means](#g-kmeans) forma ⌈U/N⌉ grupos (U unidades, splitter 1:N) que indican dónde concentrar cada splitter.
5. **Asignación [voraz](#g-voraz):** cada splitter recibe hasta N usuarios que cumplan capacidad, presupuesto óptico y una [acometida](#g-acometida) de menos de 120 m hasta la calle.
6. **Rutas:** [Dijkstra](#g-dijkstra) traza el feeder y la distribución por las calles. [Prim](#g-prim) se calcula solo como referencia del corredor troncal.

Cada [ONU](#g-onu) se valida con su propio enlace de largo $d$ (km):

$$L = 0{,}35\,d + L_s + 2(0{,}5) + 4(0{,}1), \qquad L + M \le 29\ \text{dB}, \qquad L \ge 14\ \text{dB}$$

donde $L_s$ es la pérdida del splitter (13,7, 17 o 20,5 [dB](#g-db) para 1:16, 1:32 y 1:64), se suman 2 conectores y 4 empalmes, y $M = 3$ dB es el margen de ingeniería. Los límites corresponden a la clase N1. La capacidad por usuario es 9,95 Gb/s / N (0,311 Gb/s con 1:32).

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
| [Corredor vial](#g-corredor) usado (km) | 155,4 | 147,1 |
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

Los datos geográficos provienen de © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) y están disponibles bajo la licencia [Open Database License (ODbL)](#g-odbl). Corresponden a extractos locales de octubre de 2026.

## Glosario

### Red óptica

- <a id="g-ftth"></a>**FTTH** (*Fiber To The Home*, fibra hasta el hogar): red en la que la fibra óptica llega hasta cada vivienda, en vez de terminar en un gabinete en la calle. [Más información](https://es.wikipedia.org/wiki/FTTx).
- <a id="g-pon"></a>**PON** (*Passive Optical Network*, red óptica pasiva): red de fibra en la que, entre la central y los usuarios, solo hay fibra y divisores ópticos, sin equipos que necesiten energía. Varios usuarios comparten una misma fibra de la central. [Más información](https://es.wikipedia.org/wiki/Red_%C3%B3ptica_pasiva).
- <a id="g-xgspon"></a>**XGS-PON:** estándar [PON](#g-pon) de la UIT-T con 10 Gb/s simétricos (de bajada y de subida) por puerto, definido en la recomendación [G.9807.1](https://www.itu.int/rec/T-REC-G.9807.1). [Más información](https://en.wikipedia.org/wiki/10G-PON) (en inglés).
- <a id="g-olt"></a>**OLT** (*Optical Line Terminal*): equipo ubicado en la central del operador. Tiene los puertos PON desde los que sale la fibra hacia los usuarios.
- <a id="g-onu"></a>**ONU** (*Optical Network Unit*): equipo instalado en la vivienda del usuario. Recibe la señal óptica y la convierte en conexión a internet.
- <a id="g-puerto"></a>**Puerto PON:** cada salida de la OLT. Alimenta un splitter, y su capacidad (9,95 Gb/s) se reparte entre todos los usuarios de ese splitter.
- <a id="g-splitter"></a>**Splitter 1:N:** divisor óptico pasivo que reparte la señal de una fibra entre N fibras. Cada división resta potencia: un splitter 1:32 introduce unos 17 dB de pérdida.
- <a id="g-feeder"></a>**Feeder:** tramo de fibra que va desde la OLT hasta un splitter. Hay una fibra feeder por cada puerto PON usado.
- <a id="g-distribucion"></a>**Distribución:** tramo de fibra que va desde el splitter hasta cada usuario. Hay una fibra de distribución por usuario.
- <a id="g-acometida"></a>**Acometida:** último tramo entre la calle y el edificio. El modelo exige que mida menos de 120 m.
- <a id="g-soporte"></a>**Poste OSM y soporte nuevo:** un poste OSM es un poste que ya está registrado en OpenStreetMap (70 en el área, sin verificar en terreno). Un soporte nuevo es un punto propuesto por el modelo para instalar un splitter donde no hay poste registrado.

### Presupuesto óptico

- <a id="g-db"></a>**dB (decibel):** unidad logarítmica para medir pérdida de potencia. Cada 3 dB de pérdida, la potencia queda aproximadamente a la mitad. [Más información](https://es.wikipedia.org/wiki/Decibelio).
- <a id="g-presupuesto"></a>**Presupuesto óptico** (*power budget*): suma de todas las pérdidas de un enlace (fibra, splitter, conectores y empalmes). Para que la ONU funcione, esa suma debe quedar dentro del rango que admite la clase óptica.
- <a id="g-clase"></a>**Clase óptica (N1, N2, E1, E2):** rangos de pérdida admisibles que define la norma. Por ejemplo, N1 admite entre 14 y 29 dB, y E1 entre 18 y 33 dB. Una clase más alta permite enlaces más largos o con más divisiones, pero requiere equipos más potentes.
- <a id="g-margen"></a>**Margen de ingeniería:** reserva de dB que se deja sin usar para cubrir envejecimiento de la fibra, reparaciones o imprecisiones. Por defecto es 3 dB.

### Métricas

- <a id="g-kmfibra"></a>**km-fibra:** suma del largo de todas las fibras independientes de la red. Si dos fibras van por la misma calle, se cuentan las dos.
- <a id="g-p2p"></a>**Punto a punto:** red de referencia en la que cada usuario tiene una fibra dedicada desde la OLT, sin splitters, por la ruta más corta. Sirve para medir cuánta fibra ahorra compartir el feeder.
- <a id="g-corredor"></a>**Corredor vial:** kilómetros de calles distintas por donde pasa al menos una fibra, sin importar cuántas fibras lleve cada calle.

### Datos y algoritmos

- <a id="g-osm"></a>**OpenStreetMap (OSM):** mapa colaborativo y abierto del mundo, editado por voluntarios. De ahí salen las calles, los edificios y los postes. [Sitio oficial](https://www.openstreetmap.org).
- <a id="g-tags"></a>**`building=yes` y `building:flats`:** etiquetas de OSM. `building=yes` marca un edificio sin indicar su uso, por lo que el modelo lo trata como de uso incierto. `building:flats` indica cuántas viviendas tiene un edificio. Más información sobre [`building`](https://wiki.openstreetmap.org/wiki/Key:building) y [`building:flats`](https://wiki.openstreetmap.org/wiki/Key:building:flats).
- <a id="g-kmeans"></a>**K-Means y MiniBatch K-Means:** algoritmo que agrupa puntos en k grupos según su cercanía. Aquí agrupa a los usuarios para decidir dónde poner cada splitter. MiniBatch es una variante más rápida. Más información sobre [K-medias](https://es.wikipedia.org/wiki/K-medias) y la [implementación de scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.cluster.MiniBatchKMeans.html).
- <a id="g-voraz"></a>**Asignación voraz** (*greedy*): estrategia que en cada paso toma la mejor opción disponible sin revisar las decisiones anteriores. Es rápida, pero no garantiza la mejor solución global.
- <a id="g-dijkstra"></a>**Algoritmo de Dijkstra:** encuentra la ruta más corta entre dos puntos de una red, en este caso la red de calles. [Más información](https://es.wikipedia.org/wiki/Algoritmo_de_Dijkstra).
- <a id="g-prim"></a>**Algoritmo de Prim:** encuentra el conjunto de tramos más corto que conecta todos los puntos de una red (árbol de expansión mínima). Aquí se usa solo como comparación. [Más información](https://es.wikipedia.org/wiki/Algoritmo_de_Prim).
- <a id="g-semilla"></a>**Semilla:** número que fija el sorteo aleatorio de la demanda. Con la misma semilla y los mismos parámetros, se obtiene siempre la misma selección de usuarios.
- <a id="g-odbl"></a>**ODbL** (*Open Database License*): licencia de los datos de OpenStreetMap. Permite usarlos libremente siempre que se cite la fuente y que las bases derivadas se compartan con la misma licencia. [Texto de la licencia](https://opendatacommons.org/licenses/odbl/).
