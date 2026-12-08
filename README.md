# Modulo-Lic

Prototipo de revisión asistida de evaluaciones de Circuitos Digitales. Digitaliza el escaneo, lee las respuestas con Ollama, permite confirmar la transcripción y genera una propuesta de puntajes. La evaluación de desarrollos usa Gemini en modalidad sin RAG.

## Ejecutar en Windows

1. Instala Python 3.11 y Ollama. Descarga el modelo con `ollama pull qwen3.5:4b`.
2. Coloca localmente la plantilla en blanco `prueba_1A.pdf`, la pauta `pauta_evaluacion.json` y tus escaneos.
3. Con Ollama abierto, ejecuta `Ejecutar.cmd`. El lanzador prepara el entorno virtual e instala las dependencias si hace falta.
4. Selecciona un PDF y pulsa **Procesar prueba**. Confirma las regiones del escaneo y revisa la transcripción.
5. Para generar los puntajes de los desarrollos, ingresa tu clave de Gemini en la interfaz. Consulta la salida en `Resultados/<prueba>`.

## Almacenamiento y auditoría

El sistema archiva los trazos en WebP sin pérdida y conserva una copia por plantilla distinta. Guarda `Resultados` completo al trasladar el archivo. Para reconstruir un PDF individual, abre PowerShell en la carpeta del proyecto.

```powershell
.\.venv\Scripts\python.exe .\recomponer.py --ejecucion ".\Resultados\PRUEBA1\datos\PRUEBA1" --salida ".\auditoria_PRUEBA1.pdf"
.\.venv\Scripts\python.exe .\verificar_restauracion.py ".\Mi_respaldo.zip" ".\Comprobacion_restauracion" --repeticiones 3
```

Usa rutas nuevas para las salidas. El verificador detecta las pruebas archivadas por el revisor y comprueba sus registros y capas. Al preparar el respaldo, conserva la estructura interna y la carpeta de plantillas compartidas. Comprueba la integridad de los archivos y la recomposición de las páginas.

### Restaurar y verificar el respaldo en Windows

Haz doble clic en `Comprobar.cmd` y elige un ZIP o una carpeta de respaldo.
También puedes arrastrar el respaldo al lanzador. Usa el nombre que prefieras.
Necesitas Python 3.11 o posterior. El lanzador instala las dependencias de
restauración si faltan.

El lanzador realiza tres restauraciones en carpetas nuevas y abre
`Comprobacion_restauracion_<fecha>`. En `intento_1` quedan los PDF de
auditoría y en `informe_restauracion.json` quedan los conteos y los tiempos.

Para digitalizar por separado, ejecuta `01_digitalizar.py --help`. La opción `--sin-temporales` archiva las capas sin escribir las páginas alineadas en PNG.
