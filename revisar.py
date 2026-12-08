"""Control de ejecucion y archivo por PDF. Python 3.11."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from almacenamiento import formato_capas, ruta_plantilla

APP = Path(__file__).resolve().parent
ROOT = APP
MODELO = "qwen3.5:4b"
def leer(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def escribir(p, datos):
    t = p.with_suffix(".nuevo")
    t.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    t.replace(p)


def huella(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@contextmanager
def exclusivo():
    # El sistema operativo libera el bloqueo incluso si se cierra la consola.
    with (APP / "sesion.lock").open("a+b") as f:
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError("Ya hay una revision abierta. Continua en esa ventana.") from error
        yield


def archivar(origen, destino):
    if destino.exists():
        if leer(destino) != leer(origen):
            raise ValueError(f"Hay dos versiones diferentes de {destino}. Se conservaron ambas.")
    else:
        escribir(destino, leer(origen))


def ejecutar(script, *args):
    subprocess.run([sys.executable, APP / script, *args], check=True)


def procesar(pdf):
    base = ROOT
    plantilla = APP / "prueba_1A.pdf"
    pauta = base / "pauta_evaluacion.json"
    if pdf.resolve() == plantilla.resolve() or pdf.stem.lower().endswith("_pauta"):
        raise ValueError("Elige el escaneo respondido del estudiante.")
    nombre = pdf.stem
    salida = ROOT / "Resultados" / nombre
    salida.mkdir(parents=True, exist_ok=True)
    estado = salida / "seguimiento.json"
    identidad = {p: huella(f) for p, f in (("pdf", pdf), ("plantilla", plantilla), ("pauta", pauta))}
    identidad["lector"] = huella(APP / "03_leer_respuestas.py")
    if estado.exists():
        datos = leer(estado)
        if datos["sha256"] != identidad:
            raise ValueError("Cambio el PDF, la plantilla o la pauta. Conserva esta medicion y usa un nombre nuevo para otra corrida.")
    else:
        if any(salida.iterdir()):
            raise ValueError(f"Ya hay archivos sin identificacion en {salida}.")
        datos = {"sha256": identidad, "modelo_lector": MODELO, "think": False, "segundos_por_etapa": {},
                 "inicio_registro": datetime.now().astimezone().isoformat()}
        escribir(estado, datos)
    trabajo = salida / "datos" / nombre

    etiquetas = {
        "digitalizacion": "Digitalizando el escaneo",
        "regiones": "Comprueba los recortes en el escaneo alineado",
        "lectura": "Leyendo las respuestas con Ollama",
        "revision_transcripcion": "Revisa y confirma la transcripción en la ventana de revisión",
        "verificacion": "Verificando con la pauta",
        "evaluacion": "Calculando puntajes con Gemini",
    }

    def etapa(clave, script, *args):
        print(f"Etapa: {etiquetas[clave]}", flush=True)
        inicio = time.monotonic()
        try:
            ejecutar(script, *args)
        finally:
            datos["segundos_por_etapa"].setdefault(clave, []).append(round(time.monotonic()-inicio, 2))
            escribir(estado, datos)

    lectura = trabajo / "respuestas.json"
    validada = trabajo / "respuestas_validadas.json"
    confirmada = salida / validada.name
    verificacion = salida / "verificacion_respuestas.json"
    nota = salida / f"evaluacion_{nombre}.json"
    resumen = nota.with_suffix(".txt")

    evaluacion_pendiente = not nota.exists() or leer(nota)["total_prueba"]["puntaje_propuesto"] is None
    if evaluacion_pendiente and not os.getenv("GEMINI_API_KEY", "").strip() and sys.stdin.isatty():
        clave = getpass.getpass("Clave Gemini para esta sesion (Enter para trabajar hasta la verificacion): ").strip()
        if clave:
            os.environ["GEMINI_API_KEY"] = clave

    def comprobar(f):
        if leer(f).get("evaluacion") != trabajo.name:
            raise ValueError(f"El identificador de estudiante no corresponde: {f}")

    if not confirmada.exists() and not validada.exists():
        for modulo in ("cv2", "fitz", "numpy", "PIL", "PySide6.QtWidgets"):
            try:
                __import__(modulo)
            except ImportError as error:
                raise ValueError(f"Dependencia {modulo}: ejecuta Ejecutar.cmd para comprobar la instalacion.") from error
        if not lectura.exists() or leer(lectura)["estado"] == "leyendo":
            with urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as respuesta:
                disponibles = json.load(respuesta)["models"]
            if MODELO not in [m["name"] for m in disponibles]:
                raise ValueError(f"Instala el modelo con: ollama pull {MODELO}")
            if not trabajo.exists():
                trabajo.parent.mkdir(parents=True, exist_ok=True)
                with TemporaryDirectory(dir=trabajo.parent) as tmp:
                    intermedio = Path(tmp) / nombre
                    etapa("digitalizacion", "01_digitalizar.py", "--escaneo", pdf, "--plantilla", plantilla, "--salida", intermedio,
                          "--deposito-plantillas", ROOT / "Resultados" / "plantillas")
                    formato = formato_capas(intermedio)
                    formato["plantilla_relativa"] = Path(os.path.relpath(
                        ruta_plantilla(intermedio, formato), trabajo
                    )).as_posix()
                    escribir(intermedio / "trazos" / "formato.json", formato)
                    intermedio.rename(trabajo)
            sugerencias = base / ("regiones_" + identidad["plantilla"][:12].upper() + ".json")
            config = trabajo / "regiones_lectura.json"
            if not lectura.exists() or not config.is_file():
                etapa("regiones", "02_preparar_respuestas.py", "--ejecucion", trabajo,
                      "--config", sugerencias, "--config-alternativas",
                      trabajo / "regiones_alternativas.json")
            actual = huella(config)
            if datos.get("regiones_sha256", actual) != actual:
                raise ValueError("Las regiones cambiaron durante la lectura.")
            datos["regiones_sha256"] = actual
            escribir(estado, datos)
            etapa("lectura", "03_leer_respuestas.py", "--ejecucion", trabajo, "--config", config, "--modelo", MODELO)
        comprobar(lectura)
        archivar(lectura, salida / lectura.name)
        etapa("revision_transcripcion", "04_validar_lecturas.py", "--ejecucion", trabajo)
        if not validada.exists():
            print("Revision pausada. Abre otra vez este PDF para continuar.")
            return

    comprobar(lectura)
    archivar(lectura, salida / lectura.name)
    if validada.exists():
        comprobar(validada)
        archivar(validada, confirmada)
    comprobar(confirmada)
    if leer(confirmada)["estado"] != "confirmada":
        raise ValueError("La revision guardada aun no esta confirmada.")
    if (trabajo / "temporales").is_dir():
        shutil.rmtree(trabajo / "temporales")
    capas = trabajo / "trazos"
    if capas.is_dir():
        formato = formato_capas(trabajo)
        datos["almacenamiento_bytes"] = {
            "escaneo": pdf.stat().st_size,
            "plantilla": ruta_plantilla(trabajo, formato).stat().st_size,
            "trazos": sum(f.stat().st_size for f in capas.rglob("*") if f.is_file()),
            "plantilla_compartida": "plantilla_relativa" in formato,
            "formato_trazos": formato.get("extension", "png"),
        }
        escribir(estado, datos)
    with TemporaryDirectory(dir=salida) as tmp:
        v = Path(tmp) / verificacion.name
        etapa("verificacion", "05_verificar_respuestas.py", "--respuestas", confirmada, "--pauta", pauta, "--salida", v)
        archivar(v, verificacion)
        if evaluacion_pendiente:
            if resumen.exists() and not nota.exists():
                raise ValueError(f"Existe un TXT sin JSON. Revisa {resumen} antes de continuar.")
            if not os.getenv("GEMINI_API_KEY", "").strip():
                if os.getenv("REVISOR_INTERFAZ") == "1":
                    print("Verificacion guardada. Configura Gemini en la ventana y vuelve a procesar.")
                    return
                raise ValueError("Verificacion guardada. Abre Ejecutar.cmd desde la terminal que tiene GEMINI_API_KEY.")
            n = Path(tmp) / nota.name
            etapa("evaluacion", "07_evaluar_json.py", "--verificacion", verificacion, "--salida", n)
            if leer(n)["ejecucion"] != trabajo.name or not n.with_suffix(".txt").is_file():
                raise ValueError("La evaluacion no se completo.")
            n.replace(nota)
            n.with_suffix(".txt").replace(resumen)
    resultado = leer(nota)
    if resultado["ejecucion"] != trabajo.name:
        raise ValueError("La evaluacion existente corresponde a otra ejecucion.")
    if not resumen.exists():
        resumen.write_text(runpy.run_path(str(APP / "07_evaluar_json.py"))["resumen_txt"](resultado), encoding="utf-8-sig")
    print(f"Resumen disponible: {resumen}")
    if os.name == "nt" and not os.getenv("REVISOR_INTERFAZ"):
        os.startfile(resumen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", nargs="?", type=Path)
    args = parser.parse_args()
    try:
        pdf = args.pdf
        if pdf is None:
            from tkinter import Tk, filedialog
            ventana = Tk()
            ventana.withdraw()
            ruta = filedialog.askopenfilename(title="Selecciona la prueba respondida", initialdir=ROOT,
                                               filetypes=[("Escaneo PDF", "*.pdf")])
            ventana.destroy()
            if not ruta:
                sys.exit(0)
            pdf = Path(ruta)
        if pdf.suffix.lower() != ".pdf" or not pdf.is_file():
            raise ValueError(f"Selecciona un PDF existente: {pdf}")
        with exclusivo():
            procesar(pdf.resolve())
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"No se pudo continuar: {error}")
