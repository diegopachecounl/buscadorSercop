import requests
from bs4 import BeautifulSoup

BASE = "https://www.compraspublicas.gob.ec/ProcesoContratacion/compras"
FORM_URL = f"{BASE}/PC/buscarProceso.cpe"

s = requests.Session()
s.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:160.0) Gecko/20100101 Firefox/160.0",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-EC,es;q=0.9,en;q=0.8",
})
r = s.get(FORM_URL, timeout=60)
print("HTTP:", r.status_code)
print("Final URL:", r.url)
print("Cookies:", s.cookies.get_dict())

soup = BeautifulSoup(r.text, "html.parser")
img = soup.find("img", {"id": "captcha_img"})
print("¿Hay captcha_img?:", img is not None)
if img:
    print("src del captcha:", repr(img.get("src")))

csrf = soup.find("input", {"name": "csrf_token"})
print("¿Hay csrf?:", csrf is not None)
if csrf:
    print("csrf:", csrf["value"])

# ¿Hay otros inputs hidden?
print("\nHidden inputs:")
for h in soup.find_all("input", {"type": "hidden"}):
    print(" ", h.get("name"), "=", (h.get("value") or "")[:40])