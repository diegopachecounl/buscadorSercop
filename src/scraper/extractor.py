"""
Orquestador de búsquedas.
Sabe cómo paginar, cuándo pedir captcha nuevo y qué hacer si algo falla.
No sabe nada de HTTP (eso es trabajo del SercopClient).
"""
import time

import requests

from config.settings import (
    DEFAULT_TIPO,
    DEFAULT_F_INI,
    DEFAULT_F_FIN,
    DELAY_ENTRE_PAGINAS,
)
from src.scraper.client import (
    SercopClient,
    CaptchaError,
    WafBlockError,
    ClienteError,
)
from src.utils.logger import get_logger

log = get_logger("scraper.extractor")


class Extractor:
    """
    Búsqueda paginada sobre el portal del SERCOP.
    """

    def __init__(self, client: SercopClient):
        self.client = client

    def buscar(
        self,
        tipo: str = DEFAULT_TIPO,
        f_ini: str = DEFAULT_F_INI,
        f_fin: str = DEFAULT_F_FIN,
        palabras: str = "",
        codigo: str = "",
        entidad: str = "",
    ) -> list[dict]:
        """
        Búsqueda con reintento de captcha: si el captcha es rechazado,
        se pide uno nuevo automáticamente.
        Devuelve una lista de dicts con los procesos encontrados.
        """
        while True:
            try:
                return self._buscar_una_vez(tipo, f_ini, f_fin, palabras, codigo, entidad)
            except CaptchaError as e:
                log.error(f"\n❌ [Captcha] {e}")
                log.info("   🔁 Vamos a pedir un captcha nuevo y reintentar desde cero…\n")
                continue
            except (WafBlockError, ClienteError):
                log.error("❌ Abortando búsqueda: el portal no permite continuar.")
                return []
            except requests.RequestException as e:
                log.error(f"❌ [Red] {e} → abortando búsqueda.")
                return []

    def _buscar_una_vez(self, tipo, f_ini, f_fin, palabras, codigo, entidad) -> list[dict]:
        csrf, img_bytes = self.client.cargar_formulario()
        captcha = self.client.pedir_captcha(img_bytes) if img_bytes else ""
        if not img_bytes:
            log.info("✅ Sin captcha — continuando.")

        base = {
            "csrf_token": csrf,
            "idus": "", "UsuarioID": "",
            "captccc2": "1",
            "txtPalabrasClaves": palabras,
            "Entidadbuscar": "", "txtEntidadContratante": entidad, "cmbEntidad": "",
            "txtCodigoTipoCompra": tipo,
            "cmbEstado": "", "txtCodigoProceso": codigo,
            "f_inicio": f_ini, "f_fin": f_fin,
            "image": captcha,
            "count": "", "paginaActual": "0",
            "estado": "", "trx": "",
        }

        info = self.client.post_ajax("SolicitudCompra", "buscarProcesoxEntidadCount", base)
        if not info or "count" not in info:
            raise CaptchaError(f"Count falló. X-JSON = {info}")

        total = int(info["count"])
        log.info(f"📊 Total: {total} procesos")

        base["count"] = str(total)
        pagina = self.client.post_ajax("SolicitudCompra", "buscarProcesoxEntidad", base)
        if not pagina:
            raise CaptchaError("Primera página vacía (¿captcha incorrecto?)")

        resultados = list(pagina)
        log.info(f"   Pág 0: {len(pagina)} registros")

        base["captccc2"] = "2"
        base["image"] = ""
        offset = 20

        while offset < total:
            time.sleep(DELAY_ENTRE_PAGINAS)
            base["paginaActual"] = str(offset)
            try:
                pagina = self.client.post_ajax("SolicitudCompra", "buscarProcesoxEntidad", base)
            except (requests.RequestException, WafBlockError, ClienteError) as e:
                log.warning(f"   ⚠️ Página {offset} falló: {e}")
                log.info(f"   💾 Se conservan {len(resultados)} resultados obtenidos hasta ahora.")
                break

            if not pagina:
                log.warning(f"   ⚠️ Sin datos en offset {offset}, deteniendo paginación.")
                break

            resultados.extend(pagina)
            log.info(f"   Pág {offset}: {len(pagina)} (total {len(resultados)})")
            if len(pagina) < 20:
                break
            offset += 20

        return resultados