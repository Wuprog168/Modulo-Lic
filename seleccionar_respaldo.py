"""Selecciona el respaldo y ejecuta su comprobación."""
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from tkinter import Tk, filedialog, messagebox


def main():
    ventana = Tk()
    ventana.withdraw()
    try:
        if len(sys.argv) > 1:
            origen = sys.argv[1]
        else:
            usar_zip = messagebox.askyesnocancel(
                "Comprobar restauración",
                "¿El respaldo está comprimido?\nSí para elegir un ZIP. No para elegir una carpeta."
            )
            if usar_zip is None:
                return 0
            if usar_zip:
                origen = filedialog.askopenfilename(
                    title="Elige el ZIP del respaldo", filetypes=[("Archivo ZIP", "*.zip")]
                )
            else:
                origen = filedialog.askdirectory(title="Elige la carpeta del respaldo")
    finally:
        ventana.destroy()
    if not origen:
        return 0
    base = Path(__file__).resolve().parent
    marca = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    salida = base / f"Comprobacion_restauracion_{marca}"
    resultado = subprocess.run([
        sys.executable, str(base / "verificar_restauracion.py"),
        origen, str(salida), "--repeticiones", "3",
    ])
    if resultado.returncode == 0 and os.name == "nt":
        os.startfile(salida)
    return resultado.returncode


if __name__ == "__main__":
    sys.exit(main())
