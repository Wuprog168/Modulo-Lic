# Modulo-Lic

Prototipo de corrección asistida para evaluaciones manuscritas de Circuitos Digitales. El sistema procesa una prueba escaneada, permite revisar la transcripción y genera un informe con el puntaje propuesto sobre 25.

## Flujo de trabajo

| Archivo | Función |
|---|---|
| `ejecutar_pipeline.ps1` | Inicia la digitalización y la lectura, y abre la revisión docente. |
| `01_digitalizar.py` | Procesa el escaneo utilizando la plantilla en blanco. |
| `02_preparar_respuestas.py` | Prepara las regiones correspondientes a las preguntas. |
| `03_leer_respuestas.py` | Lee las respuestas con Qwen mediante Ollama y describe los dibujos manuscritos. |
| `04_validar_lecturas.py` | Permite al docente aceptar o corregir la transcripción. |
| `05_verificar_respuestas.py` | Comprueba las respuestas cerradas y las expresiones cortas con la pauta. Conserva los desarrollos completos para su evaluación. |
| `07_evaluar_json.py` | Evalúa los desarrollos con Gemini según la rúbrica y genera el informe final. |

## Archivos de entrada

El repositorio contiene el código. Para ejecutar la prueba de concepto, coloca estos archivos en tu copia local, junto a los scripts:

- `Prueba.pdf`: escaneo de la evaluación respondida.
- `prueba_1A.pdf`: plantilla en blanco de la misma evaluación.
- `pauta_evaluacion.json`: pauta estructurada que utiliza el verificador.

La versión actual está configurada para una evaluación de 17 preguntas: cinco alternativas, cinco respuestas cortas, cinco preguntas de verdadero/falso y dos desarrollos.

## Ejecución en Windows

Abre PowerShell en la carpeta del repositorio. Necesitas Python 3 y Ollama instalados.

### 1. Preparar el entorno

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install opencv-python pymupdf numpy pillow requests streamlit
ollama pull qwen3-vl:4b-instruct
```

### 2. Procesar el escaneo y revisar la lectura

Con Ollama abierto, ejecuta:

```powershell
powershell -ExecutionPolicy Bypass -File .\ejecutar_pipeline.ps1 -Escaneo ".\Prueba.pdf" -Plantilla ".\prueba_1A.pdf"
```

Si se solicita, selecciona las regiones de respuesta. Al terminar la lectura, compara la transcripción con el escaneo y confirma las correcciones. Guarda la ruta del archivo `respuestas_validadas.json` de esa ejecución.

### 3. Verificar las respuestas

```powershell
$validada = Read-Host "Ruta de respuestas_validadas.json"
.\.venv\Scripts\python.exe .\05_verificar_respuestas.py --respuestas "$validada" --pauta ".\pauta_evaluacion.json" --salida ".\verificacion_respuestas.json"
```

### 4. Generar el informe

El paso `07` utiliza Gemini y requiere que el entorno del equipo tenga configurada la variable `GEMINI_API_KEY`. La clave es privada y debe mantenerse fuera del repositorio.

```powershell
.\.venv\Scripts\python.exe .\07_evaluar_json.py --verificacion ".\verificacion_respuestas.json"
```

## Resultados

Cada ejecución del evaluador genera dos archivos con la misma marca de tiempo:

- **TXT:** resumen de los puntajes por sección y total propuesto sobre 25.
- **JSON:** detalle por criterio, evidencia de la respuesta y justificación del puntaje.

Los dos desarrollos valen 5 puntos cada uno. Si la evidencia es insuficiente para evaluar un criterio, el informe lo deja pendiente de revisión docente.
