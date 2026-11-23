import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)
import json
import csv
import time
import os
import logging
import sys
import urllib3

# ---------- Desactivar advertencias de SSL (Certificado del SERCOP inválido) ----------
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ---------- Logging para ver los reintentos de tenacity ----------
logging.basicConfig(
    stream=sys.stdout,
    level=logging.INFO,
    format="   🔁 %(message)s",
)
logger = logging.getLogger("tenacity")

# ---------- Configuración ----------
BASE = "https://www.compraspublicas.gob.ec/ProcesoContratacion/compras"
FORM_URL = f"{BASE}/PC/buscarProceso.cpe"
AJAX_URL = f"{BASE}/servicio/interfazWeb.php"

MAX_INTENTOS = 4
ESPERA_MAX = 30          # segundos
ESPERA_403 = 60          # segundos (1 solo reintento en 403)

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:160.0) Gecko/20100101 Firefox/160.0",
    "Accept": "text/javascript, text/html, application/xml, text/xml, */*",
    "Accept-Language": "es-EC,es;q=0.9,en;q=0.8",
    "X-Requested-With": "XMLHttpRequest",
    "X-Prototype-Version": "1.6.0",
    "Referer": FORM_URL,
    "Origin": "https://www.compraspublicas.gob.ec",
})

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

# ---------- Utilidades ----------
def extraer_xjson(resp):
    raw = resp.headers.get("X-JSON")
    if not raw:
        return None
    raw = raw.strip()
    if raw.startswith("(") and raw.endswith(")"):
        raw = raw[1:-1]
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None

def clasificar_http_error(resp):
    """Convierte un status code en la excepción adecuada."""
    code = resp.status_code
    if code == 403:
        return WafBlockError(f"403 Forbidden (posible bloqueo WAF)")
    if code == 429:
        return ClienteError(f"429 Too Many Requests — el portal pide bajar el ritmo")
    if 400 <= code < 500:
        return ClienteError(f"{code} {resp.reason}")
    return None  # 5xx lo maneja tenacity

def obtener_captcha_bytes(session, src):
    if not src:
        return None
    captcha_url = urljoin(FORM_URL, src)
    sep = "&" if "?" in captcha_url else "?"
    captcha_url = f"{captcha_url}{sep}_={int(time.time()*1000)}"
    print(f"   📥 Captcha URL: {captcha_url}")

    try:
        r = session.get(captcha_url, timeout=30, verify=False)
    except requests.RequestException as e:
        print(f"   ⚠️ No se pudo descargar el captcha: {e}")
        return None

    if r.status_code != 200 or not r.content:
        print(f"   ⚠️ Captcha HTTP {r.status_code}, {len(r.content)} bytes")
        return None

    print(f"   ✅ Captcha descargado ({len(r.content)} bytes, {r.headers.get('Content-Type')})")
    return r.content

def cargar_formulario():
    r = session.get(FORM_URL, timeout=60, verify=False)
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
        print("ℹ️ Sin captcha en el formulario (modo autenticado o variante).")
        return csrf, None

    src = captcha_img.get("src", "")
    print(f"   src captcha: {src!r}")
    img_bytes = obtener_captcha_bytes(session, src)
    return csrf, img_bytes

def pedir_captcha(img_bytes, ruta="captcha.png"):
    with open(ruta, "wb") as f:
        f.write(img_bytes)
    print(f"\n👉 Abre la imagen: {os.path.abspath(ruta)}")
    return input("   Escribe el captcha: ").strip()

# ---------- Petición AJAX con tenacity ----------
@retry(
    stop=stop_after_attempt(MAX_INTENTOS),
    wait=wait_exponential(multiplier=1, max=ESPERA_MAX),
    retry=retry_if_exception_type((requests.Timeout,
                                   requests.ConnectionError,
                                   requests.HTTPError)),
    reraise=True,
    before_sleep=before_sleep_log(logger, logging.WARNING),
)
def _post_ajax_con_reintentos(clazz, action, extra, es_reintento_403=False):
    payload = {"__class": clazz, "__action": action}
    if extra:
        payload.update(extra)
    r = session.post(AJAX_URL, data=payload, timeout=60, verify=False)

    exc_cliente = clasificar_http_error(r)
    if exc_cliente:
        if isinstance(exc_cliente, WafBlockError) and not es_reintento_403:
            print(f"   🛑 {exc_cliente} → esperando {ESPERA_403}s antes de un único reintento...")
            time.sleep(ESPERA_403)
            return _post_ajax_con_reintentos(clazz, action, extra, es_reintento_403=True)
        raise exc_cliente

    r.raise_for_status()
    return r

def post_ajax(clazz, action, extra=None):
    try:
        r = _post_ajax_con_reintentos(clazz, action, extra)
    except WafBlockError as e:
        print(f"❌ [WAF] {e} → abortando (no se insiste más)")
        raise
    except ClienteError as e:
        print(f"❌ [Cliente] {e} → abortando (no reintentable)")
        raise
    except requests.RequestException as e:
        print(f"❌ [Red] {e} → se agotaron los {MAX_INTENTOS} intentos")
        raise
    return extraer_xjson(r)

# ---------- Búsqueda principal ----------
def buscar_una_vez(tipo, f_ini, f_fin, palabras, codigo, entidad):
    csrf, img_bytes = cargar_formulario()
    captcha = pedir_captcha(img_bytes) if img_bytes else ""
    if not img_bytes:
        print("✅ Sin captcha — continuando.")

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

    info = post_ajax("SolicitudCompra", "buscarProcesoxEntidadCount", base)
    if not info or "count" not in info:
        raise CaptchaError(f"Count falló. X-JSON = {info}")

    total = int(info["count"])
    print(f"📊 Total: {total} procesos")

    base["count"] = str(total)
    pagina = post_ajax("SolicitudCompra", "buscarProcesoxEntidad", base)
    if not pagina:
        raise CaptchaError("Primera página vacía (¿captcha incorrecto?)")

    resultados = list(pagina)
    print(f"   Pág 0: {len(pagina)} registros")

    base["captccc2"] = "2"
    base["image"] = ""
    offset = 20

    while offset < total:
        time.sleep(0.8)
        base["paginaActual"] = str(offset)
        try:
            pagina = post_ajax("SolicitudCompra", "buscarProcesoxEntidad", base)
        except (requests.RequestException, WafBlockError, ClienteError) as e:
            print(f"   ⚠️ Página {offset} falló: {e}")
            print(f"   💾 Se conservan {len(resultados)} resultados obtenidos hasta ahora.")
            break

        if not pagina:
            print(f"   ⚠️ Sin datos en offset {offset}, deteniendo paginación.")
            break

        resultados.extend(pagina)
        print(f"   Pág {offset}: {len(pagina)} (total {len(resultados)})")
        if len(pagina) < 20:
            break
        offset += 20

    return resultados

def buscar(tipo="4217", f_ini="2026-05-17", f_fin="2026-11-17",
           palabras="", codigo="", entidad=""):
    while True:
        try:
            return buscar_una_vez(tipo, f_ini, f_fin, palabras, codigo, entidad)
        except CaptchaError as e:
            print(f"\n❌ [Captcha] {e}")
            print("   🔁 Vamos a pedir un captcha nuevo y reintentar desde cero...\n")
            continue
        except (WafBlockError, ClienteError):
            print("❌ Abortando búsqueda: el portal no permite continuar.")
            return []
        except requests.RequestException as e:
            print(f"❌ [Red] {e} → abortando búsqueda.")
            return []

def guardar_completo(resultados, ruta="procesos_completos.csv"):
    """
    Guarda TODOS los campos disponibles en el JSON.
    Mapeo de claves del sistema a nombres de columnas legibles.
    """
    if not resultados:
        print("⚠️ No hay datos para guardar.")
        return

    # Diccionario de traducción de las claves JSON a encabezados del CSV
    columnas_map = {
        "c": "Codigo",
        "d": "Objeto",
        "r": "Entidad_Contratante",
        "g": "Estado",
        "s": "Provincia_Canton",
        "p": "Presupuesto",
        "f": "Fecha_Publicacion",
        "i": "ID_Interno",
        "t": "Tipo_Proceso",
        "v": "Version",
        "e": "Opciones",
        "j": "Tipo_Compra",
        "u": "Hash",
        "z": "Fecha_Borrador"
    }

    # Obtener todas las claves presentes en los resultados
    # (Usamos el primer elemento como referencia, pero validamos que existan)
    llaves_presentes = [k for k in columnas_map.keys() if k in resultados[0]]

    # Si hay llaves en los resultados que no estén en el map, las añadimos al final
    for k in resultados[0].keys():
        if k not in columnas_map:
            llaves_presentes.append(k)
            columnas_map[k] = f"Extra_{k}"

    # Escribir CSV
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        # Escribir cabecera
        w.writerow([columnas_map[k] for k in llaves_presentes])

        # Escribir filas
        for fila in resultados:
            row_data = []
            for k in llaves_presentes:
                valor = fila.get(k, "")
                # Limpiar saltos de línea y espacios extra para que el CSV sea más legible
                if isinstance(valor, str):
                    valor = " ".join(valor.split())
                row_data.append(valor)
            w.writerow(row_data)
            
    print(f"\n💾 {len(resultados)} filas con {len(llaves_presentes)} columnas → {ruta}")

if __name__ == "__main__":
    datos = buscar(tipo="4217", f_ini="2026-11-17", f_fin="2026-11-19")
    
    # Llamada a la nueva función que guarda todo
    guardar_completo(datos, "concurso_publico_completo.csv")