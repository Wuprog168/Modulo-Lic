import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from almacenamiento import ruta_plantilla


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


def seleccionar(gris, pid, indicacion):
    alto, ancho = gris.shape
    vista = cv2.cvtColor(gris, cv2.COLOR_GRAY2BGR)
    titulo = f"{pid} - selecciona {indicacion} y pulsa ENTER"
    try:
        x, y, w, h = cv2.selectROI(
            titulo, vista, showCrosshair=True, fromCenter=False
        )
    finally:
        cv2.destroyAllWindows()

    if w < 3 or h < 3:
        raise ValueError(f"Selección cancelada o demasiado pequeña para {pid}.")
    return [x / ancho, y / alto, (x + w) / ancho, (y + h) / alto]


def caja_pixeles(caja, ancho, alto):
    return tuple(round(v * escala) for v, escala in zip(caja, (ancho, alto, ancho, alto)))


def confirmar_region(gris, pid, indicacion, sugerida):
    if sugerida is not None:
        alto, ancho = gris.shape
        x0, y0, x1, y1 = caja_pixeles(sugerida, ancho, alto)
        vista = cv2.cvtColor(gris, cv2.COLOR_GRAY2BGR)
        cv2.rectangle(vista, (x0, y0), (x1, y1), (20, 130, 30), 2)
        titulo = f"{pid} | ENTER: confirmar | R: ajustar | ESC: salir"
        try:
            cv2.imshow(titulo, vista)
            while cv2.getWindowProperty(titulo, cv2.WND_PROP_VISIBLE) >= 1:
                tecla = cv2.waitKey(80) & 255
                if tecla in (10, 13):
                    return sugerida
                if tecla in (ord("r"), ord("R")):
                    break
                if tecla == 27:
                    raise ValueError(f"Revisión de regiones pausada en {pid}.")
            else:
                raise ValueError(f"Revisión de regiones pausada en {pid}.")
        finally:
            cv2.destroyAllWindows()
    return seleccionar(gris, pid, indicacion)


def guardar_config(ruta, datos):
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    temporal.replace(ruta)


def cargar_config(ruta, huella):
    if not ruta.exists():
        return {"plantilla_sha256": huella, "preguntas": {}}
    datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
    if datos["plantilla_sha256"] != huella:
        raise ValueError("La configuración corresponde a otra plantilla.")
    return datos


def preparar(ejecucion, config_base, sugerencias_alternativas=None):
    huella = hashlib.sha256(ruta_plantilla(ejecucion).read_bytes()).hexdigest()
    base = cargar_config(config_base, huella)
    ruta_local = ejecucion / "regiones_confirmadas.json"
    local = cargar_config(ruta_local, huella)
    alternativas = (cargar_config(sugerencias_alternativas, huella)["preguntas"]
                    if sugerencias_alternativas else {})
    temporales = ejecucion / "temporales"
    catalogo = preguntas()

    for pid, tipo, pagina in catalogo:
        if pid in local["preguntas"]:
            continue
        es_alternativa = tipo == "alternativa"
        region = alternativas.get(pid) or base["preguntas"].get(pid)
        sugerida = None
        if region and (not es_alternativa or region.get("incluye_enunciado")):
            sugerida = region["caja"]
            pagina = region["pagina"]
        indicacion = "enunciado, opciones y marca" if es_alternativa else "respuesta"
        with Image.open(temporales / f"pagina_{pagina:02}.png") as im:
            vista = im.convert("L")
            vista.thumbnail((850, 820))
            caja = confirmar_region(np.asarray(vista), pid, indicacion, sugerida)
        confirmada = {"tipo": tipo, "pagina": pagina, "caja": caja}
        if es_alternativa:
            confirmada["incluye_enunciado"] = True
        local["preguntas"][pid] = confirmada
        guardar_config(ruta_local, local)
        if not es_alternativa and pid not in base["preguntas"]:
            base["preguntas"][pid] = confirmada
            guardar_config(config_base, base)

    for pid, _, _ in catalogo:
        region = local["preguntas"][pid]
        with Image.open(temporales / f"pagina_{region['pagina']:02}.png") as im:
            im.crop(caja_pixeles(region["caja"], im.width, im.height)).save(temporales / f"{pid}.png")

    guardar_config(ejecucion / "regiones_lectura.json", local)
    print(f"{len(catalogo)} regiones confirmadas en el escaneo de esta prueba.", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ejecucion", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--config-alternativas", type=Path)
    args = parser.parse_args()
    try:
        preparar(args.ejecucion, args.config, args.config_alternativas)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
