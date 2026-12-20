"""Interfaz web local para WhatsApp Send (Flask)."""
from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

from enviador import (
    DEMORAS_POR_DEFECTO,
    EXTENSIONES_PERMITIDAS,
    MENSAJE_POR_DEFECTO,
    VARIABLES,
    ErrorDatos,
    ErrorEnvio,
    GestorEnvios,
)

BASE_DIR = Path(__file__).resolve().parent

app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static"),
)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
app.json.ensure_ascii = False

gestor = GestorEnvios()


def _error(mensaje: str, estado: int = 400, **extra):
    return jsonify({"error": mensaje, **extra}), estado


@app.errorhandler(RequestEntityTooLarge)
def _archivo_grande(_exc):
    return _error("El archivo supera el límite de 10 MB.", 413)


@app.errorhandler(404)
def _no_encontrado(_exc):
    if request.path.startswith("/api/"):
        return _error("Recurso no encontrado.", 404)
    return render_template("index.html"), 404


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/inicial")
def inicial():
    return jsonify({
        **gestor.datos_publicos(),
        "mensaje_por_defecto": MENSAJE_POR_DEFECTO,
        "demoras_por_defecto": DEMORAS_POR_DEFECTO,
        "variables": list(VARIABLES),
        "trabajo": gestor.snapshot(),
        "extensiones": sorted(EXTENSIONES_PERMITIDAS),
    })


@app.post("/api/contactos/cargar")
def cargar_contactos():
    if gestor.esta_ocupado():
        return _error("No puedes cambiar los contactos con un envío en curso.", 409)
    archivo = request.files.get("archivo")
    if archivo is None or not archivo.filename:
        return _error("Selecciona un archivo de Excel o CSV.")
    try:
        datos = gestor.cargar_archivo(archivo.read(), archivo.filename)
    except (ErrorDatos, ErrorEnvio) as exc:
        return _error(str(exc), 409 if isinstance(exc, ErrorEnvio) else 400)
    return jsonify(datos)


@app.post("/api/contactos/mapear")
def mapear_columnas():
    if gestor.esta_ocupado():
        return _error("No puedes cambiar las columnas con un envío en curso.", 409)
    payload = request.get_json(silent=True) or {}
    try:
        datos = gestor.mapear(payload.get("nombre"), payload.get("telefono"))
    except (ErrorDatos, ErrorEnvio) as exc:
        return _error(str(exc), 409 if isinstance(exc, ErrorEnvio) else 400)
    return jsonify(datos)


@app.post("/api/contactos/restaurar")
def restaurar_contactos():
    if gestor.esta_ocupado():
        return _error("No puedes cambiar los contactos con un envío en curso.", 409)
    try:
        datos = gestor.restaurar()
    except (ErrorDatos, ErrorEnvio) as exc:
        return _error(str(exc), 409 if isinstance(exc, ErrorEnvio) else 400)
    return jsonify(datos)


@app.post("/api/enviar")
def iniciar_envio():
    payload = request.get_json(silent=True) or {}
    try:
        trabajo = gestor.iniciar(
            ids=payload.get("ids"),
            plantilla=payload.get("mensaje"),
            demoras=payload.get("demoras") or {},
            simulacion=bool(payload.get("simulacion", True)),
        )
    except ErrorEnvio as exc:
        return _error(str(exc), 409 if gestor.esta_ocupado() else 400)
    return jsonify(trabajo), 202


@app.get("/api/estado")
def estado():
    return jsonify(gestor.snapshot())


@app.post("/api/pausar")
def pausar():
    return jsonify(gestor.pausar())


@app.post("/api/reanudar")
def reanudar():
    return jsonify(gestor.reanudar())


@app.post("/api/detener")
def detener():
    return jsonify(gestor.detener())


def main() -> None:
    parser = argparse.ArgumentParser(description="Interfaz web de WhatsApp Send")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--puerto", type=int, default=5000)
    parser.add_argument(
        "--sin-navegador",
        action="store_true",
        help="No abrir el navegador automáticamente",
    )
    args = parser.parse_args()
    url = f"http://{args.host}:{args.puerto}"
    print()
    print("  WhatsApp Send · Interfaz web")
    print(f"  Abre {url} en tu navegador")
    print("  Pulsa Ctrl+C en esta terminal para detener el servidor.")
    print()
    if not args.sin_navegador:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    app.run(
        host=args.host,
        port=args.puerto,
        debug=False,
        use_reloader=False,
        threaded=True,
    )


if __name__ == "__main__":
    main()
