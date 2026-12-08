"""Genera el PDF reconstruido para una auditoría."""
import argparse
import io
from pathlib import Path

import fitz

from almacenamiento import formato_capas, recomponer_pagina, ruta_plantilla


def recomponer(ejecucion, salida):
    formato = formato_capas(ejecucion)
    if formato.get("tipo") != "diferencia_gris":
        raise ValueError("El formato de las capas no es compatible con este reconstructor.")
    plantilla = ruta_plantilla(ejecucion, formato)
    with fitz.open(plantilla) as base, fitz.open() as pdf:
        for numero, pagina in enumerate(base, start=1):
            imagen = recomponer_pagina(pagina, ejecucion, numero, formato)
            con_tinta = io.BytesIO()
            imagen.save(con_tinta, format="PNG")
            destino = pdf.new_page(width=pagina.rect.width, height=pagina.rect.height)
            destino.insert_image(destino.rect, stream=con_tinta.getvalue())
        with salida.open("xb") as archivo:
            archivo.write(pdf.tobytes(deflate=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ejecucion", required=True, type=Path,
                        help="Carpeta que contiene trazos/formato.json")
    parser.add_argument("--salida", required=True, type=Path)
    args = parser.parse_args()
    try:
        recomponer(args.ejecucion, args.salida)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"PDF reconstruido: {args.salida}")


if __name__ == "__main__":
    main()
