"""Interfaz web local para WhatsApp Send (Flask)."""
from __future__ import annotations

import argparse
import hmac
import secrets
import threading
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, Response, jsonify, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

from enviador import (
    DEMORAS_POR_DEFECTO,
    EXTENSIONES_PERMITIDAS,
    MAX_ARCHIVO_BYTES,
    MAX_FILAS,
    MENSAJE_POR_DEFECTO,
    REGION_POR_DEFECTO,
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
app.config["MAX_CONTENT_LENGTH"] = MAX_ARCHIVO_BYTES
app.json.ensure_ascii = False

APP_TOKEN = secrets.token_urlsafe(32)
HOSTS_PERMITIDOS = {"127.0.0.1", "localhost", "::1"}

gestor = GestorEnvios()


def _error(mensaje: str, estado: int = 400, **extra):
    return jsonify({"error": mensaje, **extra}), estado


def _host_de(valor: str) -> str:
    try:
        return (urlsplit(valor).hostname or "").lower()
    except ValueError:
        return ""


@app.before_request
def _verificar_seguridad():
    """Limita el acceso al equipo local y exige token en la API."""
    host = _host_de(f"//{request.host or ''}")
    if host not in HOSTS_PERMITIDOS:
        return _error("Acceso no permitido: host no válido.", 403)

    origen = request.headers.get("Origin")
    if origen:
        partes = urlsplit(origen)
        if (
            partes.scheme not in ("http", "https")
            or (partes.hostname or "").lower() not in HOSTS_PERMITIDOS
        ):
            return _error("Origen no permitido.", 403)

    sitio = request.headers.get("Sec-Fetch-Site")
    if sitio and sitio not in ("same-origin", "none"):
        return _error("Solicitud entre sitios bloqueada.", 403)

    if request.path.startswith("/api/"):
        token = request.headers.get("X-App-Token", "")
        if not token or not hmac.compare_digest(token, APP_TOKEN):
            return _error(
                "Token de sesión ausente o inválido. Recarga la página.", 403
            )
    return None


@app.errorhandler(RequestEntityTooLarge)
def _archivo_grande(_exc):
    limite_mb = MAX_ARCHIVO_BYTES // (1024 * 1024)
    return _error(f"El archivo supera el límite de {limite_mb} MB.", 413)


@app.errorhandler(404)
def _no_encontrado(_exc):
    if request.path.startswith("/api/"):
        return _error("Recurso no encontrado.", 404)
    return render_template("index.html", app_token=APP_TOKEN), 404


@app.get("/")
def index():
    return render_template("index.html", app_token=APP_TOKEN)


@app.get("/api/inicial")
def inicial():
    return jsonify({
        **gestor.datos_publicos(),
        "mensaje_por_defecto": MENSAJE_POR_DEFECTO,
        "demoras_por_defecto": DEMORAS_POR_DEFECTO,
        "variables": list(VARIABLES),
        "trabajo": gestor.snapshot(),
        "extensiones": sorted(EXTENSIONES_PERMITIDAS),
        "max_filas": MAX_FILAS,
        "max_mb": MAX_ARCHIVO_BYTES // (1024 * 1024),
        "region": REGION_POR_DEFECTO,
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


@app.post("/api/bajas")
def agregar_baja():
    payload = request.get_json(silent=True) or {}
    try:
        datos = gestor.agregar_baja(payload.get("telefono"), payload.get("nombre") or "")
    except (ErrorDatos, ErrorEnvio) as exc:
        return _error(str(exc), 409 if isinstance(exc, ErrorEnvio) else 400)
    return jsonify(datos)


@app.post("/api/bajas/quitar")
def quitar_baja():
    payload = request.get_json(silent=True) or {}
    try:
        datos = gestor.quitar_baja(payload.get("telefono"))
    except (ErrorDatos, ErrorEnvio) as exc:
        return _error(str(exc), 409 if isinstance(exc, ErrorEnvio) else 400)
    return jsonify(datos)


@app.post("/api/reporte")
def exportar_reporte():
    payload = request.get_json(silent=True) or {}
    incluir_telefonos = payload.get("incluir_telefonos") is True
    if not gestor.snapshot()["resultados"]:
        return _error("Todavía no hay resultados para exportar.", 400)
    contenido = gestor.generar_reporte_csv(incluir_telefonos)
    sufijo = "con-telefonos" if incluir_telefonos else "sin-telefonos"
    nombre = f"reporte-whatsapp-{datetime.now():%Y%m%d-%H%M%S}-{sufijo}.csv"
    respuesta = Response(
        contenido.encode("utf-8"),
        mimetype="text/csv; charset=utf-8",
    )
    respuesta.headers["Content-Disposition"] = f'attachment; filename="{nombre}"'
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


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
