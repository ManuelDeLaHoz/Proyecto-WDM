"""Textos de consulta de la interfaz. No requieren conexión a Internet."""
TOPICS = {
'Cómo usar la aplicación': '''1. Defina la cantidad y distribución de la demanda residencial.
2. Seleccione OLT automática o marque su ubicación en el mapa.
3. Elija las salidas por splitter, los puertos PON y la clase óptica.
4. Presione SIMULAR Y COMPARAR. Se calculan A y B con la misma demanda y OLT.
5. Alterne A/B, revise el mapa, las tablas y el detalle de cada elemento.
6. Exporte las evidencias CSV, JSON y PDF.

Para una prueba inicial: 500 unidades residenciales, semilla 42, distribución aleatoria, OLT automática, 1:32, 64 puertos, N1 y margen de 3 dB. Los datos geográficos se cargan localmente.''',
'Demanda y edificios': '''¿Qué se selecciona? Cada unidad de demanda representa una ONU potencial. Las coordenadas corresponden a edificios mapeados en OpenStreetMap; en el modo original no se generan casas en coordenadas inventadas. La ampliación experimental añade puntos viales hipotéticos claramente identificados.

1.472 edificios residenciales aportan 1.533 unidades según las etiquetas disponibles. Si no se conoce la cantidad de departamentos, se supone una unidad por edificio. No es un censo ni una lista de clientes reales.

Incluir edificios sin tipo añade 17.713 unidades estimadas de uso desconocido (19.246 en total). No implica que todos sean viviendas.

Unidades a conectar: escriba cualquier entero entre 1 y el máximo disponible. Todas selecciona la totalidad. La selección completa deshabilita Aleatorizar y la edición de semilla. Enter o salir del campo actualiza la vista previa. Los puntos representan edificios: un edificio puede contener más de una ONU.''',
'Distribución y semilla': '''Aleatoria: elige la cantidad solicitada sin reemplazo entre las unidades disponibles.

Concentrada: marque un foco de demanda en el mapa; se favorecen edificios cercanos al punto, aunque pueden elegirse otros más alejados. Es un escenario hipotético de contratación; no mueve los edificios ni altera el mapa. Se utiliza una ponderación decreciente con la distancia espacial (escala de 1.500 m).

Semilla: número que permite reproducir la selección. Misma cantidad, semilla, universo de edificios y foco implican la misma demanda. Aleatorizar genera otra semilla. Al conectar todas las unidades, cambiar semilla o patrón no altera la selección.

Para comparar dos diseños mantenga la demanda fija; para evaluar robustez cambie la semilla y repita.''',
'Ubicación de OLT': '''La OLT (Optical Line Terminal) es el equipo de origen de la red PON. Concentra los puertos ópticos que alimentan los splitters.

Automática: evalúa hasta 13 ubicaciones candidatas sobre la red vial. Prioriza alcance y menor distancia media a la demanda. No garantiza el óptimo global ni identifica una central existente.

Manual: permite marcar otro punto sobre el mapa; se ajusta al nodo vial más próximo. Mantenga las demás variables fijas para comparar posiciones.

La estrella roja identifica la OLT propuesta.''',
'Escenarios A y B': '''A · Postes OSM: los splitters se instalan de manera hipotética únicamente en postes registrados en OpenStreetMap, admisibles según el modelo. No se confirma propiedad, estado ni disponibilidad real.

B · OSM + nuevos: además de los postes anteriores, se evalúan soportes propuestos cerca de los centros de demanda de K-Means. Se aplica una penalización de 150 m en la selección para favorecer postes existentes, pero no se minimiza explícitamente el costo de postes.

Ambos usan las mismas unidades, OLT, puertos disponibles y perfil óptico. Permiten evaluar el efecto de ampliar las ubicaciones de infraestructura. Los postes nuevos son propuestas, no instalaciones existentes ni autorizadas.

Si cambia entre A y B en el mapa, solo cambia la visualización: no vuelve a calcular.''',
'Splitter y cluster': '''Un splitter divide pasivamente la señal óptica de un puerto PON entre varias salidas. Un splitter 1:32 tiene como máximo 32 ONU conectadas en este modelo; no es un amplificador.

1:16: menos usuarios por puerto, menor atenuación (13,7 dB asumidos).
1:32: equilibrio intermedio (17 dB).
1:64: más usuarios por puerto, mayor pérdida (20,5 dB).

K-Means propone grupos geográficos iniciales. La asignación posterior respeta las salidas disponibles y las restricciones ópticas. Un cluster final corresponde a las ONU asignadas a un splitter.

Mínimo teórico = techo(demanda / salidas por splitter). La distribución y las restricciones pueden exigir más.''',
'Puertos PON': '''Cada puerto PON de la OLT alimenta un splitter en la arquitectura de una etapa usada aquí. No se modela división en cascada.

Capacidad teórica = puertos disponibles × salidas por splitter. Ejemplo: 64 × 32 = 2.048 ONU. No garantiza que todas puedan recibir señal o dispongan de soporte y ruta.

Puertos usados: splitters activados. Salidas libres: salidas sin usar en esos splitters, no puertos libres de la OLT. Si hay 48 splitters 1:32 con 1.520 usuarios, quedan 16 salidas en splitters y 16 puertos OLT libres de un total de 64.

El número de puertos es un supuesto de dimensionamiento, no una ficha de un equipo concreto.''',
'Clase óptica y Power Budget': '''Power Budget es el presupuesto de atenuación del enlace OLT–ONU. Las clases XGS-PON del modelo (UIT-T G.9807.1) son:
N1: 14–29 dB; N2: 16–31 dB; E1: 18–33 dB; E2: 20–35 dB.

El mínimo se comprueba con la pérdida física y el máximo con la pérdida de diseño (incluye reserva de ingeniería). También se exige una distancia máxima de 20 km, como supuesto del modelo.

Margen restante = máximo de clase − pérdida de diseño. Si resulta negativo, falta presupuesto óptico. Una clase con mayor máximo no siempre mejora todos los enlaces: también aumenta su mínimo.

No se cambia de clase arbitrariamente para ocultar fallas; las clases representan perfiles ópticos distintos.''',
'Parámetros ópticos': '''Pérdida física = α × distancia (km) + pérdida splitter + 2 × 0,5 + 4 × 0,1.

α: atenuación de fibra, por defecto 0,35 dB/km. Conectores: 2 de 0,5 dB. Empalmes: 4 de 0,1 dB. Splitter: 13,7 / 17 / 20,5 dB según relación.

Margen de ingeniería: reserva para tolerancias, reparaciones y envejecimiento; 3 dB por defecto. No es pérdida física. Pérdida de diseño = física + reserva.

Puede editar atenuación y reserva desde Parámetros ópticos. Los valores de componentes son hipótesis de diseño que deben comprobarse con fichas técnicas. Un margen de 6 dB permite una prueba más exigente, no es el perfil nominal.''',
'Interpretar resultados': '''Atendidas: unidades con asignación, ruta, capacidad y condiciones ópticas admisibles. Sin servicio: demanda seleccionada no asignada.

Power budget: unidades sin alternativa ópticamente admisible entre los candidatos evaluados, no imposibilidad absoluta de conexión. Puede ser por exceso de atenuación o por pérdida física inferior al mínimo de clase.

Capacidad / asignación: faltan salidas, soportes o una asignación viable con la heurística. Sin ruta / acceso >120 m: no hay recorrido admisible o la distancia del edificio al nodo vial supera el límite supuesto. Distancia >20 km: supera el alcance del modelo.

Margen mínimo: reserva adicional del enlace atendido más exigente. Cobertura = atendidas / demanda seleccionada. No mide cobertura comercial real.

Compare fibra y cobertura conjuntamente; un escenario que atiende menos clientes puede necesitar menos fibra sin ser más eficiente.''',
'Fibra y corredores': '''km-fibra: suma de longitudes de fibras independientes. El feeder tiene una fibra por puerto antes del splitter y la distribución una por unidad después del splitter. Un cable físico puede contener muchas fibras: km-fibra no equivale a km de cable instalado.

Corredor: longitud de tramos viales distintos utilizados. Corredor compartido: tramos recorridos por varias fibras. No implica cableado existente disponible.

Fibra directa: referencia con una fibra por usuario desde la OLT, comparada con las mismas unidades atendidas de cada escenario. Ahorro negativo indica que la propuesta requiere más fibra que esa referencia.

Dijkstra calcula rutas de menor distancia sobre calles. Prim proporciona una referencia de corredor troncal, no una ruta óptica en serie. La factibilidad física de los trazados requiere inspección en terreno.''',
'Mapa y colores': '''Estrella roja: OLT candidata. Diamante azul: splitter en poste OSM. Diamante morado: splitter en soporte nuevo propuesto.

Punto verde: todas las unidades seleccionadas del edificio atendidas. Punto rojo: alguna o todas sin servicio. Punto azul: edificio seleccionado antes de simular. Gris: edificio no seleccionado (incluye edificios de uso desconocido) o referencia cartográfica adicional; no se contabiliza como demanda. Los postes OSM se muestran desde Capas. Cruz ocre: foco de demanda concentrada.

Línea oscura: feeder OLT–splitters. Línea azul fina: distribución hacia ONU. Línea discontinua: área operativa, no límite oficial.

Capas permite ocultar edificios no seleccionados, referencias adicionales, postes, splitters, OLT, feeder, distribución y nombres geográficos. Los filtros de viviendas no modifican la simulación. Los vacíos de datos no implican ausencia real de viviendas. La capa opcional de vías sin registro cercano marca tramos cuyo punto medio está a más de 100 m de cualquier edificio o dirección del conjunto local. Es un diagnóstico de datos, no una confirmación de viviendas ausentes.

Rueda para acercar/alejar; botón derecho y arrastre para desplazarse. Clic izquierdo en edificio o splitter para ver detalle. Encuadrar recupera la vista completa.''',
'Tablas y capacidad por usuario': '''Splitters: id del soporte, tipo OSM/nuevo, ocupación (usuarios/salidas), salidas libres, capacidad igualitaria estimada, distancia máxima y margen mínimo del grupo.

Unidades de demanda: estado, splitter asignado, distancia OLT–ONU, pérdida de diseño y margen restante. Seleccionar una fila abre los detalles del edificio.

Gb/s: tasa bruta XGS-PON (9,95328 Gb/s) dividida por usuarios asignados al splitter. Por ejemplo, 32 usuarios dan aproximadamente 0,311 Gb/s cada uno. No representa velocidad contratada ni garantizada; no se simula DBA, protocolos ni tráfico.

Latencia de propagación aproximada: 5 µs/km, sin incluir procesamiento ni colas.''',
'Historial de simulaciones': '''Cada simulación terminada se guarda en outputs/historial.json. La pestaña Historial compara demanda, semilla, splitters, puertos, cobertura y fibra. Al seleccionar una fila aparece su configuración y resultados resumidos; el mapa conserva la simulación actual. Exportar historial CSV permite analizar las pruebas.\n\nPara comparar ubicaciones de OLT, mantenga cantidad, semilla, foco y perfil óptico fijos. Si cambia la demanda, no atribuya toda diferencia al diseño.''',
'Exportar y reproducir': '''Exportar CSV / PDF guarda los resultados de A y B en la carpeta outputs. El PDF incluye comparación y mapas; los CSV detallan unidades y splitters. El JSON guarda la configuración, cantidad, semilla, patrón y foco de demanda (coordenadas del mapa), junto con los resultados.

Para reproducir un experimento conserve los mismos datos locales y parámetros, incluida la posición manual de OLT si aplica. Los resultados son una planificación heurística preliminar y no un diseño certificado.'''
}

TOPICS['Ampliación experimental'] = '''Opción independiente del conjunto residencial original. Agrega 204 direcciones OSM de uso no confirmado y 986 puntos hipotéticos sobre calles residenciales registradas. No son viviendas detectadas por satélite ni datos censales. Los puntos viales están a más de 75 m de registros locales y separados al menos 30 m entre sí; se evitan polígonos no residenciales registrados. Se distinguen por contorno ocre (seleccionados) o cruz ocre (no seleccionados). La simulación conserva los mismos criterios de ruta, potencia y capacidad. Active también edificios sin tipo para obtener el conjunto máximo de 20.436 unidades. Sin ampliación, los resultados originales permanecen comparables.'''
