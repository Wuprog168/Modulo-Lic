import argparse
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

import fitz
import numpy as np
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QHBoxLayout, QLabel, QMainWindow,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
    QSplitter, QVBoxLayout, QWidget,
)


def escribir_json(ruta, datos):
    temporal = ruta.with_suffix(".revision.tmp")
    temporal.write_text(
        json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(temporal, ruta)


class Ventana(QMainWindow):
    def __init__(self, carpeta):
        super().__init__()
        self.carpeta = carpeta
        self.archivo = carpeta / "respuestas.json"
        self.datos = json.loads(self.archivo.read_text(encoding="utf-8-sig"))
        preguntas = self.datos["preguntas"]
        if len(preguntas) != 17 or self.datos["estado"] == "leyendo":
            raise ValueError("La ejecución aún no tiene las 17 lecturas completas.")

        self.orden = [
            (pid, nombre)
            for pid, pregunta in preguntas.items()
            for nombre in pregunta["partes"]
        ]
        self.indice = next(
            (i for i in range(len(self.orden))
             if self.parte(i)["decision_docente"] == "pendiente"),
            len(self.orden) - 1,
        )
        self.zoom = 1.0
        self.setWindowTitle("Revisión docente")
        self.resize(1220, 800)

        raiz = QWidget()
        self.setCentralWidget(raiz)
        principal = QVBoxLayout(raiz)
        principal.setContentsMargins(22, 16, 22, 16)
        self.titulo = QLabel()
        self.titulo.setStyleSheet("font-size: 22px; font-weight: 600;")
        principal.addWidget(self.titulo)
        self.progreso = QProgressBar()
        self.progreso.setRange(0, len(self.orden))
        principal.addWidget(self.progreso)

        paneles = QSplitter(Qt.Orientation.Horizontal)
        principal.addWidget(paneles, 1)

        izquierda = QWidget()
        evidencia = QVBoxLayout(izquierda)
        barra = QHBoxLayout()
        self.reconstruccion = QCheckBox("Ver reconstrucción desde los trazos")
        self.reconstruccion.toggled.connect(self.mostrar_imagen)
        barra.addWidget(self.reconstruccion)
        barra.addStretch()
        for etiqueta, factor in [("−", 0.8), ("+", 1.25)]:
            boton = QPushButton(etiqueta)
            boton.setFixedWidth(36)
            boton.clicked.connect(lambda _, f=factor: self.cambiar_zoom(f))
            barra.addWidget(boton)
        evidencia.addLayout(barra)

        self.imagen = QLabel()
        scroll = QScrollArea()
        scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        scroll.setWidget(self.imagen)
        evidencia.addWidget(scroll)
        paneles.addWidget(izquierda)

        derecha = QWidget()
        editor = QVBoxLayout(derecha)
        editor.addWidget(QLabel("Lectura automática"))
        self.original = QPlainTextEdit()
        self.original.setReadOnly(True)
        editor.addWidget(self.original)
        editor.addWidget(QLabel("Respuesta validada por el docente"))
        self.editado = QPlainTextEdit()
        editor.addWidget(self.editado)
        self.estado = QLabel()
        editor.addWidget(self.estado)

        for etiqueta, decision in [
            ("Aceptar y seguir", "aceptada"),
            ("Corregir y seguir", "corregida"),
            ("Ilegible", "ilegible"),
            ("Sin respuesta", "sin_respuesta"),
        ]:
            boton = QPushButton(etiqueta)
            boton.setMinimumHeight(36)
            if decision == "aceptada":
                boton.setStyleSheet(
                    "background:#17624e;color:white;font-weight:600;"
                )
            boton.clicked.connect(lambda _, d=decision: self.decidir(d))
            editor.addWidget(boton)
        paneles.addWidget(derecha)
        paneles.setSizes([750, 430])

        pie = QHBoxLayout()
        principal.addLayout(pie)
        for etiqueta, accion in [
            ("← Anterior", lambda: self.navegar(-1)),
            ("Siguiente →", lambda: self.navegar(1)),
            ("Reiniciar revisión", self.reiniciar),
        ]:
            boton = QPushButton(etiqueta)
            boton.clicked.connect(accion)
            pie.addWidget(boton)
        pie.addStretch()
        self.finalizar = QPushButton("Confirmar y exportar JSON")
        self.finalizar.clicked.connect(self.exportar)
        pie.addWidget(self.finalizar)
        self.mostrar()

    def parte(self, indice):
        pid, nombre = self.orden[indice]
        return self.datos["preguntas"][pid]["partes"][nombre]

    def mostrar(self):
        pid, nombre = self.orden[self.indice]
        actual = self.parte(self.indice)
        self.titulo.setText(f"{pid}   /   {nombre.replace('_', ' ')}")
        original = actual.get("lectura_automatica") or ""
        self.original.setPlainText(original or "Sin lectura automática")
        valor = actual.get("respuesta_validada")
        if actual["decision_docente"] == "pendiente":
            valor = original
        self.editado.setPlainText(valor or "")
        self.editado.document().setModified(False)
        self.estado.setText(f"Decisión guardada: {actual['decision_docente']}")
        listas = sum(
            self.parte(i)["decision_docente"] != "pendiente"
            for i in range(len(self.orden))
        )
        self.progreso.setValue(listas)
        self.progreso.setFormat(f"{listas} de {len(self.orden)} partes revisadas")
        self.finalizar.setEnabled(listas == len(self.orden))
        self.mostrar_imagen()

    def mostrar_imagen(self):
        pid, _ = self.orden[self.indice]
        pregunta = self.datos["preguntas"][pid]
        recorte = self.carpeta / "temporales" / f"{pid}.png"
        if recorte.is_file() and not self.reconstruccion.isChecked():
            with Image.open(recorte) as fuente:
                vista = fuente.convert("L")
        else:
            numero = pregunta["pagina"]
            trazos = self.carpeta / "trazos"
            formato = json.loads((trazos / "formato.json").read_text())
            escala = formato["escala"]
            with fitz.open(self.carpeta / "plantilla.pdf") as pdf:
                pix = pdf[numero - 1].get_pixmap(
                    matrix=fitz.Matrix(escala, escala),
                    colorspace=fitz.csGRAY, alpha=False,
                )
            base = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
            with Image.open(trazos / f"pagina_{numero:02}.png") as capa:
                tinta = np.asarray(capa, dtype=np.int16)
            pagina = Image.fromarray(
                np.clip(base.astype(np.int16) - tinta, 0, 255).astype(np.uint8)
            )
            x0, y0, x1, y1 = pregunta["caja"]
            vista = pagina.crop((round(x0 * pagina.width), round(y0 * pagina.height),
                                 round(x1 * pagina.width), round(y1 * pagina.height)))

        gris = vista.convert("L")
        imagen = QImage(gris.tobytes(), gris.width, gris.height, gris.width,
                        QImage.Format.Format_Grayscale8).copy()
        ancho = max(1, round(min(680, gris.width) * self.zoom))
        pixmap = QPixmap.fromImage(imagen).scaledToWidth(
            ancho, Qt.TransformationMode.SmoothTransformation
        )
        self.imagen.setPixmap(pixmap)
        self.imagen.resize(pixmap.size())

    def cambiar_zoom(self, factor):
        self.zoom = max(0.4, min(4, self.zoom * factor))
        self.mostrar_imagen()

    def descartar_edicion(self):
        if not self.editado.document().isModified():
            return True
        return QMessageBox.question(
            self, "Edición pendiente",
            "¿Descartar el texto que editaste sin guardar?",
        ) == QMessageBox.StandardButton.Yes

    def navegar(self, paso):
        destino = self.indice + paso
        if 0 <= destino < len(self.orden) and self.descartar_edicion():
            self.indice = destino
            self.mostrar()

    def decidir(self, decision):
        parte = self.parte(self.indice)
        original = (parte.get("lectura_automatica") or "").strip()
        editado = self.editado.toPlainText().strip()

        if decision == "aceptada" and (not original or editado != original):
            QMessageBox.information(
                self, "Aceptar lectura",
                "Para aceptar debe haber una lectura original sin editar. "
                "Si cambiaste el texto, pulsa «Corregir y seguir».",
            )
            return
        if decision == "corregida" and not editado:
            QMessageBox.information(self, "Corrección", "Escribe la respuesta corregida.")
            return

        parte["decision_docente"] = decision
        parte["respuesta_validada"] = (
            original if decision == "aceptada"
            else editado if decision == "corregida" else None
        )
        self.datos["estado"] = "pendiente_revision"
        escribir_json(self.archivo, self.datos)

        # Empieza la búsqueda desde la posición actual. Solo vuelve al
        # principio si allí quedó alguna parte pendiente.
        for distancia in range(1, len(self.orden) + 1):
            siguiente = (self.indice + distancia) % len(self.orden)
            if self.parte(siguiente)["decision_docente"] == "pendiente":
                self.indice = siguiente
                break
        self.mostrar()

    def reiniciar(self):
        confirmado = QMessageBox.question(
            self, "Reiniciar revisión",
            "¿Volver a dejar todas las decisiones pendientes? "
            "Se guardará una copia del JSON actual y se conservarán las lecturas de Qwen.",
        )
        if confirmado != QMessageBox.StandardButton.Yes:
            return
        marca = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        copia = self.carpeta / f"revision_anterior_{marca}.json"
        shutil.copy2(self.archivo, copia)
        for i in range(len(self.orden)):
            self.parte(i)["decision_docente"] = "pendiente"
            self.parte(i)["respuesta_validada"] = None
        self.datos["estado"] = "pendiente_revision"
        escribir_json(self.archivo, self.datos)
        self.indice = 0
        self.mostrar()

    def exportar(self):
        if self.editado.document().isModified():
            QMessageBox.information(self, "Edición pendiente",
                                    "Guarda la edición antes de exportar.")
            return
        destino, _ = QFileDialog.getSaveFileName(
            self, "Exportar revisión",
            str(self.carpeta / "respuestas_validadas.json"), "JSON (*.json)",
        )
        if not destino:
            return
        datos = dict(self.datos, estado="confirmada")
        escribir_json(Path(destino), datos)
        escribir_json(self.archivo, datos)
        self.datos = datos
        QMessageBox.information(self, "Revisión confirmada", f"JSON guardado en:\n{destino}")

    def closeEvent(self, evento):
        if self.descartar_edicion():
            evento.accept()
        else:
            evento.ignore()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ejecucion", required=True, type=Path)
    carpeta = parser.parse_args().ejecucion.resolve()
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    try:
        ventana = Ventana(carpeta)
    except (OSError, ValueError, KeyError) as error:
        QMessageBox.critical(None, "No se pudo abrir la evaluación", str(error))
        sys.exit(1)
    ventana.show()
    sys.exit(app.exec())

    