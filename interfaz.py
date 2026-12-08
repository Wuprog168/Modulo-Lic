"""Ventana de inicio del revisor para Windows."""
import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

BASE = Path(__file__).resolve().parent


class Revisor(QMainWindow):
    def __init__(self, pdf=None):
        super().__init__()
        self.pdf = pdf
        self.clave = os.environ.get("GEMINI_API_KEY", "")
        self.proceso = QProcess(self)
        self.proceso.setWorkingDirectory(str(BASE))
        self.proceso.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proceso.readyReadStandardOutput.connect(self.actualizar)
        self.proceso.finished.connect(self.terminar)
        self.proceso.errorOccurred.connect(self.error_proceso)
        self.linea_pendiente = b""
        self.setWindowTitle("Revisor de Circuitos Digitales")
        self.resize(800, 560)
        raiz = QWidget()
        self.setCentralWidget(raiz)
        columna = QVBoxLayout(raiz)
        columna.setContentsMargins(28, 24, 28, 24)
        columna.setSpacing(14)
        titulo = QLabel("Revisor de Circuitos Digitales")
        titulo.setStyleSheet("font-size: 26px; font-weight: 700; color: #172e49;")
        columna.addWidget(titulo)
        insumos = QFormLayout()
        for etiqueta, archivo in (("Plantilla", "prueba_1A.pdf"), ("Pauta", "pauta_evaluacion.json")):
            ruta = BASE / archivo
            insumos.addRow(etiqueta, QLabel(archivo if ruta.is_file() else f"Falta {archivo}"))
        self.seleccion = QLabel()
        self.seleccion.setWordWrap(True)
        insumos.addRow("Prueba", self.seleccion)
        columna.addLayout(insumos)
        fila = QHBoxLayout()
        self.elegir = QPushButton("Elegir PDF")
        self.elegir.clicked.connect(self.elegir_pdf)
        self.iniciar = QPushButton("Procesar prueba")
        self.iniciar.setStyleSheet("QPushButton:enabled { background: #175091; color: white; font-weight: 600; }")
        self.iniciar.clicked.connect(self.procesar)
        self.gemini = QPushButton("Clave de Gemini")
        self.gemini.clicked.connect(self.cambiar_clave)
        self.resultados = QPushButton("Abrir resultados")
        self.resultados.clicked.connect(self.abrir_resultados)
        for boton in (self.elegir, self.iniciar, self.gemini, self.resultados):
            boton.setMinimumHeight(36)
            fila.addWidget(boton)
        columna.addLayout(fila)
        self.estado = QLabel("Selecciona un PDF respondido.")
        self.estado.setWordWrap(True)
        columna.addWidget(self.estado)
        self.progreso = QProgressBar()
        self.progreso.setTextVisible(False)
        columna.addWidget(self.progreso)
        self.registro = QPlainTextEdit()
        self.registro.setReadOnly(True)
        self.registro.setPlaceholderText("Aquí aparecerán los pasos y mensajes del procesamiento.")
        self.registro.setAccessibleName("Registro de la ejecución")
        columna.addWidget(self.registro, 1)
        self.actualizar_botones(False)

    def actualizar_botones(self, ocupado):
        self.seleccion.setText(self.pdf.name if self.pdf else "Sin seleccionar")
        self.elegir.setEnabled(not ocupado)
        self.gemini.setEnabled(not ocupado)
        self.iniciar.setEnabled(bool(self.pdf) and not ocupado)
        self.resultados.setEnabled(bool(self.pdf) and self.carpeta().is_dir())
        self.progreso.setRange(0, 0 if ocupado else 1)
        if not ocupado:
            self.progreso.setValue(0)

    def carpeta(self):
        return BASE / "Resultados" / self.pdf.stem

    def elegir_pdf(self):
        ruta, _ = QFileDialog.getOpenFileName(self, "Seleccionar prueba", str(BASE), "PDF (*.pdf)")
        if ruta:
            self.pdf = Path(ruta)
            self.estado.setText("Prueba seleccionada. Pulsa Procesar prueba.")
            self.actualizar_botones(False)

    def cambiar_clave(self):
        clave, aceptar = QInputDialog.getText(self, "Gemini", "Clave para esta sesión",
                                             QLineEdit.EchoMode.Password)
        if aceptar:
            self.clave = clave.strip()
            self.estado.setText("Clave de Gemini configurada." if self.clave else "Gemini sin clave.")

    def procesar(self):
        for archivo in (BASE / "prueba_1A.pdf", BASE / "pauta_evaluacion.json", self.pdf):
            if not archivo.is_file():
                QMessageBox.warning(self, "Archivo requerido", f"No se encuentra {archivo.name}.")
                return
        if not self.clave and self.evaluacion_pendiente():
            self.cambiar_clave()
        entorno = QProcessEnvironment.systemEnvironment()
        entorno.insert("GEMINI_API_KEY", self.clave)
        entorno.insert("PYTHONIOENCODING", "utf-8")
        entorno.insert("REVISOR_INTERFAZ", "1")
        self.proceso.setProcessEnvironment(entorno)
        self.proceso.setStandardInputFile(QProcess.nullDevice())
        self.registro.clear()
        self.linea_pendiente = b""
        self.estado.setText("Iniciando procesamiento…")
        self.actualizar_botones(True)
        self.proceso.start(sys.executable, ["-u", str(BASE / "revisar.py"), str(self.pdf)])

    def actualizar(self):
        buffer = self.linea_pendiente + bytes(self.proceso.readAllStandardOutput())
        *lineas, self.linea_pendiente = buffer.split(b"\n")
        for linea in lineas:
            mensaje = linea.decode("utf-8", errors="replace").rstrip()
            if mensaje.startswith("Etapa: "):
                self.estado.setText(mensaje.removeprefix("Etapa: "))
            self.registro.appendPlainText(mensaje)

    def evaluacion_pendiente(self):
        archivo = self.carpeta() / f"evaluacion_{self.pdf.stem}.json"
        try:
            datos = json.loads(archivo.read_text(encoding="utf-8-sig"))
            return datos["total_prueba"]["puntaje_propuesto"] is None
        except (OSError, ValueError, KeyError, TypeError):
            return True

    def terminar(self, codigo, salida):
        self.actualizar()
        if self.linea_pendiente:
            self.registro.appendPlainText(self.linea_pendiente.decode("utf-8", errors="replace"))
        if codigo or salida != QProcess.ExitStatus.NormalExit:
            mensaje = "La ejecución se detuvo. Revisa el último mensaje del registro."
        elif (self.carpeta() / f"evaluacion_{self.pdf.stem}.txt").is_file():
            mensaje = (
                "Hay criterios sin puntaje. Consulta el resumen en Abrir resultados."
                if self.evaluacion_pendiente() else "Evaluación lista. Pulsa Abrir resultados."
            )
        elif (self.carpeta() / "verificacion_respuestas.json").is_file():
            mensaje = "Verificación guardada. Configura Gemini y vuelve a procesar para obtener puntajes."
        else:
            mensaje = "Revisión pausada. Pulsa Procesar prueba para retomarla."
        self.estado.setText(mensaje)
        self.actualizar_botones(False)

    def error_proceso(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.estado.setText(self.proceso.errorString())
            self.actualizar_botones(False)

    def abrir_resultados(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.carpeta())))

    def closeEvent(self, evento):
        if self.proceso.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.information(self, "Prueba en curso", "Cierra o confirma la revisión y espera a que termine el procesamiento.")
            evento.ignore()
        else:
            evento.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    ventana = Revisor(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None)
    ventana.show()
    sys.exit(app.exec())
