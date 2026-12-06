"""Cruza la pauta con la transcripción confirmada. Usa solo la biblioteca estándar."""
import argparse
import ast
from collections import Counter
from itertools import product
import json
from pathlib import Path
import re


def expresion(texto):
    s = re.sub(r"\s+", "", texto).upper().translate(str.maketrans("¬·*", "~&&"))
    if not re.fullmatch(r"[A-Z01~+&()]{1,300}", s):
        raise ValueError("Notación booleana no reconocida")
    s = re.sub(r"(?<=[A-Z01)])(?=[A-Z01(~])", "&", s).replace("+", "|")
    arbol = ast.parse(s, mode="eval").body
    permitidos = (ast.Name, ast.Load, ast.Constant, ast.UnaryOp, ast.Invert,
                  ast.BitAnd, ast.BitOr, ast.BinOp)
    if any(not isinstance(n, permitidos) for n in ast.walk(arbol)):
        raise ValueError("Operador no reconocido")
    return arbol


def valor(n, valores):
    if isinstance(n, ast.Name):
        return valores[n.id]
    if isinstance(n, ast.Constant):
        return bool(n.value)
    if isinstance(n, ast.UnaryOp):
        return not valor(n.operand, valores)
    a, b = valor(n.left, valores), valor(n.right, valores)
    return a and b if isinstance(n.op, ast.BitAnd) else a or b


def literal(n):
    return isinstance(n, (ast.Name, ast.Constant)) or (
        isinstance(n, ast.UnaryOp) and isinstance(n.operand, (ast.Name, ast.Constant)))


def forma(n, exterior, interior):
    if isinstance(n, ast.BinOp) and isinstance(n.op, exterior):
        return forma(n.left, exterior, interior) and forma(n.right, exterior, interior)
    if isinstance(n, ast.BinOp) and isinstance(n.op, interior):
        return termino(n, interior)
    return literal(n)


def termino(n, operador):
    if isinstance(n, ast.BinOp) and isinstance(n.op, operador):
        return termino(n.left, operador) and termino(n.right, operador)
    return literal(n)


def comparacion(texto, referencia, formato=None):
    try:
        a, b = expresion(texto), expresion(referencia)
    except (SyntaxError, ValueError, RecursionError):
        return {"estado": "revision", "motivo": "Expresión ilegible o no compatible"}
    letras = sorted({n.id for t in (a, b) for n in ast.walk(t) if isinstance(n, ast.Name)})
    if len(letras) > 12:
        return {"estado": "revision", "motivo": "Más de 12 variables"}
    salida = {"equivalente": True}
    if formato:
        ops = (ast.BitOr, ast.BitAnd) if formato == "sop" else (ast.BitAnd, ast.BitOr)
        salida["forma_" + formato] = forma(a, *ops)
    for fila in product((0, 1), repeat=len(letras)):
        v = dict(zip(letras, fila))
        if valor(a, v) != valor(b, v):
            salida.update(equivalente=False, contraejemplo=v,
                          valor_estudiante=int(valor(a, v)), valor_referencia=int(valor(b, v)))
            break
    salida["estado"] = "coincide" if salida["equivalente"] and salida.get("forma_" + str(formato), True) else "discrepa"
    return salida


def comprobar(c, tipo, partes):
    if tipo == "desarrollo":
        if not any(texto.strip() for texto in partes.values()):
            return {"estado": "revision", "motivo": "Falta una lectura validada del desarrollo"}
        return {"estado": "pendiente_evaluacion_por_criterio",
                "motivo": "Desarrollo abierto conservado para evaluación con la rúbrica"}
    clave, ref = c["criterio_id"], c["referencia"]
    pendiente = {"estado": "revision", "motivo": "Sin evidencia inequívoca para este criterio"}
    if clave in ("seleccion", "sop"):
        dato = partes.get("seleccion" if clave == "seleccion" else "respuesta", "").strip()
        if not dato:
            return pendiente
        if clave == "sop":
            return comparacion(dato, ref, "sop")
        if not re.fullmatch("[VF]" if tipo == "vf" else "[A-Z]", dato.upper()):
            return pendiente
        return {"estado": "coincide" if dato.upper() == ref else "discrepa", "evidencia": dato}

    return pendiente


def verificar(respuestas, pauta):
    if respuestas.get("estado") != "confirmada":
        raise ValueError("Primero confirma la revisión docente en el paso 04.")
    preguntas = respuestas["preguntas"]
    if preguntas.keys() != pauta["preguntas"].keys():
        raise ValueError("Los identificadores de las dos entradas difieren: " +
                         ", ".join(sorted(preguntas.keys() ^ pauta["preguntas"].keys())))
    filas = {}
    for pid, p in pauta["preguntas"].items():
        r = preguntas[pid]
        if r["tipo"] != p["tipo"]:
            raise ValueError(f"Tipo de pregunta incompatible en {pid}")
        partes = {k: x["respuesta_validada"] for k, x in r["partes"].items()
                  if x.get("decision_docente") in ("aceptada", "corregida")
                  and isinstance(x.get("respuesta_validada"), str)}
        criterios = [dict(c, comprobacion=comprobar(c, p["tipo"], partes)) for c in p["criterios"]]
        estados = {c["comprobacion"]["estado"] for c in criterios}
        estado = next(iter(estados)) if len(estados) == 1 else "mixto"
        filas[pid] = dict(tipo=p["tipo"], pagina_pauta=p["pagina"], respuesta_validada=partes,
                          criterios=criterios, estado_comprobacion=estado)
    return dict(ejecucion=respuestas["evaluacion"], fuente_pauta=pauta["fuente"],
                resumen=dict(Counter(r["estado_comprobacion"] for r in filas.values())), preguntas=filas)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--respuestas", type=Path, required=True)
    parser.add_argument("--pauta", type=Path, default=Path("pauta_evaluacion.json"))
    parser.add_argument("--salida", type=Path)
    args = parser.parse_args()
    salida = args.salida or args.respuestas.with_name("verificacion_respuestas.json")
    if salida.resolve() in (args.respuestas.resolve(), args.pauta.resolve()):
        parser.error("Usa un archivo de salida distinto de las entradas.")
    try:
        datos, pauta = [json.loads(p.read_text(encoding="utf-8-sig")) for p in (args.respuestas, args.pauta)]
        informe = verificar(datos, pauta)
        salida.write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Error: {exc}\n")
    for pid, fila in informe["preguntas"].items():
        print(pid, fila["estado_comprobacion"])
    print(f"Resultado: {salida}")


if __name__ == "__main__":
    main()
