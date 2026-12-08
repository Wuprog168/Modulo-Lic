"""Archivo de capas y plantillas para el revisor."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageChops


def huella_pdf(ruta):
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def compartir_plantilla(origen, deposito, ejecucion):
    contenido = origen.read_bytes()
    huella = hashlib.sha256(contenido).hexdigest()
    deposito = deposito.resolve()
    deposito.mkdir(parents=True, exist_ok=True)
    destino = deposito / f"{huella}.pdf"
    if not destino.exists():
        with NamedTemporaryFile(dir=deposito, delete=False) as archivo:
            temporal = Path(archivo.name)
            archivo.write(contenido)
        try:
            temporal.replace(destino)
        finally:
            temporal.unlink(missing_ok=True)
    if huella_pdf(destino) != huella:
        raise ValueError(f"La plantilla compartida está dañada: {destino}")
    return {
        "plantilla_sha256": huella,
        "plantilla_relativa": Path(os.path.relpath(destino, ejecucion.resolve())).as_posix(),
    }


def formato_capas(ejecucion):
    ruta = ejecucion / "trazos" / "formato.json"
    return json.loads(ruta.read_text(encoding="utf-8-sig"))


def ruta_plantilla(ejecucion, formato=None):
    formato = formato_capas(ejecucion) if formato is None else formato
    relativa = formato.get("plantilla_relativa", "plantilla.pdf")
    ruta = (ejecucion / relativa).resolve()
    if not ruta.is_file():
        raise FileNotFoundError(f"Falta la plantilla de esta prueba: {ruta}")
    esperada = formato.get("plantilla_sha256")
    if esperada and huella_pdf(ruta) != esperada:
        raise ValueError(f"La plantilla no coincide con la revisión: {ruta}")
    return ruta


def guardar_webp(imagen, ruta):
    imagen.save(ruta, format="WEBP", lossless=True, exact=True, method=6)
    with Image.open(ruta) as capa:
        recuperada = capa.convert(imagen.mode)
        if recuperada.size != imagen.size or recuperada.tobytes() != imagen.tobytes():
            raise ValueError(f"La capa WebP no recuperó los píxeles originales: {ruta.name}")


def recomponer_pagina(pagina, ejecucion, numero, formato):
    import fitz

    pix = pagina.get_pixmap(matrix=fitz.Matrix(formato["escala"], formato["escala"]),
                            colorspace=fitz.csGRAY, alpha=False)
    base = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    extension = formato.get("extension", "png")
    ruta = ejecucion / "trazos" / f"pagina_{numero:02}.{extension}"
    with Image.open(ruta) as capa:
        tinta = capa.convert("L")
    if base.size != tinta.size:
        raise ValueError(f"La capa {ruta.name} tiene dimensiones incompatibles.")
    return ImageChops.subtract(base, tinta)
