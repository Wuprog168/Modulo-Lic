import argparse, hashlib, zipfile, time, json, io
import shutil
from contextlib import nullcontext
from recomponer import recomponer
from almacenamiento import ruta_plantilla, formato_capas
from pathlib import Path
import numpy as np
import fitz
from PIL import Image
H=lambda b:hashlib.sha256(b).hexdigest()
parser = argparse.ArgumentParser(description="Comprueba un respaldo y guarda los PDF restaurados.")
parser.add_argument("respaldo", type=Path)
parser.add_argument("salida", type=Path)
parser.add_argument("--repeticiones", type=int, choices=range(1, 11), default=1)
args = parser.parse_args()
if args.salida.exists():
    parser.error("La carpeta de salida debe ser nueva.")
origen = args.respaldo.resolve()
if origen.is_dir() and args.salida.resolve().is_relative_to(origen):
    parser.error("Guarda la salida fuera de la carpeta del respaldo.")
with (nullcontext(None) if origen.is_dir() else zipfile.ZipFile(origen)) as z:
    b = args.salida.resolve()
    if z is None:
        hashes = {n.relative_to(origen).as_posix(): H(n.read_bytes())
                  for n in origen.rglob("*") if n.is_file()}
    else:
        for archivo in z.infolist():
            if not (b / archivo.filename).resolve().is_relative_to(b):
                parser.error("El respaldo contiene una ruta fuera de la carpeta de destino.")
        hashes = {n.filename: H(z.read(n)) for n in z.infolist() if not n.is_dir()}

    pruebas = []
    for nombre in sorted(hashes):
        ruta = Path(nombre)
        if ruta.name != "formato.json" or ruta.parent.name != "trazos":
            continue
        trabajo = ruta.parent.parent
        if trabajo.parent.name == "datos":
            pruebas.append(trabajo)
    if not pruebas:
        parser.error("El respaldo debe incluir las carpetas de pruebas creadas por el revisor.")
    b.mkdir(parents=True, exist_ok=False)
    firmas = None
    resultados = []
    for repetition in range(args.repeticiones):
        root=b/f'intento_{repetition+1}';root.mkdir()
        start=time.perf_counter()
        if z is None:
            shutil.copytree(origen, root, dirs_exist_ok=True)
        else:
            z.extractall(root)
        assert all(H((root/f).read_bytes())==h for f,h in hashes.items())
        unpack=time.perf_counter()-start
        fingerprints=[]; records=pages=0
        for indice, trabajo in enumerate(pruebas, start=1):
            run = root / trabajo
            folder = run.parent.parent
            name = folder.name
            def load(n):return json.loads((folder/(n+'.json')).read_text(encoding='utf-8-sig'))
            auto,val,ver,ev,follow=map(load,('respuestas','respuestas_validadas','verificacion_respuestas','evaluacion_'+name,'seguimiento'))
            assert auto['evaluacion']==val['evaluacion']==ver['ejecucion']==ev['ejecucion']==name
            assert val['estado']=='confirmada' and len(auto['preguntas'])==len(val['preguntas'])==len(ver['preguntas'])==len(ev['preguntas']) and auto['preguntas'].keys()==val['preguntas'].keys()==ver['preguntas'].keys()==ev['preguntas'].keys()
            assert auto==json.loads((run/'respuestas.json').read_text(encoding='utf-8-sig'))
            assert val==json.loads((run/'respuestas_validadas.json').read_text(encoding='utf-8-sig'))
            assert sum(x['puntaje_propuesto'] for x in ev['secciones'].values())==ev['total_prueba']['puntaje_propuesto']
            fmt=formato_capas(run)
            assert H(ruta_plantilla(run,fmt).read_bytes())==follow['sha256']['plantilla']
            records+=5
            out=root/f'{indice:02}_{name}.pdf';recomponer(run,out)
            with fitz.open(out) as d,fitz.open(ruta_plantilla(run,fmt)) as plantilla:
                assert len(d)==len(plantilla)
                for n,(page,base) in enumerate(zip(d,plantilla),1):
                    original=base.get_pixmap(matrix=fitz.Matrix(fmt['escala'],fmt['escala']),colorspace=fitz.csGRAY,alpha=False)
                    with Image.open(run/'trazos'/f"pagina_{n:02}.{fmt.get('extension', 'png')}") as capa:
                        delta=np.asarray(capa.convert('L'),dtype=np.int16).flatten()
                    expected=np.maximum(np.frombuffer(original.samples,dtype=np.uint8).astype(np.int16)-delta,0).astype(np.uint8).tobytes()
                    image=d.extract_image(page.get_images()[0][0])
                    with Image.open(io.BytesIO(image['image'])) as raster:
                        assert raster.size==(original.width,original.height) and raster.convert('L').tobytes()==expected
                    fingerprints.append(H(expected));pages+=1
        if firmas is None:
            firmas = fingerprints
        else:
            assert firmas == fingerprints, "Las páginas difieren entre restauraciones."
        resultados.append({
            "intento": repetition + 1, "archivos_verificados": len(hashes),
            "registros_verificados": records, "paginas_verificadas": pages,
            "pdf_reconstruidos": len(pruebas),
            "segundos_extraccion_y_hash": round(unpack, 3),
            "segundos_total": round(time.perf_counter() - start, 3),
        })
        print(resultados[-1], flush=True)
    control = "plantilla_sha256" in fmt
    if control:
        # Control en una copia que se restaura al terminar.
        p = ruta_plantilla(run, fmt)
        original = p.read_bytes()
        try:
            p.write_bytes(original + b"\n")
            try:
                recomponer(run, root / "control_negativo.pdf")
            except ValueError as error:
                assert "plantilla no coincide" in str(error)
                assert not (root / "control_negativo.pdf").exists()
            else:
                raise AssertionError("Se aceptó una plantilla alterada.")
        finally:
            p.write_bytes(original)
    informe = b / "informe_restauracion.json"
    informe.write_text(json.dumps({"intentos": resultados, "plantilla_alterada_rechazada": True if control else None},
                                                                                                                        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Informe guardado en {informe}")
