param(
    [Parameter(Mandatory = $true)]
    [string]$Escaneo,

    [string]$Plantilla = "$PSScriptRoot\prueba_1A.pdf",
    [string]$Modelo = "qwen3-vl:4b-instruct"
)

$ErrorActionPreference = "Stop"

$escaneoReal = (Resolve-Path -LiteralPath $Escaneo).Path
$plantillaReal = (Resolve-Path -LiteralPath $Plantilla).Path
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (!(Test-Path -LiteralPath $python)) {
    py -3.11 -m venv "$PSScriptRoot\.venv"
    if ($LASTEXITCODE -ne 0) { throw "No se pudo crear el entorno Python." }
}

& $python -c "import importlib.util as u, sys; sys.exit(int(any(u.find_spec(m) is None for m in ('cv2','fitz','numpy','PIL','requests','streamlit'))))"
if ($LASTEXITCODE -ne 0) {
    & $python -m pip install opencv-python PyMuPDF numpy Pillow requests streamlit
    if ($LASTEXITCODE -ne 0) { throw "No se pudieron instalar las dependencias." }
}

try {
    $modelos = Invoke-RestMethod "http://127.0.0.1:11434/api/tags"
} catch {
    throw "Abre Ollama y vuelve a ejecutar la pipeline."
}
if ($Modelo -notin @($modelos.models.name)) {
    throw "Falta el modelo. Ejecuta: ollama pull $Modelo"
}

$base = Join-Path $PSScriptRoot "ejecuciones"
New-Item -ItemType Directory -Force -Path $base | Out-Null
$ejecucion = Join-Path $base (Get-Date -Format "yyyyMMdd_HHmmss_fff")

$huella = (Get-FileHash -Algorithm SHA256 -LiteralPath $plantillaReal).Hash
$config = Join-Path $PSScriptRoot "regiones_$($huella.Substring(0,12)).json"

function Ejecutar {
    param([string]$Archivo, [string[]]$Opciones)
    & $python (Join-Path $PSScriptRoot $Archivo) @Opciones
    if ($LASTEXITCODE -ne 0) {
        throw "Se detuvo $Archivo. Carpeta de la ejecución: $ejecucion"
    }
}

Ejecutar "01_digitalizar.py" @(
    "--plantilla", $plantillaReal, "--escaneo", $escaneoReal, "--salida", $ejecucion
)
Ejecutar "02_preparar_respuestas.py" @(
    "--ejecucion", $ejecucion, "--config", $config
)
Ejecutar "03_leer_respuestas.py" @(
    "--ejecucion", $ejecucion, "--config", $config, "--modelo", $Modelo
)

Write-Host "Lectura terminada. Abriendo la revisión docente..."
& $python (Join-Path $PSScriptRoot "04_validar_lecturas.py") --ejecucion $ejecucion

if ($LASTEXITCODE -ne 0) {
    throw "No se pudo abrir la revisión. Las lecturas están en $ejecucion"
}