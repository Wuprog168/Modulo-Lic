import argparse
import hashlib
import json
from pathlib import Path

import cv2
import fitz
import numpy as np
from PIL import Image


ROMANOS = ["I", "II", "III", "IV", "V"]


def preguntas():
    items = []
    for i in range(1, 6):
        pagina = 2 if i <= 3 else 3
        items.append((f"ALT-{i:02}", "alternativa", pagina))
    items += [(f"CORTA-{n}", "corta", 4) for n in ROMANOS]
    items += [(f"VF-{n}", "vf", 4) for n in ROMANOS]
    items += [("DES-01", "desarrollo", 5), ("DES-02", "desarrollo", 6)]
    return items


def seleccionar(pagina, pid):
    pix = pagina.get_pixmap(colorspace=fitz.csGRAY, alpha=False)
    gris = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.height, pix.width
    )
    vista = cv2.cvtColor(gris, cv2.COLOR_GRAY2BGR)
    titulo = f"{pid} - arrastra un rectangulo y pulsa ENTER"
    try:
        x, y, w, h = cv2.selectROI(
            titulo, vista, showCrosshair=True, fromCenter=False
        )
    finally:
        cv2.destroyAllWindows()

    if w < 3 or h < 3:
        raise ValueError(f"Selección cancelada o demasiado pequeña para {pid}.")
    return [x / pix.width, y / pix.height,
            (x + w) / pix.width, (y + h) / pix.height]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ejecucion", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()

    plantilla = args.ejecucion / "plantilla.pdf"
    huella = hashlib.sha256(plantilla.read_bytes()).hexdigest()
    catalogo = preguntas()

    if args.config.exists():
        config = json.loads(args.config.read_text(encoding="utf-8"))
        if config["plantilla_sha256"] != huella:
            raise ValueError("La configuración corresponde a otra plantilla.")
    else:
        config = {"plantilla_sha256": huella, "preguntas": {}}

    with fitz.open(plantilla) as pdf:
        for pid, tipo, pagina in catalogo:
            if pid in config["preguntas"]:
                continue
            caja = seleccionar(pdf[pagina - 1], pid)
            config["preguntas"][pid] = {
                "tipo": tipo, "pagina": pagina, "caja": caja
            }
            # Guardar cada rectángulo para poder continuar si se interrumpe.
            args.config.write_text(
                json.dumps(config, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    temporales = args.ejecucion / "temporales"
    for pid, _, _ in catalogo:
        region = config["preguntas"][pid]
        with Image.open(temporales / f"pagina_{region['pagina']:02}.png") as im:
            x0, y0, x1, y1 = region["caja"]
            caja = (
                round(x0 * im.width), round(y0 * im.height),
                round(x1 * im.width), round(y1 * im.height),
            )
            im.crop(caja).save(temporales / f"{pid}.png")

    print(f"{len(catalogo)} regiones preparadas desde el escaneo alineado.")


if __name__ == "__main__":
    main()