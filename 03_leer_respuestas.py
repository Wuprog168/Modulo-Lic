"""Lectura de las regiones de Pipeline01. --probar-desarrollos solo imprime resultados."""
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
from urllib.request import Request, urlopen

from PIL import Image

from almacenamiento import ruta_plantilla

# Contexto de la plantilla distribuida. Una región con enunciado propio tiene prioridad.
HUELLA_PLANTILLA = "ff267493ca3f73b718ada9bee389be139cc5f74818285c34958a6bfa19f59ca9"
CONSIGNAS = {
    5: "Encontrar la expresión lógica equivalente al circuito de la figura, reducirla, "
       "expresarla como producto de sumas y dibujar el diagrama del circuito reducido.",
    6: "Decodificar el mensaje ASCII «[ t P z». Encontrar la representación hexadecimal "
       "de cada carácter, añadir -15 decimal a cada valor y transformar el resultado a texto.",
}

def consultar(imagen, instruccion, modelo):
    buffer = io.BytesIO()
    imagen.save(buffer, format="PNG")
    mensaje = {"role": "user", "content": instruccion,
               "images": [base64.b64encode(buffer.getvalue()).decode("ascii")]}
    cuerpo = {"model": modelo, "stream": False, "format": "json",
              "options": {"temperature": 0}, "messages": [mensaje]}
    if modelo == "qwen3.5:4b":
        cuerpo["think"] = False
    peticion = Request("http://127.0.0.1:11434/api/chat",
                       data=json.dumps(cuerpo).encode(), headers={"Content-Type": "application/json"})
    with urlopen(peticion, timeout=600) as respuesta:
        contenido = json.load(respuesta)["message"]["content"]
    try:
        bruto = json.loads(contenido)
    except json.JSONDecodeError:
        bruto = None
    return bruto if isinstance(bruto, dict) else {"salida_sin_estructurar": contenido}


def cadenas(valor):
    if isinstance(valor, str):
        return [valor.strip()] if valor.strip() else []
    if isinstance(valor, list):
        return [s.strip() for s in valor if isinstance(s, str) and s.strip()]
    return []


def parte(valor, bruto):
    valor = "\n".join(cadenas(valor)) or None
    return {"lectura_automatica": valor, "estado_lectura": "propuesta" if valor else "inconclusa",
            "detalle_modelo": bruto, "decision_docente": "pendiente", "respuesta_validada": None}


def graficos(respuesta):
    valor = respuesta.get("graficos")
    return [g for g in valor if isinstance(g, dict)] if isinstance(valor, list) else []


def diagramas(respuesta):
    return [
        grafico for grafico in graficos(respuesta)
        if not re.search(r"tabla|ecuaci[oó]n|expresi[oó]n|f[oó]rmula",
                         str(grafico.get("tipo") or ""), re.I)
    ]


def elemento_visible(elemento):
    if isinstance(elemento, str):
        return elemento.strip()
    if not isinstance(elemento, dict):
        return ""
    campos = []
    for clave, valor in elemento.items():
        textos = cadenas(valor)
        if textos:
            campos.append(f"{clave.replace('_', ' ')}: {', '.join(textos)}")
    return " · ".join(campos)


def elementos_visibles(grafico):
    valor = grafico.get("elementos")
    if not isinstance(valor, list):
        valor = [valor]
    return [texto for elemento in valor if (texto := elemento_visible(elemento))]


def extremo_visible(valor):
    if not isinstance(valor, str) or valor.strip().lower() in (
        "", "?", "[?]", "desconocido", "desconocida", "ilegible",
    ):
        return "[?]"
    return valor.strip()


def mostrar_tabla(tabla):
    if not isinstance(tabla, dict):
        return "Tabla pendiente: no se recuperó su estructura."
    encabezados = tabla.get("encabezados", [])
    filas = tabla.get("filas", [])
    if not isinstance(filas, list) or not filas or not all(isinstance(f, list) and f for f in filas):
        return "Tabla pendiente: verificar la distribución de las celdas en la imagen."
    matriz = ([encabezados] if isinstance(encabezados, list) and encabezados else []) + filas
    if len({len(fila) for fila in matriz}) != 1:
        return "Tabla pendiente: las filas recuperadas tienen distinto número de columnas."
    celdas = [[str(v).strip() if isinstance(v, (str, int, float)) and str(v).strip()
               else "[?]" for v in fila] for fila in matriz]
    anchos = [max(map(len, columna)) for columna in zip(*celdas)]
    lineas = [" | ".join(v.ljust(a) for v, a in zip(fila, anchos)).rstrip() for fila in celdas]
    if encabezados and isinstance(encabezados, list):
        lineas.insert(1, "-+-".join("-" * ancho for ancho in anchos))
    return "\n".join(lineas)


def compactar(texto):
    return "".join(texto.split())


def quitar_secuencia(pasos, secuencia):
    """Retira una repetición completa y contigua; conserva anotaciones adicionales."""
    ancho = len(secuencia)
    if ancho < 2:
        return
    claves = [compactar(p) for p in pasos]
    for inicio in range(len(pasos) - ancho + 1):
        if claves[inicio:inicio + ancho] == secuencia:
            del pasos[inicio:inicio + ancho]
            return


def procedimiento_visible(escritura, tablas, resultado):
    pasos = [linea.strip() for paso in cadenas(escritura.get("procedimiento"))
             for linea in paso.splitlines() if linea.strip()]
    for tabla in tablas:
        if mostrar_tabla(tabla).startswith("Tabla pendiente:"):
            continue
        filas = tabla["filas"]
        matriz = tabla.get("encabezados") or []
        matriz = ([matriz] if isinstance(matriz, list) and matriz else []) + filas
        matriz = [[compactar(str(v)) for v in fila] for fila in matriz]
        quitar_secuencia(pasos, ["|".join(fila) for fila in matriz])
        for i, fila in enumerate(matriz):
            # Aritmética vertical: una igualdad por columna repetida como texto.
            if i + 2 < len(matriz):
                operando, valor = matriz[i + 1:i + 3]
                if all(re.fullmatch(r"[+−*/×÷-]\d+", v) for v in operando):
                    quitar_secuencia(pasos, [a + b + "=" + c
                                             for a, b, c in zip(fila, operando, valor)])
            if i + 1 < len(matriz) and all(v in ("↓", "→") for v in matriz[i + 1]):
                quitar_secuencia(pasos, [a + b for a, b in zip(fila, matriz[i + 1])])
            quitar_secuencia(pasos, fila)
    if pasos and resultado and compactar(pasos[-1]) == compactar("\n".join(resultado)):
        pasos.pop()
    return pasos


def zona(imagen, valor):
    """Coordenadas del modelo en milésimas, con margen para conservar extremos."""
    if not isinstance(valor, list) or len(valor) != 4 or any(type(n) not in (int, float) or not 0 <= n <= 1000 for n in valor):
        return None
    x, y, u, v = valor
    if u <= x or v <= y:
        return None
    w, h = imagen.size
    caja = [round(max(0, x-18)*w/1000), round(max(0, y-18)*h/1000),
            round(min(1000, u+18)*w/1000), round(min(1000, v+18)*h/1000)]
    return caja if caja[2]-caja[0] >= 12 and caja[3]-caja[1] >= 12 else None


def ampliar(imagen, caja):
    recorte = imagen.crop(caja)
    escala = min(2, 1600/max(recorte.size))
    if escala > 1:
        return recorte.resize(tuple(round(n*escala) for n in recorte.size), Image.Resampling.LANCZOS)
    return recorte


def leer_desarrollo(imagen, modelo, enunciado="", requiere_grafico=None):
    contexto = f"Enunciado de referencia: {enunciado or '(no disponible)'}. "
    escritura = consultar(imagen, contexto +
        'Transcribe solo la escritura del estudiante, sin resolver ni juzgar. Devuelve JSON: '
        '"procedimiento": lista de textos, un renglón por paso fuera de tablas; conserva a), b), c) y las anotaciones. Transcribe cálculos dispuestos en columnas solo en tablas. Omite de los pasos las etiquetas del dibujo; '
        '"tablas": lista de objetos con "encabezados" (lista de celdas, vacía si no hay encabezado) '
        'y "filas" (lista de listas de celdas, una lista por fila visible). Conserva títulos '
        'de filas, orden, signos, ceros y unos, y usa [?] para celdas ilegibles. '
        'Solo transcribe tablas manuscritas. "resultado_enmarcado": copia literal del resultado final manuscrito dentro del recuadro, sin flechas externas ni texto vecino, o null si no se distingue. "resultado_final": texto o null; '
        '"dudas": lista de textos; "estado_grafico": observado, incierto o sin_grafico_visible '
        'según veas un dibujo manuscrito independiente de ecuaciones y tablas.', modelo)
    detalle = {"enunciado": enunciado, "lectura_escrita": escritura}
    bloques = []
    tablas = escritura.get("tablas")
    tablas = tablas if isinstance(tablas, list) else []
    ubicaciones = consultar(imagen, contexto +
        'Localiza el resultado final del alumno según la consigna y cualquier diagrama manuscrito. '
        'Devuelve {"resultado":caja o null,"dibujo":caja o null}. Cada caja es [izquierda,arriba,derecha,abajo] '
        'en escala 0 a 1000 con origen arriba a la izquierda. Incluye el rótulo y el texto adyacente, '
        'o el recuadro individual del resultado. El borde de la página no identifica un resultado. '
        'Excluye operaciones auxiliares, tablas y dibujos impresos. Incluye todos los cables del diagrama.', modelo)
    cajas = {k: zona(imagen, ubicaciones.get(k)) for k in ("resultado", "dibujo")}
    detalle["zonas_px"] = cajas
    resultado = []
    rotulo = ""
    if cajas["resultado"]:
        foco = consultar(ampliar(imagen, cajas["resultado"]), contexto +
            'Lee este recorte. Devuelve {"marca":"rotulo" o "recuadro" o "ninguna",'
            '"rotulo":texto literal o null,"texto":texto junto al rótulo o dentro del recuadro, o null}. '
            'El rótulo debe identificar la respuesta solicitada. Un cálculo lateral aislado no es un resultado. '
            'Conserva signos, mayúsculas y errores del alumno. Usa [?] para caracteres ilegibles.', modelo)
        detalle["lectura_resultado"] = foco
        rotulo = " ".join(cadenas(foco.get("rotulo")))
        if foco.get("marca") == "recuadro" or (foco.get("marca") == "rotulo" and rotulo):
            resultado = cadenas(foco.get("texto"))
    pasos = procedimiento_visible(escritura, tablas, resultado)
    if pasos:
        bloques.append("Procedimiento\n" + "\n".join(pasos))
    for i, tabla in enumerate(tablas, 1):
        bloques.append(f"Tabla {i}\n" + mostrar_tabla(tabla))
    if rotulo and cajas["resultado"]:
        bloques.append("Rótulo observado\n" + rotulo)
    if resultado:
        bloques.append("Resultado escrito\n" + "\n".join(resultado))
    else:
        bloques.append("Resultado escrito\nPendiente de comprobar en la imagen.")
    dudas = cadenas(escritura.get("dudas"))
    if dudas:
        bloques.append("Dudas de lectura\n" + "\n".join(dudas))

    instruccion_dibujo = contexto + (
        'Busca cualquier diagrama manuscrito del estudiante. Usa {"graficos":[]} '
        'si la imagen no contiene ninguno. Distingue las figuras impresas, tablas y ecuaciones. '
        'Devuelve "graficos" como lista de objetos con "tipo", "elementos" y "conexiones". '
        'Identifica también figuras parciales aunque haya cables difíciles de seguir. '
        'Cada conexión lleva "origen" y "destino". Usa [?] para los extremos no legibles '
        'y anota los cruces, símbolos o compuertas dudosos en "dudas". '
        'Sigue los trazos visibles sin deducir conexiones a partir de las expresiones.'
    )
    if requiere_grafico is None:
        requiere_grafico = bool(re.search(r"dibuj|diagram|gr[aá]fic|esquem|circuit", enunciado, re.I))
    estado = "requiere_revision"
    if cajas["dibujo"]:
        dibujo = consultar(ampliar(imagen, cajas["dibujo"]), instruccion_dibujo, modelo)
        if not any(g.get("elementos") or g.get("conexiones") for g in diagramas(dibujo)):
            detalle["lectura_dibujo_ampliado"] = dibujo
            dibujo = consultar(imagen, instruccion_dibujo, modelo)
    else:
        dibujo = consultar(imagen, instruccion_dibujo, modelo)

    detalle["lectura_grafica"] = dibujo
    if graficos(dibujo) or requiere_grafico or "salida_sin_estructurar" in dibujo:
        vistas = []
        hay_conexion = False
        for grafico in diagramas(dibujo):
            tipo = str(grafico.get("tipo") or "Dibujo")
            lineas = [tipo]
            lineas.extend(cadenas(grafico.get("ubicacion")))
            elementos = elementos_visibles(grafico)
            if elementos:
                lineas.extend(["Elementos", *["- " + texto for texto in elementos]])
            conexiones = grafico.get("conexiones", [])
            if isinstance(conexiones, list):
                for conexion in conexiones:
                    if isinstance(conexion, dict):
                        origen = extremo_visible(conexion.get("origen"))
                        destino = extremo_visible(conexion.get("destino"))
                        lineas.append(f"- {origen} → {destino}")
                        hay_conexion |= "[?]" not in (origen, destino)
                    elif isinstance(conexion, str) and conexion.strip():
                        lineas.append("- " + conexion.strip())
            for duda in cadenas(grafico.get("dudas")):
                lineas.append("Duda: " + duda)
            vistas.append("\n".join(lineas))
        if vistas or requiere_grafico or "salida_sin_estructurar" in dibujo:
            bloques.append("Interpretación del dibujo\n" +
                           ("\n\n".join(vistas) or "Pendiente: comprobar el dibujo en el escaneo."))
        if (vistas or requiere_grafico or "salida_sin_estructurar" in dibujo) and not hay_conexion:
            estado = "interpretacion_inconclusa"
    salida = parte("\n\n".join(bloques), detalle)
    salida["estado_lectura"] = estado
    return {"desarrollo_completo": salida}


def leer(imagen, tipo, pid, modelo, enunciado="", requiere_grafico=None):
    if tipo == "desarrollo":
        return leer_desarrollo(imagen, modelo, enunciado, requiere_grafico)
    if tipo == "alternativa":
        bruto = consultar(imagen,
            'Lee una pregunta de selección múltiple. Devuelve un objeto JSON con "enunciado", '
            '"seleccion" y "dudas". Copia literalmente el enunciado impreso completo, incluyendo '
            'sus expresiones, bases, números y operadores. Usa dígitos normales para los '
            'subíndices (2A₁₆ como 2A16). Excluye el número de pregunta y las opciones. '
            'En "seleccion" indica la letra marcada a mano (A, B, C o D), o null si es '
            'ambigua o ausente. Usa [?] donde el enunciado sea ilegible. No resuelvas la pregunta.',
            modelo)
        seleccion = str(bruto.get("seleccion") or "").strip().upper()
        return {"seleccion": parte(seleccion if seleccion in ("A", "B", "C", "D") else None, bruto),
                "enunciado": parte(bruto.get("enunciado"), bruto)}
    if tipo == "vf":
        opciones = "VF"
        bruto = consultar(imagen, f"Identifica la única opción marcada a mano ({', '.join(opciones)}). "
            'Devuelve JSON con "seleccion" y "dudas". Usa null si falta la marca, es múltiple o ambigua.', modelo)
        elegida = str(bruto.get("seleccion") or "").strip().upper()
        return {"seleccion": parte(elegida if elegida in list(opciones) else None, bruto)}
    if tipo == "corta":
        bruto = consultar(imagen, 'Transcribe literalmente lo manuscrito, conservando signos, '
            'negaciones y mayúsculas. Devuelve JSON con "transcripcion", "resultado_final" '
            'y "dudas". Usa [?] para símbolos ilegibles.', modelo)
        return {"respuesta": parte(bruto.get("transcripcion") or bruto.get("resultado_final"), bruto)}
    raise ValueError(f"Tipo desconocido para {pid}: {tipo}")


def guardar(ruta, datos):
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporal, ruta)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ejecucion", type=Path)
    ap.add_argument("--config", type=Path)
    ap.add_argument("--modelo", default="qwen3-vl:4b-instruct")
    ap.add_argument("--probar-desarrollos", action="store_true")
    a = ap.parse_args()
    carpeta = a.ejecucion
    if carpeta is None and a.probar_desarrollos:
        completadas = sorted(Path("ejecuciones").glob("*/respuestas.json"), reverse=True)
        carpeta = next((p.parent for p in completadas if (p.parent / "temporales").is_dir()), None)
    if carpeta is None:
        ap.error("Indica --ejecucion con la carpeta que contiene los recortes.")
    plantilla = ruta_plantilla(carpeta)
    huella = hashlib.sha256(plantilla.read_bytes()).hexdigest()
    config = a.config or Path(__file__).resolve().with_name(f"regiones_{huella[:12]}.json")
    archivo = carpeta / "respuestas.json"
    previo = json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else {}
    if a.probar_desarrollos and not a.config and previo.get("preguntas"):
        regiones = previo["preguntas"]
    else:
        catalogo = json.loads(config.read_text(encoding="utf-8-sig"))
        if catalogo.get("plantilla_sha256", huella).lower() != huella:
            ap.error("El catálogo pertenece a otra plantilla.")
        regiones = catalogo["preguntas"]
    if not a.probar_desarrollos and len(regiones) != 17:
        ap.error("Se esperaban las 17 regiones de Pipeline01.")
    if previo and not a.probar_desarrollos and previo["modelo"] != a.modelo:
        ap.error("La ejecución ya contiene lecturas de otro modelo.")
    datos = previo or {"evaluacion": carpeta.name, "modelo": a.modelo,
                       "estado": "leyendo", "preguntas": {}}
    print(f"Ejecución: {carpeta}", flush=True)
    procesadas = 0
    for pid, region in regiones.items():
        tipo = region["tipo"]
        if a.probar_desarrollos:
            if tipo != "desarrollo":
                continue
        elif pid in datos["preguntas"]:
            continue
        enunciado = region.get("enunciado") or ""
        if not enunciado and tipo == "desarrollo" and huella == HUELLA_PLANTILLA:
            enunciado = CONSIGNAS.get(int(region["pagina"]), "")
        print(f"Leyendo {pid}...", flush=True)
        with Image.open(carpeta / "temporales" / f"{pid}.png") as imagen:
            partes = leer(imagen, tipo, pid, a.modelo, enunciado, region.get("requiere_grafico"))
        procesadas += 1
        if a.probar_desarrollos:
            vista = partes["desarrollo_completo"]
            print(vista["lectura_automatica"] or "(sin lectura)", "\nEstado:", vista["estado_lectura"])
        else:
            datos["preguntas"][pid] = {**region, "partes": partes}
            guardar(archivo, datos)
    if a.probar_desarrollos:
        if not procesadas:
            ap.error("No se encontraron regiones de desarrollo en esta ejecución.")
        return
    if set(datos["preguntas"]) != set(regiones):
        ap.error("Las lecturas guardadas no corresponden al catálogo completo.")
    if datos["estado"] == "leyendo":
        datos["estado"] = "pendiente_revision"
        guardar(archivo, datos)


if __name__ == "__main__":
    main()
