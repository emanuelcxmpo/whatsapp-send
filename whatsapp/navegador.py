"""Motor de envío real por WhatsApp Web usando Playwright.

Abre una ventana de Chromium con un perfil dedicado (donde se guarda la sesión
de WhatsApp Web), reutiliza una sola pestaña para todos los contactos, espera
condiciones reales del DOM y verifica cada envío.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable

URL_WEB = "https://web.whatsapp.com/"
TIMEOUT_SESION = 240.0
TIMEOUT_NAVEGACION_MS = 30000

# Selectores tolerantes a cambios de WhatsApp Web (español / inglés).
SELECTOR_SESION = '#side, #pane-side, [data-testid="chat-list"]'
SELECTORES_COMPOSITOR = (
    '#main footer [contenteditable="true"]',
    '#main [contenteditable="true"][role="textbox"]',
    '#main [contenteditable="true"][data-tab]',
)
SELECTORES_BOTON_ENVIAR = (
    'button[aria-label="Send"]',
    'button[aria-label="Enviar"]',
    '#main footer button:has(span[data-icon="send"])',
    '#main footer span[data-icon="send"]',
)
SELECTORES_DIALOGO = (
    'div[role="dialog"]',
    '[data-animate-modal-body]',
    '[data-testid="popup-contents"]',
)
SELECTORES_SALIENTES = (
    '#main div.message-out',
    '#main [data-testid="msg-out"]',
    '#main [data-icon="msg-dblcheck"], #main [data-icon="msg-check"], #main [data-icon="msg-time"]',
)

RE_INVALIDO = re.compile(
    r"("
    r"invalid|"
    r"no es v[aá]lid|no v[aá]lid|"
    r"not on whatsapp|isn'?t on whatsapp|is not on whatsapp|"
    r"no est[aá] en whatsapp|"
    r"no se encontr[oó]|"
    r"incorrect|"
    r"compartido a trav[eé]s de (la direcci[oó]n )?url|"
    r"phone number shared via url|"
    r"n[uú]mero de tel[eé]fono (es )?inv[aá]lid"
    r")",
    re.IGNORECASE,
)


class ErrorMotor(Exception):
    """Error base del motor de navegador."""


class NumeroInvalido(ErrorMotor):
    """WhatsApp indicó que el número no es válido o no tiene cuenta."""


class EnvioFallido(ErrorMotor):
    """El contacto no se pudo enviar, pero se puede continuar con el siguiente."""


class MotorFatal(ErrorMotor):
    """Fallo grave: no hay sesión, se cerró la ventana, etc."""


class EnvioCancelado(ErrorMotor):
    """El usuario detuvo o pausó el proceso en un punto seguro."""


def motor_disponible() -> tuple[bool, str]:
    """Comprueba que Playwright esté instalado (el navegador se valida al abrir)."""
    try:
        import playwright.sync_api  # noqa: F401
    except Exception:
        return (
            False,
            "Playwright no está instalado. Ejecuta: pip install -r requirements.txt "
            "y después: python -m playwright install chromium",
        )
    return True, ""


class MotorWhatsAppWeb:
    """Controla una ventana de Chromium con perfil persistente para WhatsApp Web."""

    def __init__(
        self,
        perfil_dir: Path | str,
        headless: bool = False,
        url_web: str = URL_WEB,
        timeout_sesion: float = TIMEOUT_SESION,
    ):
        self.perfil_dir = Path(perfil_dir)
        self.headless = headless
        self.url_web = url_web
        self.timeout_sesion = timeout_sesion
        self._pw = None
        self._contexto = None
        self._pagina = None

    # -- ciclo de vida ------------------------------------------------------

    def abrir(self) -> None:
        if self._contexto is not None:
            return
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise MotorFatal(
                "Playwright no está instalado. Ejecuta: pip install -r requirements.txt "
                "y después: python -m playwright install chromium"
            ) from exc
        try:
            self.perfil_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise MotorFatal(
                f"No se pudo crear la carpeta del perfil del navegador: {exc}"
            ) from exc

        self._pw = sync_playwright().start()
        try:
            argumentos = (
                []
                if self.headless
                else ["--start-maximized", "--no-first-run", "--no-default-browser-check"]
            )
            self._contexto = self._pw.chromium.launch_persistent_context(
                user_data_dir=str(self.perfil_dir),
                headless=self.headless,
                no_viewport=not self.headless,
                args=argumentos,
            )
        except Exception as exc:
            self.cerrar()
            detalle = str(exc).splitlines()[0][:220] if str(exc) else tipo_error(exc)
            raise MotorFatal(
                "No se pudo abrir Chromium para el envío real. Si es la primera vez, "
                "ejecuta: python -m playwright install chromium. "
                f"Detalle: {detalle}"
            ) from exc

        try:
            paginas = list(self._contexto.pages)
            self._pagina = paginas[0] if paginas else self._contexto.new_page()
            for extra in paginas[1:]:
                try:
                    extra.close()
                except Exception:
                    pass
            self._pagina.set_default_timeout(15000)
            if not self.headless:
                try:
                    self._pagina.bring_to_front()
                except Exception:
                    pass
        except Exception as exc:
            self.cerrar()
            raise MotorFatal(f"No se pudo preparar la pestaña del navegador: {exc}") from exc

    def cerrar(self) -> None:
        contexto, pw = self._contexto, self._pw
        self._contexto = None
        self._pagina = None
        self._pw = None
        if contexto is not None:
            try:
                contexto.close()
            except Exception:
                pass
        if pw is not None:
            try:
                pw.stop()
            except Exception:
                pass

    # -- utilidades internas ------------------------------------------------

    @staticmethod
    def _es_ventana_cerrada(exc: Exception) -> bool:
        texto = str(exc).lower()
        return any(
            clave in texto
            for clave in (
                "target page, context or browser has been closed",
                "target closed",
                "browser has been closed",
                "has been closed",
            )
        )

    @staticmethod
    def _texto(locator, timeout: float = 700) -> str:
        try:
            return (locator.inner_text(timeout=timeout) or "").strip()
        except Exception:
            return ""

    @staticmethod
    def _dormir_pausable(
        segundos: float,
        esperar: Callable[[], bool],
        detenido: Callable[[], bool],
    ) -> bool:
        fin = time.monotonic() + max(0.0, float(segundos))
        while True:
            if detenido() or not esperar():
                return False
            restante = fin - time.monotonic()
            if restante <= 0:
                return True
            time.sleep(min(0.2, restante))

    @staticmethod
    def _dormir_simple(segundos: float, detenido: Callable[[], bool] | None = None) -> None:
        fin = time.monotonic() + max(0.0, float(segundos))
        while True:
            if detenido is not None and detenido():
                return
            restante = fin - time.monotonic()
            if restante <= 0:
                return
            time.sleep(min(0.15, restante))

    def _cerrar_dialogo(self, page) -> None:
        try:
            dialogo = page.locator('div[role="dialog"]').first
            if dialogo.count():
                boton = dialogo.locator('button, div[role="button"]').first
                if boton.count() and boton.is_visible():
                    boton.click(timeout=1500)
                    return
            page.keyboard.press("Escape")
        except Exception:
            pass

    def _dialogo_invalido(self, page) -> bool:
        for selector in SELECTORES_DIALOGO:
            try:
                loc = page.locator(selector)
                total = min(loc.count(), 3)
                for indice in range(total):
                    elemento = loc.nth(indice)
                    if not elemento.is_visible():
                        continue
                    texto = self._texto(elemento, timeout=400)
                    if texto and RE_INVALIDO.search(texto):
                        self._cerrar_dialogo(page)
                        return True
            except Exception as exc:
                if self._es_ventana_cerrada(exc):
                    raise MotorFatal(
                        "La ventana del navegador se cerró durante el envío."
                    ) from exc
        return False

    def _compositor(self, page):
        for selector in SELECTORES_COMPOSITOR:
            try:
                loc = page.locator(selector).first
                if loc.count() and loc.is_visible():
                    return loc
            except Exception as exc:
                if self._es_ventana_cerrada(exc):
                    raise MotorFatal(
                        "La ventana del navegador se cerró durante el envío."
                    ) from exc
        return None

    def _contar_salientes(self, page) -> int:
        for selector in SELECTORES_SALIENTES:
            try:
                cantidad = page.locator(selector).count()
                if cantidad:
                    return cantidad
            except Exception as exc:
                if self._es_ventana_cerrada(exc):
                    raise MotorFatal(
                        "La ventana del navegador se cerró durante el envío."
                    ) from exc
        return 0

    def _verificar_saliente(self, page, mensaje: str) -> bool:
        objetivo = " ".join(mensaje.split())[:24]
        if not objetivo:
            return False
        for selector in (
            '#main div.message-out',
            '#main [data-testid="msg-out"]',
            '#main div[role="row"]',
        ):
            try:
                loc = page.locator(selector)
                total = loc.count()
                for indice in range(total - 1, max(-1, total - 5), -1):
                    texto = " ".join(self._texto(loc.nth(indice), timeout=300).split())
                    if objetivo in texto:
                        return True
            except Exception:
                continue
        return False

    # -- sesión -------------------------------------------------------------

    def preparar_sesion(
        self,
        log: Callable[[str, str], None],
        esperar: Callable[[], bool],
        detenido: Callable[[], bool],
    ) -> None:
        """Abre WhatsApp Web y espera a que exista una sesión iniciada.

        Si es la primera vez (perfil nuevo), el usuario debe escanear el código
        QR que aparece en la ventana de Chromium.
        """
        page = self._pagina
        if page is None:
            raise MotorFatal("El navegador no está abierto.")
        try:
            page.goto(self.url_web, wait_until="domcontentloaded", timeout=TIMEOUT_NAVEGACION_MS)
        except Exception as exc:
            if self._es_ventana_cerrada(exc):
                raise MotorFatal("Se cerró la ventana del navegador.") from exc
            detalle = str(exc).splitlines()[0][:180] if str(exc) else tipo_error(exc)
            raise MotorFatal(f"No se pudo abrir WhatsApp Web: {detalle}") from exc

        inicio = time.monotonic()
        aviso_qr = False
        while time.monotonic() - inicio < self.timeout_sesion:
            if detenido() or not esperar():
                raise EnvioCancelado()
            try:
                if page.locator(SELECTOR_SESION).first.is_visible():
                    log("ok", "Sesión de WhatsApp Web activa en el navegador de automatización.")
                    return
            except Exception as exc:
                if self._es_ventana_cerrada(exc):
                    raise MotorFatal(
                        "Se cerró la ventana del navegador antes de iniciar sesión."
                    ) from exc
            if not aviso_qr and time.monotonic() - inicio >= 3:
                aviso_qr = True
                minutos = max(1, int(round(self.timeout_sesion / 60)))
                log(
                    "warning",
                    "No hay sesión iniciada en el navegador de automatización. "
                    f"Escanea el código QR que aparece en la ventana de Chromium "
                    f"(esperando hasta {minutos} min)…",
                )
            time.sleep(0.35)
        raise MotorFatal(
            "No se inició sesión en WhatsApp Web a tiempo. Vuelve a intentarlo y "
            "escanea el código QR en la ventana del navegador."
        )

    # -- envío --------------------------------------------------------------

    def enviar(
        self,
        url: str,
        mensaje: str,
        demoras: dict[str, float],
        log: Callable[[str, str], None],
        esperar: Callable[[], bool],
        detenido: Callable[[], bool],
    ) -> str:
        """Envía un mensaje en la pestaña reutilizada y devuelve un detalle."""
        try:
            return self._enviar(url, mensaje, demoras, log, esperar, detenido)
        except (EnvioCancelado, EnvioFallido, MotorFatal, NumeroInvalido):
            raise
        except Exception as exc:
            if self._es_ventana_cerrada(exc):
                raise MotorFatal("La ventana del navegador se cerró durante el envío.") from exc
            detalle = str(exc).splitlines()[0][:180] if str(exc) else tipo_error(exc)
            raise EnvioFallido(f"Error de automatización: {detalle}") from exc

    def _enviar(
        self,
        url: str,
        mensaje: str,
        demoras: dict[str, float],
        log: Callable[[str, str], None],
        esperar: Callable[[], bool],
        detenido: Callable[[], bool],
    ) -> str:
        page = self._pagina
        if page is None or page.is_closed():
            raise MotorFatal("La ventana del navegador se cerró durante el envío.")

        limite = max(5.0, float(demoras.get("carga", 20.0)))
        try:
            page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=max(TIMEOUT_NAVEGACION_MS, int(limite * 1000)),
            )
        except Exception as exc:
            if self._es_ventana_cerrada(exc):
                raise MotorFatal("La ventana del navegador se cerró durante el envío.") from exc
            raise EnvioFallido(
                "La página de WhatsApp Web tardó demasiado en cargar."
            ) from exc

        # 1. Esperar a que el chat esté listo o a que WhatsApp reporte número inválido.
        inicio = time.monotonic()
        compositor = None
        while time.monotonic() - inicio < limite:
            if detenido() or not esperar():
                raise EnvioCancelado()
            if self._dialogo_invalido(page):
                raise NumeroInvalido(
                    "WhatsApp indicó que el número no es válido o no está en WhatsApp"
                )
            compositor = self._compositor(page)
            if compositor is not None:
                break
            time.sleep(0.25)
        if compositor is None:
            if self._dialogo_invalido(page):
                raise NumeroInvalido(
                    "WhatsApp indicó que el número no es válido o no está en WhatsApp"
                )
            raise EnvioFallido(
                f"No se cargó el chat en el tiempo máximo de espera ({limite:g} s)"
            )

        # 2. Pausa breve antes de enviar (se respeta pausa/detener).
        if not self._dormir_pausable(demoras.get("envio", 1.0), esperar, detenido):
            raise EnvioCancelado()

        # 3. Asegurar que el mensaje esté escrito en el cuadro de texto.
        texto_actual = self._texto(compositor, timeout=900)
        if not texto_actual:
            try:
                compositor.click(timeout=2500)
                page.keyboard.insert_text(mensaje)
                self._dormir_simple(0.35)
                texto_actual = self._texto(compositor, timeout=900)
            except Exception as exc:
                if self._es_ventana_cerrada(exc):
                    raise MotorFatal(
                        "La ventana del navegador se cerró durante el envío."
                    ) from exc
        if not texto_actual:
            raise EnvioFallido("No se pudo escribir el mensaje en el cuadro de chat")

        if self._dialogo_invalido(page):
            raise NumeroInvalido(
                "WhatsApp indicó que el número no es válido o no está en WhatsApp"
            )

        # 4. Enviar con el botón real o, si no está disponible, con Enter.
        antes = self._contar_salientes(page)
        enviado = False
        for selector in SELECTORES_BOTON_ENVIAR:
            try:
                boton = page.locator(selector).first
                if boton.count() and boton.is_visible() and boton.is_enabled():
                    boton.click(timeout=3000)
                    enviado = True
                    break
            except Exception as exc:
                if self._es_ventana_cerrada(exc):
                    raise MotorFatal(
                        "La ventana del navegador se cerró durante el envío."
                    ) from exc
        if not enviado:
            try:
                compositor.click(timeout=2500)
                page.keyboard.press("Enter")
            except Exception as exc:
                if self._es_ventana_cerrada(exc):
                    raise MotorFatal(
                        "La ventana del navegador se cerró durante el envío."
                    ) from exc
                raise EnvioFallido(f"No se pudo pulsar enviar: {exc}") from exc

        # 5. Confirmar que el envío se reflejó (cuadro vacío o nuevo mensaje saliente).
        reflejado = False
        fin = time.monotonic() + 12.0
        while time.monotonic() < fin:
            try:
                restante = compositor.inner_text(timeout=500)
            except Exception as exc:
                if self._es_ventana_cerrada(exc):
                    raise MotorFatal(
                        "La ventana del navegador se cerró durante el envío."
                    ) from exc
                restante = ""
            if not restante.strip():
                reflejado = True
                break
            if self._contar_salientes(page) > antes:
                reflejado = True
                break
            time.sleep(0.25)
        if not reflejado:
            raise EnvioFallido(
                "El mensaje quedó en el cuadro de chat y no se confirmó el envío"
            )

        # 6. Espera de cortesía y verificación del burbuja saliente.
        self._dormir_simple(demoras.get("cierre", 1.5), detenido)
        if self._verificar_saliente(page, mensaje):
            return "Enviado y verificado en el chat"
        return "Enviado (confirmado por el cuadro de mensaje)"


def tipo_error(exc: Exception) -> str:
    return type(exc).__name__
