"""Lógica de negocio del enviador de WhatsApp.

Incluye la carga y normalización de contactos, la personalización de mensajes
y el gestor de envíos en segundo plano que consume la interfaz web.
"""
from __future__ import annotations

import csv
import io
import json
import re
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

import pandas as pd
import phonenumbers
from phonenumbers import NumberParseException, PhoneNumberFormat

from navegador import (
    EnvioCancelado,
    EnvioFallido,
    MotorFatal,
    MotorWhatsAppWeb,
    NumeroInvalido,
    motor_disponible,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "Data"
ARCHIVO_POR_DEFECTO = DATA_DIR / "principal.xlsx"
ARCHIVO_EJEMPLO = DATA_DIR / "ejemplo.xlsx"
ARCHIVO_BAJAS = DATA_DIR / "bajas.json"
PERFIL_NAVEGADOR = BASE_DIR / ".perfil_navegador"

VARIABLES = ("nombre", "primer_nombre", "telefono")
EXTENSIONES_PERMITIDAS = {".xlsx", ".xlsm", ".csv"}
REGION_POR_DEFECTO = "CO"
MAX_FILAS = 5000
MAX_ARCHIVO_BYTES = 10 * 1024 * 1024

MENSAJE_POR_DEFECTO = (
    "¡Gracias por haber participado de Avivando el fuego de la participación juvenil! 🔥\n"
    "Desde la Defensoría del Pueblo, te dejamos el formulario de asistencia para que lo llenes rapidito 👇\n"
    "https://forms.office.com/Pages/ResponsePage.aspx?id=B1k10X_gGEmQ0nOEp8HB6g3useJPMqtAhcC-DYIdiGVUOEhOOURIQkhET0FYRlJaUDJBVTgwV1RWTS4u\n"
    "Nos ayudas un montón completándolo 💯\n"
    "¡Nos vemos! 🚀\n"
    "PD: Si ya respondiste, omite el mensaje."
)

DEMORAS_POR_DEFECTO = {"carga": 10.0, "envio": 5.0, "cierre": 5.0, "entre": 1.0}
MAX_DEMORA = 120.0
MAX_MENSAJE = 5000


class ErrorDatos(ValueError):
    """Error al leer, mapear o validar la base de contactos."""


class ErrorEnvio(ValueError):
    """Error al validar o iniciar un envío."""


# --------------------------------------------------------------------------
# Utilidades de datos
# --------------------------------------------------------------------------

def _sin_acentos(texto: Any) -> str:
    normalizado = unicodedata.normalize("NFKD", str(texto))
    return normalizado.encode("ascii", "ignore").decode("ascii").lower().strip()


def ahora_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def hora_corta() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _digitos_telefono(valor: Any) -> str:
    """Devuelve solo los dígitos del teléfono (admite números de Excel)."""
    if valor is None:
        return ""
    try:
        if pd.isna(valor):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(valor, float):
        if valor != valor:
            return ""
        if valor.is_integer():
            valor = int(valor)
    texto = str(valor).strip()
    if texto.endswith(".0") and texto[:-2].isdigit():
        texto = texto[:-2]
    return re.sub(r"\D", "", texto)


def analizar_telefono(
    valor: Any, region: str = REGION_POR_DEFECTO
) -> dict[str, Any]:
    """Valida y normaliza un teléfono a formato internacional (sin el +).

    Acepta números nacionales (usando ``region`` como país por defecto) o
    internacionales con prefijo ``+`` / código de país.
    """
    original = "" if valor is None else str(valor).strip()
    digitos = _digitos_telefono(valor)
    resultado: dict[str, Any] = {
        "telefono": digitos,
        "valido": False,
        "motivo": "",
        "pais": "",
    }
    if not digitos:
        resultado["motivo"] = "Sin teléfono"
        return resultado
    if len(digitos) < 8 or len(digitos) > 15:
        resultado["motivo"] = f"Teléfono inválido ({len(digitos)} dígitos)"
        return resultado

    candidatos: list[tuple[str, str | None]] = []
    if original.startswith("+"):
        candidatos.append((f"+{digitos}", None))
    else:
        if len(digitos) >= 11:
            candidatos.append((f"+{digitos}", None))
        candidatos.append((digitos, region))

    numero = None
    for texto, reg in candidatos:
        try:
            analizado = phonenumbers.parse(texto, reg)
        except NumberParseException:
            continue
        if phonenumbers.is_valid_number(analizado):
            numero = analizado
            break

    if numero is None:
        resultado["motivo"] = "Teléfono inválido o incompleto"
        return resultado

    e164 = phonenumbers.format_number(numero, PhoneNumberFormat.E164)
    resultado["telefono"] = e164.lstrip("+")
    resultado["valido"] = True
    resultado["pais"] = phonenumbers.region_code_for_number(numero) or ""
    return resultado


def normalizar_telefono(valor: Any) -> str:
    """Devuelve el teléfono normalizado a formato internacional sin '+'."""
    return analizar_telefono(valor)["telefono"]


def telefono_es_valido(digitos: str) -> bool:
    return analizar_telefono(digitos)["valido"]


def personalizar_mensaje(plantilla: str, contacto: dict[str, Any]) -> str:
    """Reemplaza {nombre}, {primer_nombre} y {telefono} sin fallar con llaves extra."""
    nombre = (contacto.get("nombre") or "").strip() or "amig@"
    valores = {
        "nombre": nombre,
        "primer_nombre": nombre.split()[0],
        "telefono": str(contacto.get("telefono") or ""),
    }

    def reemplazo(coincidencia: re.Match[str]) -> str:
        clave = coincidencia.group(1).lower()
        return valores.get(clave, coincidencia.group(0))

    return re.sub(r"\{([a-zA-Z_]+)\}", reemplazo, str(plantilla))


def construir_url(telefono: str, mensaje: str) -> str:
    return (
        "https://web.whatsapp.com/send?phone="
        f"{telefono}&text={quote(mensaje, safe='')}"
    )


def leer_dataframe(datos: bytes, nombre_archivo: str) -> pd.DataFrame:
    extension = Path(nombre_archivo).suffix.lower()
    if extension not in EXTENSIONES_PERMITIDAS:
        raise ErrorDatos(
            "Formato no soportado. Usa un archivo .xlsx, .xlsm o .csv."
        )
    if len(datos) > MAX_ARCHIVO_BYTES:
        raise ErrorDatos(
            f"El archivo supera el límite de {MAX_ARCHIVO_BYTES // (1024 * 1024)} MB."
        )
    try:
        if extension == ".csv":
            df = None
            ultimo_error: Exception | None = None
            for codificacion in ("utf-8-sig", "latin-1"):
                try:
                    df = pd.read_csv(
                        io.BytesIO(datos),
                        encoding=codificacion,
                        sep=None,
                        engine="python",
                        nrows=MAX_FILAS + 1,
                    )
                    break
                except UnicodeDecodeError as exc:
                    ultimo_error = exc
            if df is None:
                raise ErrorDatos(f"No se pudo leer el CSV: {ultimo_error}")
        else:
            df = pd.read_excel(
                io.BytesIO(datos),
                nrows=MAX_FILAS + 1,
            )
    except ErrorDatos:
        raise
    except Exception as exc:
        raise ErrorDatos(f"No se pudo leer el archivo: {exc}") from exc

    df = df.dropna(how="all").dropna(axis=1, how="all")
    if len(df) > MAX_FILAS:
        raise ErrorDatos(
            f"El archivo tiene más de {MAX_FILAS} filas. "
            "Divide la base en archivos más pequeños."
        )
    if df.empty or len(df.columns) == 0:
        raise ErrorDatos("El archivo no contiene datos.")
    df.columns = [str(columna).strip() for columna in df.columns]
    df = df.reset_index(drop=True)
    return df


def _buscar_columna(columnas: list[str], palabras: list[str]) -> str | None:
    normalizadas = [(columna, _sin_acentos(columna)) for columna in columnas]
    for palabra in palabras:
        for original, normalizada in normalizadas:
            if normalizada == palabra:
                return original
    for palabra in palabras:
        for original, normalizada in normalizadas:
            if palabra in normalizada:
                return original
    return None


def detectar_columnas(df: pd.DataFrame) -> tuple[str, str]:
    columnas = list(df.columns)
    nombre = _buscar_columna(
        columnas,
        ["nombres", "nombre", "name", "contacto", "cliente", "participante",
         "persona", "alumno", "estudiante"],
    )
    telefono = _buscar_columna(
        columnas,
        ["telefono", "celular", "whatsapp", "numero", "phone", "tel", "movil"],
    )
    restantes = [c for c in columnas if c != telefono]
    if nombre is None and len(columnas) == 2:
        nombre = restantes[0] if restantes else None
    if telefono is None:
        candidatos = [c for c in columnas if c != nombre]
        if len(columnas) == 2 and candidatos:
            telefono = candidatos[0]
    if nombre is None or telefono is None:
        raise ErrorDatos(
            "No se detectaron las columnas de nombre y teléfono. "
            "Selecciónalas manualmente en la sección Contactos."
        )
    return nombre, telefono


def construir_contactos(
    df: pd.DataFrame,
    col_nombre: str,
    col_telefono: str,
    bajas: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if col_nombre not in df.columns or col_telefono not in df.columns:
        raise ErrorDatos("Las columnas seleccionadas no existen en el archivo.")
    if col_nombre == col_telefono:
        raise ErrorDatos("Las columnas de nombre y teléfono deben ser diferentes.")

    bajas = bajas or {}
    vistos: dict[str, str] = {}
    contactos: list[dict[str, Any]] = []
    for indice, fila in df.iterrows():
        valor_nombre = fila[col_nombre]
        nombre = "" if pd.isna(valor_nombre) else str(valor_nombre).strip()
        nombre = re.sub(r"\s+", " ", nombre)
        analisis = analizar_telefono(fila[col_telefono])
        telefono = analisis["telefono"]
        en_baja = bool(telefono and telefono in bajas)
        motivos: list[str] = []
        if en_baja:
            motivos.append("En baja (no contactar)")
        else:
            if not nombre:
                motivos.append("Sin nombre")
            if not analisis["valido"]:
                motivos.append(analisis["motivo"] or "Teléfono inválido")
            elif telefono in vistos:
                motivos.append(f"Teléfono duplicado de {vistos[telefono]}")
            if analisis["valido"] and telefono and nombre:
                vistos.setdefault(telefono, nombre)
        contactos.append({
            "id": int(indice),
            "nombre": nombre,
            "telefono": telefono,
            "valido": not motivos,
            "motivo": ". ".join(motivos),
            "en_baja": en_baja,
            "pais": analisis["pais"],
        })
    return contactos


# --------------------------------------------------------------------------
# Gestor de envíos
# --------------------------------------------------------------------------

class GestorEnvios:
    """Mantiene la base cargada y controla el hilo de envío."""

    def __init__(
        self,
        archivo_inicial: Path | None = None,
        motor_fabrica: Callable[[], Any] | None = None,
    ):
        self._lock = threading.RLock()
        self._archivo_inicial = Path(archivo_inicial or ARCHIVO_POR_DEFECTO)
        self._motor_fabrica = motor_fabrica
        self._df_crudo: pd.DataFrame | None = None
        self._columnas: list[str] = []
        self._mapeo: dict[str, str | None] = {"nombre": None, "telefono": None}
        self._contactos: list[dict[str, Any]] = []
        self._bajas: dict[str, dict[str, str]] = self._cargar_bajas()
        self._nombre_archivo = ""
        self._error_carga = ""
        self._hilo: threading.Thread | None = None
        self._detener = threading.Event()
        self._reanudar = threading.Event()
        self._reanudar.set()
        self._reiniciar_trabajo()
        try:
            self.restaurar()
        except ErrorDatos as exc:
            with self._lock:
                self._error_carga = str(exc)

    # -- estado del trabajo -------------------------------------------------

    def _reiniciar_trabajo(self) -> None:
        with self._lock:
            self._estado = "inactivo"
            self._modo: str | None = None
            self._total = 0
            self._procesados = 0
            self._contacto_actual: dict[str, Any] | None = None
            self._iniciado_en: str | None = None
            self._finalizado_en: str | None = None
            self._resultados: list[dict[str, Any]] = []
            self._logs: list[dict[str, str]] = []
            self._error = ""

    def _log(self, nivel: str, mensaje: str) -> None:
        with self._lock:
            self._logs.append({"hora": hora_corta(), "nivel": nivel, "mensaje": mensaje})
            if len(self._logs) > 400:
                del self._logs[:100]

    def _registrar_resultado(
        self, contacto: dict[str, Any], estado: str, detalle: str
    ) -> None:
        with self._lock:
            self._resultados.append({
                "id": contacto["id"],
                "nombre": contacto["nombre"],
                "telefono": contacto["telefono"],
                "estado": estado,
                "detalle": detalle,
                "hora": hora_corta(),
            })
            self._procesados += 1
        if estado == "error":
            self._log("error", f"No se pudo enviar a {contacto['nombre']}: {detalle}")

    def esta_ocupado(self) -> bool:
        with self._lock:
            return self._estado in ("ejecutando", "pausado")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            resumen = {"enviados": 0, "simulados": 0, "errores": 0}
            for resultado in self._resultados:
                if resultado["estado"] == "enviado":
                    resumen["enviados"] += 1
                elif resultado["estado"] == "simulado":
                    resumen["simulados"] += 1
                elif resultado["estado"] == "error":
                    resumen["errores"] += 1
            return {
                "estado": self._estado,
                "modo": self._modo,
                "total": self._total,
                "procesados": self._procesados,
                "contacto_actual": (
                    dict(self._contacto_actual) if self._contacto_actual else None
                ),
                "iniciado_en": self._iniciado_en,
                "finalizado_en": self._finalizado_en,
                "deteniendo": self._detener.is_set(),
                "error": self._error,
                "resultados": [dict(r) for r in self._resultados],
                "logs": [dict(l) for l in self._logs[-150:]],
                "resumen": resumen,
            }

    # -- carga de contactos -------------------------------------------------

    def datos_publicos(self) -> dict[str, Any]:
        with self._lock:
            return {
                "archivo": self._nombre_archivo,
                "columnas": list(self._columnas),
                "mapeo": dict(self._mapeo),
                "contactos": [dict(c) for c in self._contactos],
                "total": len(self._contactos),
                "error_carga": self._error_carga,
                "bajas": self._lista_bajas(),
            }

    @staticmethod
    def _cargar_bajas() -> dict[str, dict[str, str]]:
        try:
            contenido = json.loads(ARCHIVO_BAJAS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(contenido, list):
            return {}
        bajas: dict[str, dict[str, str]] = {}
        for elemento in contenido:
            if not isinstance(elemento, dict):
                continue
            analisis = analizar_telefono(elemento.get("telefono"))
            if not analisis["valido"]:
                continue
            telefono = analisis["telefono"]
            bajas[telefono] = {
                "telefono": telefono,
                "nombre": str(elemento.get("nombre") or "").strip()[:120],
                "fecha": str(elemento.get("fecha") or ""),
            }
        return bajas

    def _lista_bajas(self) -> list[dict[str, str]]:
        return [
            dict(item)
            for item in sorted(
                self._bajas.values(),
                key=lambda valor: (valor.get("nombre", "").lower(), valor["telefono"]),
            )
        ]

    def _guardar_bajas(self) -> None:
        with self._lock:
            contenido = json.dumps(self._lista_bajas(), ensure_ascii=False, indent=2)
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            temporal = ARCHIVO_BAJAS.with_suffix(ARCHIVO_BAJAS.suffix + ".tmp")
            temporal.write_text(contenido, encoding="utf-8")
            temporal.replace(ARCHIVO_BAJAS)
        except OSError as exc:
            raise ErrorDatos(f"No se pudo guardar la lista de bajas: {exc}") from exc

    def _recalcular_contactos(self) -> None:
        with self._lock:
            if self._df_crudo is None:
                return
            col_nombre = self._mapeo.get("nombre")
            col_telefono = self._mapeo.get("telefono")
            if not col_nombre or not col_telefono:
                return
            self._contactos = construir_contactos(
                self._df_crudo, col_nombre, col_telefono, self._bajas
            )

    def agregar_baja(self, telefono: Any, nombre: Any = "") -> dict[str, Any]:
        if self.esta_ocupado():
            raise ErrorEnvio("No puedes cambiar las bajas con un envío en curso.")
        analisis = analizar_telefono(telefono)
        if not analisis["valido"]:
            raise ErrorDatos("El teléfono no es válido para registrar la baja.")
        numero = analisis["telefono"]
        with self._lock:
            self._bajas[numero] = {
                "telefono": numero,
                "nombre": str(nombre or "").strip()[:120],
                "fecha": ahora_iso(),
            }
        self._guardar_bajas()
        self._recalcular_contactos()
        return self.datos_publicos()

    def quitar_baja(self, telefono: Any) -> dict[str, Any]:
        if self.esta_ocupado():
            raise ErrorEnvio("No puedes cambiar las bajas con un envío en curso.")
        analisis = analizar_telefono(telefono)
        if not analisis["valido"]:
            raise ErrorDatos("El teléfono no es válido.")
        numero = analisis["telefono"]
        with self._lock:
            existia = self._bajas.pop(numero, None) is not None
        if existia:
            self._guardar_bajas()
            self._recalcular_contactos()
        return self.datos_publicos()

    def generar_reporte_csv(self, incluir_telefonos: bool = False) -> str:
        """Genera un CSV con los resultados; por defecto omite los teléfonos."""
        with self._lock:
            resultados = [dict(r) for r in self._resultados]
            cabecera = ["Hora", "Nombre", "Estado", "Detalle"]
            if incluir_telefonos:
                cabecera.insert(2, "Telefono")
            salida = io.StringIO()
            salida.write("\ufeff")
            escritor = csv.writer(salida, delimiter=";", lineterminator="\r\n")
            escritor.writerow(cabecera)
            for resultado in resultados:
                fila = [resultado.get("hora", ""), resultado.get("nombre", "")]
                detalle = str(resultado.get("detalle", ""))
                if incluir_telefonos:
                    fila.append(f"+{resultado.get('telefono', '')}")
                else:
                    detalle = re.sub(
                        r"\+?\d[\d\s().-]{6,}\d", "[teléfono]", detalle
                    )
                fila.extend([resultado.get("estado", ""), detalle])
                escritor.writerow(fila)
        return salida.getvalue()

    def _aplicar_dataframe(
        self,
        df: pd.DataFrame,
        nombre_archivo: str,
        mapeo_forzado: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        columnas = list(df.columns)
        if mapeo_forzado:
            col_nombre = mapeo_forzado.get("nombre")
            col_telefono = mapeo_forzado.get("telefono")
        else:
            col_nombre, col_telefono = detectar_columnas(df)
        with self._lock:
            contactos = construir_contactos(
                df, col_nombre, col_telefono, self._bajas
            )
            self._df_crudo = df
            self._columnas = columnas
            self._mapeo = {"nombre": col_nombre, "telefono": col_telefono}
            self._contactos = contactos
            self._nombre_archivo = nombre_archivo
            self._error_carga = ""
            return self.datos_publicos()

    def cargar_archivo(self, datos: bytes, nombre_archivo: str) -> dict[str, Any]:
        if self.esta_ocupado():
            raise ErrorEnvio("No puedes cambiar los contactos con un envío en curso.")
        nombre_limpio = str(nombre_archivo or "").replace("\\", "/").split("/")[-1]
        df = leer_dataframe(datos, nombre_limpio)
        return self._aplicar_dataframe(df, nombre_limpio)

    def restaurar(self) -> dict[str, Any]:
        if self.esta_ocupado():
            raise ErrorEnvio("No puedes cambiar los contactos con un envío en curso.")
        ruta = self._archivo_inicial
        if not ruta.exists() and ARCHIVO_EJEMPLO.exists():
            ruta = ARCHIVO_EJEMPLO
        try:
            datos = ruta.read_bytes()
        except OSError as exc:
            raise ErrorDatos(
                f"No se encontró la base principal ({self._archivo_inicial.name}). "
                "Sube un archivo de Excel o CSV."
            ) from exc
        df = leer_dataframe(datos, ruta.name)
        return self._aplicar_dataframe(df, ruta.name)

    def mapear(self, col_nombre: Any, col_telefono: Any) -> dict[str, Any]:
        if self.esta_ocupado():
            raise ErrorEnvio("No puedes cambiar las columnas con un envío en curso.")
        with self._lock:
            if self._df_crudo is None:
                raise ErrorDatos("Primero carga un archivo de contactos.")
            df = self._df_crudo.copy()
            nombre_archivo = self._nombre_archivo
        if not isinstance(col_nombre, str) or not isinstance(col_telefono, str):
            raise ErrorDatos("Selecciona una columna para nombres y otra para teléfono.")
        return self._aplicar_dataframe(
            df, nombre_archivo, {"nombre": col_nombre, "telefono": col_telefono}
        )

    # -- control del envío --------------------------------------------------

    def iniciar(
        self,
        ids: Any,
        plantilla: Any,
        demoras: Any,
        simulacion: bool,
    ) -> dict[str, Any]:
        with self._lock:
            if self._estado in ("ejecutando", "pausado"):
                raise ErrorEnvio("Ya hay un envío en curso.")
            if not self._contactos:
                raise ErrorEnvio("No hay contactos cargados.")
            if not isinstance(ids, list) or not ids:
                raise ErrorEnvio("Selecciona al menos un contacto.")
            if not isinstance(plantilla, str) or not plantilla.strip():
                raise ErrorEnvio("El mensaje no puede estar vacío.")
            if len(plantilla) > MAX_MENSAJE:
                raise ErrorEnvio(
                    f"El mensaje es demasiado largo (máximo {MAX_MENSAJE} caracteres)."
                )
            seleccionados: list[dict[str, Any]] = []
            vistos: set[int] = set()
            for valor in ids:
                if isinstance(valor, bool) or not isinstance(valor, int):
                    raise ErrorEnvio("La lista de contactos no es válida.")
                if valor in vistos:
                    continue
                vistos.add(valor)
                if valor < 0 or valor >= len(self._contactos):
                    raise ErrorEnvio("Uno de los contactos seleccionados no existe.")
                contacto = self._contactos[valor]
                if contacto.get("en_baja"):
                    raise ErrorEnvio(
                        f"El contacto «{contacto['nombre'] or 'Sin nombre'}» está "
                        "marcado como baja y no se puede seleccionar."
                    )
                if not contacto["valido"]:
                    raise ErrorEnvio(
                        f"El contacto «{contacto['nombre'] or 'Sin nombre'}» tiene un "
                        "teléfono inválido o duplicado. Quítalo de la selección."
                    )
                seleccionados.append(dict(contacto))

            if not isinstance(demoras, dict):
                demoras = {}
            demoras_limpias: dict[str, float] = {}
            for clave, valor_defecto in DEMORAS_POR_DEFECTO.items():
                valor = demoras.get(clave, valor_defecto)
                if isinstance(valor, bool):
                    raise ErrorEnvio("Los tiempos de espera no son válidos.")
                try:
                    numero = float(valor)
                except (TypeError, ValueError):
                    raise ErrorEnvio("Los tiempos de espera no son válidos.") from None
                if numero != numero or numero < 0 or numero > MAX_DEMORA:
                    raise ErrorEnvio(
                        f"Los tiempos de espera deben estar entre 0 y {int(MAX_DEMORA)} segundos."
                    )
                demoras_limpias[clave] = round(numero, 2)

            if not simulacion and self._motor_fabrica is None:
                disponible, detalle = motor_disponible()
                if not disponible:
                    raise ErrorEnvio(detalle)

            if self._hilo is not None and self._hilo.is_alive():
                raise ErrorEnvio("El envío anterior aún se está cerrando. Intenta de nuevo.")

            self._reiniciar_trabajo()
            self._detener.clear()
            self._reanudar.set()
            self._estado = "ejecutando"
            self._modo = "simulacion" if simulacion else "real"
            self._total = len(seleccionados)
            self._iniciado_en = ahora_iso()
            self._log(
                "info",
                f"Envío iniciado en modo {'simulación' if simulacion else 'real'} "
                f"para {len(seleccionados)} contacto(s).",
            )
            self._hilo = threading.Thread(
                target=self._bucle,
                args=(seleccionados, plantilla, demoras_limpias, bool(simulacion)),
                name="envio-whatsapp",
                daemon=True,
            )
            self._hilo.start()
            return self.snapshot()

    def pausar(self) -> dict[str, Any]:
        with self._lock:
            if self._estado == "ejecutando":
                self._reanudar.clear()
                self._estado = "pausado"
                self._log(
                    "info",
                    "Envío pausado. Se reanudará en el próximo punto seguro.",
                )
            return self.snapshot()

    def reanudar(self) -> dict[str, Any]:
        with self._lock:
            if self._estado == "pausado" and not self._detener.is_set():
                self._reanudar.set()
                self._estado = "ejecutando"
                self._log("info", "Envío reanudado.")
            return self.snapshot()

    def detener(self) -> dict[str, Any]:
        with self._lock:
            if self._estado in ("ejecutando", "pausado"):
                self._detener.set()
                self._reanudar.set()
                self._estado = "ejecutando"
                self._log("warning", "Deteniendo envío…")
            return self.snapshot()

    # -- hilo de envío ------------------------------------------------------

    def _dormir(self, segundos: float, permitir_detener: bool = True) -> bool:
        fin = time.monotonic() + max(0.0, float(segundos))
        while True:
            if permitir_detener and self._detener.is_set():
                return False
            restante = fin - time.monotonic()
            if restante <= 0:
                return True
            time.sleep(min(0.15, restante))

    def _esperar_reanudacion(self) -> bool:
        while not self._reanudar.wait(0.15):
            if self._detener.is_set():
                return False
        return not self._detener.is_set()

    @staticmethod
    def _crear_motor() -> MotorWhatsAppWeb:
        return MotorWhatsAppWeb(PERFIL_NAVEGADOR)

    def _bucle(
        self,
        seleccion: list[dict[str, Any]],
        plantilla: str,
        demoras: dict[str, float],
        simulacion: bool,
    ) -> None:
        try:
            if simulacion:
                self._bucle_simulacion(seleccion, plantilla)
            else:
                self._bucle_real(seleccion, plantilla, demoras)
            self._cerrar_trabajo(simulacion)
        except MotorFatal as exc:
            with self._lock:
                self._contacto_actual = None
                self._finalizado_en = ahora_iso()
                self._estado = "error"
                self._error = str(exc)
                self._log("error", f"El envío se detuvo por un error: {exc}")
        except Exception as exc:  # error inesperado del proceso
            with self._lock:
                self._contacto_actual = None
                self._finalizado_en = ahora_iso()
                self._estado = "error"
                self._error = str(exc)
                self._log("error", f"El envío se detuvo por un error: {exc}")

    def _marcar_contacto(
        self, contacto: dict[str, Any], posicion: int
    ) -> None:
        with self._lock:
            self._contacto_actual = {
                "id": contacto["id"],
                "nombre": contacto["nombre"],
                "telefono": contacto["telefono"],
                "posicion": posicion,
            }

    def _bucle_simulacion(
        self, seleccion: list[dict[str, Any]], plantilla: str
    ) -> None:
        for posicion, contacto in enumerate(seleccion, start=1):
            if self._detener.is_set():
                break
            if not self._esperar_reanudacion():
                break
            with self._lock:
                if self._detener.is_set():
                    break
            self._marcar_contacto(contacto, posicion)
            nombre = contacto["nombre"]
            self._log(
                "info",
                f"[{posicion}/{self._total}] Simulado → {nombre} "
                f"({contacto['telefono']})",
            )
            self._registrar_resultado(
                contacto, "simulado", "Mensaje personalizado generado"
            )
            if not self._dormir(0.4):
                break

    def _bucle_real(
        self,
        seleccion: list[dict[str, Any]],
        plantilla: str,
        demoras: dict[str, float],
    ) -> None:
        fabrica = self._motor_fabrica or self._crear_motor
        motor = fabrica()
        try:
            self._log("info", "Abriendo el navegador de automatización (Chromium)…")
            while True:
                try:
                    motor.abrir()
                    motor.preparar_sesion(
                        self._log, self._reanudar.is_set, self._detener.is_set
                    )
                    break
                except EnvioCancelado:
                    if self._detener.is_set():
                        return
                    if not self._esperar_reanudacion():
                        return
                    self._log("info", "Reanudando la preparación de WhatsApp Web…")

            for posicion, contacto in enumerate(seleccion, start=1):
                if self._detener.is_set() or not self._esperar_reanudacion():
                    break
                with self._lock:
                    if self._detener.is_set():
                        break
                self._marcar_contacto(contacto, posicion)
                nombre = contacto["nombre"]
                telefono = contacto["telefono"]
                mensaje = personalizar_mensaje(plantilla, contacto)
                url = construir_url(telefono, mensaje)
                self._log(
                    "info",
                    f"[{posicion}/{self._total}] Enviando a {nombre} "
                    f"({telefono})…",
                )

                detalle: str | None = None
                cancelado = False
                while True:
                    try:
                        detalle = motor.enviar(
                            url,
                            mensaje,
                            demoras,
                            self._log,
                            self._reanudar.is_set,
                            self._detener.is_set,
                        )
                        break
                    except EnvioCancelado:
                        if self._detener.is_set():
                            cancelado = True
                            break
                        if not self._esperar_reanudacion():
                            cancelado = True
                            break
                        self._log(
                            "info",
                            f"Reanudando envío a {nombre} ({telefono})…",
                        )
                        continue
                    except NumeroInvalido as exc:
                        self._log(
                            "warning",
                            f"El número de {nombre} (+{telefono}) no es válido "
                            "o no está en WhatsApp.",
                        )
                        self._registrar_resultado(contacto, "error", str(exc))
                        break
                    except EnvioFallido as exc:
                        self._registrar_resultado(contacto, "error", str(exc))
                        break

                if cancelado:
                    break
                if detalle is not None:
                    self._log("ok", f"Mensaje enviado a {nombre} · {detalle}.")
                    self._registrar_resultado(contacto, "enviado", detalle)
                if self._detener.is_set():
                    break
                if not self._dormir(demoras["entre"]):
                    break
        finally:
            motor.cerrar()

    def _cerrar_trabajo(self, simulacion: bool) -> None:
        with self._lock:
            self._contacto_actual = None
            self._finalizado_en = ahora_iso()
            if self._detener.is_set():
                self._estado = "detenido"
                self._log(
                    "warning",
                    f"Envío detenido. Se procesaron {self._procesados} "
                    f"de {self._total} contactos.",
                )
                return
            self._estado = "finalizado"
            enviados = sum(1 for r in self._resultados if r["estado"] == "enviado")
            simulados = sum(1 for r in self._resultados if r["estado"] == "simulado")
            errores = sum(1 for r in self._resultados if r["estado"] == "error")
            if simulacion:
                self._log(
                    "ok",
                    f"Simulación completada: {simulados} de {self._total} "
                    f"contactos, {errores} error(es).",
                )
            else:
                self._log(
                    "ok",
                    f"Proceso finalizado: {enviados} enviados, "
                    f"{errores} error(es).",
                )
