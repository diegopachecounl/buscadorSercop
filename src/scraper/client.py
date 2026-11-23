"""
Cliente HTTP para el SERCOP.
Responsable ÚNICO de comunicarse con el portal: sesión, captcha, AJAX y reintentos.
No sabe nada de paginación ni de qué se busca (eso es trabajo del Extractor).
"""
import os
import sys
import time
import subprocess
from urllib.parse import urljoin

import requests
import urllib3
from bs4 import BeautifulSoup
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)

from config.settings import (
    AJAX_URL,
    FORM_URL,
    HEADERS,
    MAX_INTENTOS,
    ESPERA_MAX,
    ESPERA_403,
    VERIFY_SSL,
    CAPTCHA_MODO,
    CAPTCHA_PATH,
)
from src.utils.logger import get_logger

# Desactivar advertencias de SSL (certificado del SERCOP inválido)
if not VERIFY_SSL:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

log = get_logger("scraper.client")

# Logger para tenacity (muestra los reintentos)
tenacity_logger = get_logger("scraper.tenacity")


# ---------- Excepciones personalizadas ----------
class CaptchaError(Exception):
    """El captcha fue rechazado por el servidor."""
    pass


class WafBlockError(Exception):
    """El WAF devolvió 403 persistente tras el reintento."""
    pass


class ClienteError(Exception):
    """Error 4xx que no debe reintentarse (400, 401, 404...)."""
    pass


class SercopClient:
    """
    Cliente HTTP para el portal del SERCOP.
    Encapsula sesión, headers, captcha y reintentos.
    """

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self.session.verify = VERIFY_SSL

    # ---------- Captcha ----------
    def cargar_formulario(self) -> tuple[str, bytes | None]:
        """
        Carga el formulario, extrae el csrf_token y descarga el captcha.
        Devuelve (csrf, captcha_bytes). Si no hay captcha (sesión autenticada),
        devuelve (csrf, None).
        """
        log.info("📥 Cargando formulario…")
        r = self.session.get(FORM_URL, timeout=60)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")

        csrf_input = soup.find("input", {"name": "csrf_token"})
        if not csrf_input:
            raise RuntimeError(
                f"❌ No se encontró csrf_token. URL final: {r.url} "
                f"(status {r.status_code}). ¿Redirección al login?"
            )
        csrf = csrf_input["value"]

        captcha_img = soup.find("img", {"id": "captcha_img"})
        if not captcha_img:
            log.info("ℹ️ Sin captcha en el formulario (modo autenticado o variante).")
            return csrf, None

        src = captcha_img.get("src", "")
        log.info(f"   src captcha: {src!r}")
        img_bytes = self._descargar_captcha(src)
        return csrf, img_bytes

    def _descargar_captcha(self, src: str) -> bytes | None:
        if not src:
            return None
        captcha_url = urljoin(FORM_URL, src)
        sep = "&" if "?" in captcha_url else "?"
        captcha_url = f"{captcha_url}{sep}_={int(time.time() * 1000)}"
        log.info(f"   📥 Captcha URL: {captcha_url}")

        try:
            r = self.session.get(captcha_url, timeout=30)
        except requests.RequestException as e:
            log.warning(f"   ⚠️ No se pudo descargar el captcha: {e}")
            return None

        if r.status_code != 200 or not r.content:
            log.warning(f"   ⚠️ Captcha HTTP {r.status_code}, {len(r.content)} bytes")
            return None

        log.info(f"   ✅ Captcha descargado ({len(r.content)} bytes, {r.headers.get('Content-Type')})")
        return r.content

    def pedir_captcha(self, img_bytes: bytes) -> str:
        """
        Muestra el captcha al usuario y devuelve el texto que escriba.
        El modo de visualización se controla con CAPTCHA_MODO en settings.py.
        """
        with open(CAPTCHA_PATH, "wb") as f:
            f.write(img_bytes)

        if CAPTCHA_MODO == "abrir_imagen":
            self._abrir_imagen(CAPTCHA_PATH)
        elif CAPTCHA_MODO == "ascii":
            self._imprimir_ascii(CAPTCHA_PATH)
        else:
            log.warning(f"CAPTCHA_MODO desconocido ({CAPTCHA_MODO}); usando abrir_imagen.")
            self._abrir_imagen(CAPTCHA_PATH)

        return input("   ⌨️  Escribe el captcha: ").strip()

    @staticmethod
    def _abrir_imagen(ruta: str):
        """Abre la imagen con el visor por defecto del sistema operativo."""
        ruta_abs = os.path.abspath(ruta)
        log.info(f"   👉 Abriendo imagen: {ruta_abs}")
        try:
            if sys.platform == "win32":
                os.startfile(ruta_abs)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", ruta_abs])
            else:
                subprocess.Popen(["xdg-open", ruta_abs])
        except Exception as e:
            log.warning(f"   ⚠️ No se pudo abrir el visor ({e}). Abre manualmente: {ruta_abs}")

    @staticmethod
    def _imprimir_ascii(ruta: str):
        """
        Imprime la imagen del captcha como ASCII en la terminal.
        Requiere: pip install pillow
        """
        try:
            from PIL import Image
        except ImportError:
            log.error("   ❌ Falta pillow. Instálalo con: pip install pillow")
            return

        try:
            img = Image.open(ruta).convert("L").resize((60, 20))
            chars = " .:-=+*#%@"
            for y in range(img.height):
                linea = "".join(
                    chars[img.getpixel((x, y)) * len(chars) // 256]
                    for x in range(img.width)
                )
                print("   " + linea)
        except Exception as e:
            log.warning(f"   ⚠️ No se pudo imprimir el captcha en ASCII: {e}")

    # ---------- Petición AJAX ----------
    @retry(
        stop=stop_after_attempt(MAX_INTENTOS),
        wait=wait_exponential(multiplier=1, max=ESPERA_MAX),
        retry=retry_if_exception_type((
            requests.Timeout,
            requests.ConnectionError,
            requests.HTTPError,
        )),
        reraise=True,
        before_sleep=before_sleep_log(tenacity_logger, 20),
    )
    def _post_ajax_con_reintentos(self, clazz: str, action: str, extra: dict,
                                   es_reintento_403: bool = False) -> requests.Response:
        payload = {"__class": clazz, "__action": action}
        if extra:
            payload.update(extra)
        r = self.session.post(AJAX_URL, data=payload, timeout=60)

        # 4xx que no deben reintentarse
        exc_cliente = self._clasificar_http_error(r)
        if exc_cliente:
            if isinstance(exc_cliente, WafBlockError) and not es_reintento_403:
                log.warning(f"   🛑 {exc_cliente} → esperando {ESPERA_403}s antes de un único reintento…")
                time.sleep(ESPERA_403)
                return self._post_ajax_con_reintentos(clazz, action, extra, es_reintento_403=True)
            raise exc_cliente

        # 5xx → HTTPError para que tenacity reintente
        r.raise_for_status()
        return r

    def post_ajax(self, clazz: str, action: str, extra: dict | None = None) -> dict | list | None:
        """
        Envía una petición AJAX al SERCOP y devuelve el X-JSON ya parseado.
        """
        try:
            r = self._post_ajax_con_reintentos(clazz, action, extra)
        except WafBlockError as e:
            log.error(f"❌ [WAF] {e} → abortando (no se insiste más)")
            raise
        except ClienteError as e:
            log.error(f"❌ [Cliente] {e} → abortando (no reintentable)")
            raise
        except requests.RequestException as e:
            log.error(f"❌ [Red] {e} → se agotaron los {MAX_INTENTOS} intentos")
            raise

        return self._extraer_xjson(r)

    @staticmethod
    def _clasificar_http_error(resp: requests.Response) -> Exception | None:
        code = resp.status_code
        if code == 403:
            return WafBlockError("403 Forbidden (posible bloqueo WAF)")
        if code == 429:
            return ClienteError("429 Too Many Requests — el portal pide bajar el ritmo")
        if 400 <= code < 500:
            return ClienteError(f"{code} {resp.reason}")
        return None

    @staticmethod
    def _extraer_xjson(resp: requests.Response):
        raw = resp.headers.get("X-JSON")
        if not raw:
            return None
        raw = raw.strip()
        if raw.startswith("(") and raw.endswith(")"):
            raw = raw[1:-1]
        if not raw:
            return None
        import json
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None