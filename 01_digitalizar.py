import argparse
import json
import shutil
from pathlib import Path

import cv2
import fitz
import numpy as np
from PIL import Image


ESCALA = 2.5


def pagina_gris(pagina):
    pix = pagina.get_pixmap(
        matrix=fitz.Matrix(ESCALA, ESCALA),
        colorspace=fitz.csGRAY,
        alpha=False,
    )
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.height, pix.width
    ).copy()


def alinear(escaneo, plantilla):
    sift = cv2.SIFT_create(nfeatures=5000)
    kp_e, desc_e = sift.detectAndCompute(escaneo, None)
    kp_p, desc_p = sift.detectAndCompute(plantilla, None)

    if desc_e is None or desc_p is None:
        raise ValueError("Faltan puntos de referencia para alinear la página.")

    pares = cv2.BFMatcher().knnMatch(desc_e, desc_p, k=2)
    buenos = [
        par[0] for par in pares
        if len(par) == 2 and par[0].distance < 0.72 * par[1].distance
    ]
    if len(buenos) < 12:
        raise ValueError("Hay pocas coincidencias entre escaneo y plantilla.")

    origen = np.float32([kp_e[m.queryIdx].pt for m in buenos])
    destino = np.float32([kp_p[m.trainIdx].pt for m in buenos])
    matriz, mascara = cv2.findHomography(origen, destino, cv2.RANSAC, 4)

    if matriz is None or mascara is None or int(mascara.sum()) < 12:
        raise ValueError("No se pudo confirmar la alineación de la página.")

    alto, ancho = plantilla.shape
    return cv2.warpPerspective(
        escaneo, matriz, (ancho, alto), borderValue=255
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plantilla", required=True, type=Path)
    parser.add_argument("--escaneo", required=True, type=Path)
    parser.add_argument("--salida", required=True, type=Path)
    args = parser.parse_args()

    carpeta = args.salida
    carpeta.mkdir(parents=True, exist_ok=False)
    temporales = carpeta / "temporales"
    trazos = carpeta / "trazos"
    temporales.mkdir()
    trazos.mkdir()
    shutil.copyfile(args.plantilla, carpeta / "plantilla.pdf")

    with fitz.open(args.plantilla) as base, fitz.open(args.escaneo) as leido:
        if len(base) != len(leido):
            raise ValueError("El escaneo y la plantilla tienen distinta cantidad de páginas.")

        for indice in range(len(base)):
            numero = indice + 1
            plantilla = pagina_gris(base[indice])
            try:
                alineada = alinear(pagina_gris(leido[indice]), plantilla)
            except ValueError as error:
                raise ValueError(f"Página {numero}: {error}") from error

            # Fuente común para las 17 lecturas.
            Image.fromarray(alineada).save(
                temporales / f"pagina_{numero:02}.png"
            )

            # Oscurecimiento respecto de la plantilla, sin umbral binario.
            # Mantiene el lápiz tenue, aunque puede conservar ruido del papel.
            diferencia = cv2.subtract(plantilla, alineada)
            Image.fromarray(diferencia).save(
                trazos / f"pagina_{numero:02}.png"
            )
            print(f"Página {numero}/{len(base)} alineada.")

    (trazos / "formato.json").write_text(
        json.dumps({"escala": ESCALA, "tipo": "diferencia_gris"}),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()