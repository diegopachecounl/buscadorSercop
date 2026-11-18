import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
import json, csv, time, os

BASE = "https://www.compraspublicas.gob.ec/ProcesoContratacion/compras"
FORM_URL = f"{BASE}/PC/buscarProceso.cpe"
AJAX_URL = f"{BASE}/servicio/interfazWeb.php"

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


def extraer_xjson(resp):
    raw = resp.headers.get("X-JSON")
    if not raw:
        return None
    raw = raw.strip()
    if raw.startswith("(") and raw.endswith(")"):
        raw = raw[1:-1]
    if not raw:
        return None
    return json.loads(raw)


# FIX: versión robusta que no asume "img=" en el src
def obtener_captcha_bytes(session, src):
    if not src:
        return None
    captcha_url = urljoin(FORM_URL, src)
    sep = "&" if "?" in captcha_url else "?"
    captcha_url = f"{captcha_url}{sep}_={int(time.time()*1000)}"
    print(f"   📥 Captcha URL: {captcha_url}")
    r = session.get(captcha_url, timeout=30)
    if r.status_code != 200 or not r.content:
        print(f"   ⚠️ Captcha HTTP {r.status_code}, {len(r.content)} bytes")
        return None
    print(f"   ✅ Captcha descargado ({len(r.content)} bytes, {r.headers.get('Content-Type')})")
    return r.content


def cargar_formulario():
    r = session.get(FORM_URL, timeout=60)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    csrf_input = soup.find("input", {"name": "csrf_token"})
    if not csrf_input:
        # FIX: mensaje útil en vez de crash
        raise RuntimeError(
            f"No se encontró csrf_token. URL final: {r.url} "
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


def post_ajax(clazz, action, extra=None):
    payload = {"__class": clazz, "__action": action}
    if extra:
        payload.update(extra)
    r = session.post(AJAX_URL, data=payload, timeout=60)
    r.raise_for_status()
    return extraer_xjson(r)


def buscar(tipo="4217", f_ini="2026-05-17", f_fin="2026-11-17",
           palabras="", codigo="", entidad=""):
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
        print(f"❌ Count falló. X-JSON = {info}")
        return []
    total = int(info["count"])
    print(f"📊 Total: {total} procesos")

    base["count"] = str(total)
    pagina = post_ajax("SolicitudCompra", "buscarProcesoxEntidad", base)
    if not pagina:
        print("❌ Primera página vacía (¿captcha incorrecto?).")
        return []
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
        except requests.RequestException as e:
            print(f"   ⚠️ Error en offset {offset}: {e}. Reintentando...")
            time.sleep(3)
            pagina = post_ajax("SolicitudCompra", "buscarProcesoxEntidad", base)
        if not pagina:
            print(f"   ⚠️ Sin datos en offset {offset}, deteniendo.")
            break
        resultados.extend(pagina)
        print(f"   Pág {offset}: {len(pagina)} (total {len(resultados)})")
        if len(pagina) < 20:
            break
        offset += 20

    return resultados


def guardar(resultados, ruta="procesos.csv"):
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Codigo", "Objeto"])
        for r in resultados:
            w.writerow([r.get("c", "").strip(), r.get("d", "").strip()])
    print(f"\n💾 {len(resultados)} filas → {ruta}")


if __name__ == "__main__":
    datos = buscar(tipo="4217", f_ini="2026-05-17", f_fin="2026-11-17")
    guardar(datos, "concurso_publico.csv")