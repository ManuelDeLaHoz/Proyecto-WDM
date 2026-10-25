# PROTOTIPO PON - VALPARAÍSO

Paquete para probar el prototipo de diseño de red de acceso PON usando OpenStreetMap.

## IMPORTANTE

Este paquete NO requiere que tengas previamente las librerías de Python instaladas.

El instalador:
1. revisa si existe Python;
2. si no existe, intenta instalar Python 3.10 con `winget`;
3. crea un entorno virtual `.venv`;
4. instala todas las librerías necesarias.

Necesitas:
- Windows 10/11
- Internet para la primera instalación
- Internet para descargar el mapa de OpenStreetMap por primera vez

---

# PASO 1 — DESCOMPRIMIR

Descomprime la carpeta completa.

No ejecutes los archivos directamente desde dentro del ZIP.

---

# PASO 2 — INSTALAR

Haz doble clic en:

`INSTALAR.bat`

Si Windows muestra una advertencia de PowerShell, permite la ejecución.

El proceso instalará:

- OSMnx 2.0.7
- NetworkX 3.4.2
- Matplotlib 3.10.9
- scikit-learn 1.7.2
- dependencias geoespaciales necesarias

Si Python no está instalado y el equipo tiene `winget`, el script intentará instalar Python 3.10.

Después de instalar Python puede ser necesario cerrar la ventana y volver a ejecutar `INSTALAR.bat`.

---

# PASO 3 — PRIMERA PRUEBA

Haz doble clic en:

`PROBAR_DEMO.bat`

Esta prueba:

- toma como OLT de prueba la Universidad Técnica Federico Santa María;
- usa un radio de 1500 m;
- genera 5 ONU sintéticas;
- descarga las calles desde OpenStreetMap;
- calcula caminos mínimos sobre la red vial;
- genera métricas y un mapa.

Al terminar revisa:

`outputs\`

Deberían aparecer archivos como:

- `red_pon_demo_r1500_n5_s42.png`
- `rutas_onu_demo_r1500_n5_s42.csv`
- `resumen_demo_r1500_n5_s42.json`

---

# PASO 4 — PRUEBA DE 12 ONU

Ejecuta:

`PROBAR_12_ONU.bat`

---

# EJECUCIÓN MANUAL

También puedes abrir PowerShell en la carpeta y ejecutar:

```powershell
.\.venv\Scripts\Activate.ps1
python main.py --mode demo --radius 1500 --onus 5 --seed 42
```

Para 12 ONU:

```powershell
python main.py --mode demo --radius 1500 --onus 12 --seed 42
```

Para cambiar la semilla:

```powershell
python main.py --mode demo --radius 1500 --onus 12 --seed 99
```

---

# VALPARAÍSO COMPLETO

Existe:

`PROBAR_VALPARAISO.bat`

pero NO conviene comenzar por ahí.

El servidor público que entrega datos de OpenStreetMap puede limitar consultas grandes.

Primero valida el modo demo.

---

# QUÉ HACE EL PROGRAMA

1. Descarga calles desde OpenStreetMap.
2. Las convierte en un grafo.
3. Ubica una OLT de prueba.
4. Selecciona ONU sintéticas.
5. Calcula caminos de menor longitud.
6. Dibuja las rutas.
7. Calcula:
   - distancia OLT–ONU;
   - propagación aproximada;
   - fibra única aproximada;
   - suma de rutas;
   - distancia media/mínima/máxima.

---

# QUÉ TODAVÍA NO HACE

Esta es la base del proyecto.

Todavía falta implementar:

- K-Means;
- splitters;
- MST / Prim aplicado al diseño PON;
- presupuesto óptico;
- comparación de distintas OLT.

---

# SI APARECE UN ERROR DE OVERPASS

Si ves errores como:

- `429 Too Many Requests`
- `ConnectTimeout`
- `overpass-api`

no significa que Python esté mal instalado.

Es el servidor público de OpenStreetMap/Overpass.

Puedes:
1. esperar un poco;
2. volver a ejecutar `PROBAR_DEMO.bat`;
3. usar el GraphML guardado cuando ya se haya descargado correctamente.

---

# PARA REPORTAR UN ERROR

Enviar:

1. captura de la terminal;
2. texto completo del error;
3. contenido de `outputs\`;
4. indicar qué archivo `.bat` se ejecutó.
