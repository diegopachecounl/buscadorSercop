"""
Configuración central del proyecto.
Todo lo que es constante y que podría necesitar ajuste sin tocar lógica de negocio.
"""
from pathlib import Path

# ---------- URLs del SERCOP ----------
BASE = "https://www.compraspublicas.gob.ec/ProcesoContratacion/compras"
FORM_URL = f"{BASE}/PC/buscarProceso.cpe"
AJAX_URL = f"{BASE}/servicio/interfazWeb.php"

# ---------- Headers HTTP ----------
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:160.0) Gecko/20100101 Firefox/160.0",
    "Accept": "text/javascript, text/html, application/xml, text/xml, */*",
    "Accept-Language": "es-EC,es;q=0.9,en;q=0.8",
    "X-Requested-With": "XMLHttpRequest",
    "X-Prototype-Version": "1.6.0",
    "Referer": FORM_URL,
    "Origin": "https://www.compraspublicas.gob.ec",
}

# ---------- Comportamiento del scraper ----------
MAX_INTENTOS = 4
ESPERA_MAX = 30            # segundos
ESPERA_403 = 60            # segundos (1 solo reintento en 403)
DELAY_ENTRE_PAGINAS = 0.8  # segundos

# Por el certificado SSL vencido del SERCOP (ver captura del navegador)
VERIFY_SSL = False

# ---------- Captcha ----------
# "abrir_imagen" → guarda captcha.png y lo abre con el visor de Windows.
# "ascii"        → imprime el captcha como ASCII en la terminal (requiere pillow).
CAPTCHA_MODO = "abrir_imagen"
CAPTCHA_PATH = "captcha.png"

# ---------- Tipos de contratación válidos ----------
# "" → TODOS los procesos (lo que pediste por defecto)
TIPOS_CONTRATACION = {
    "":     "TODOS",
    "451":  "Publicación",
    "387":  "Licitación",
    "386":  "Subasta Inversa Electrónica",
    "4205": "Capacidad nacional",
    "4217": "Concurso público",
    "4601": "Concurso Público por Contratación Directa Desierta",
    "4602": "Concurso Público por Lista Corta Desierta",
    "4213": "Contratación directa",
    "4603": "Contratación Directa por Terminación Unilateral",
    "4505": "Convenio Marco",
    "4245": "Cotización",
    "4503": "Cotización por Terminación Unilateral",
    "4506": "Ferias Inclusivas",
    "4501": "Licitación de Seguros",
    "4216": "Lista corta",
    "4600": "Lista Corta por Contratación Directa Desierta",
    "4246": "Menor Cuantía",
    "4209": "Precalificación",
    "4207": "Producción Nacional",
    "4504": "Subasta Inversa Corporativa",
}

# ---------- Parámetros por defecto de búsqueda ----------
DEFAULT_TIPO = ""             # TODOS los procesos
DEFAULT_F_INI = "2026-11-18"  # 18 de noviembre de 2026
DEFAULT_F_FIN = "2026-11-20"  # 20 de noviembre de 2026

# ---------- Rutas de datos (Medallion) ----------
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
BRONZE_DIR = DATA_DIR / "bronze"
SILVER_DIR = DATA_DIR / "silver"   # se usará en el Paso 3
GOLD_DIR = DATA_DIR / "gold"       # se usará en el Paso 4

# Crear las carpetas al importar (idempotente)
for _d in (BRONZE_DIR, SILVER_DIR, GOLD_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ---------- Traducción de códigos internos 't' a nombres legibles ----------
# Nota: 't' es el código que devuelve el JSON en el campo "t".
# 'txtCodigoTipoCompra' es el código que enviamos en la petición (4217, 4246, etc.).
# NO son el mismo catálogo. Este mapeo se irá ampliando.
MAPA_TIPO_PROCESO = {
    "4286": "Concurso público",
    "4285": "Subasta Inversa Electrónica",
    "4284": "Contratación directa",
    "4283": "Cotización",
    "4286": "Concurso público",
    "4600": "Lista Corta por Contratación Directa Desierta",
    "4601": "Concurso Público por Contratación Directa Desierta",
    "4602": "Concurso Público por Lista Corta Desierta",
    "4603": "Contratación Directa por Terminación Unilateral",
    "4501": "Licitación de Seguros",
    "4503": "Cotización por Terminación Unilateral",
    "4504": "Subasta Inversa Corporativa",
    "4505": "Convenio Marco",
    "4506": "Ferias Inclusivas",
    "4213": "Contratación directa",
    "4216": "Lista corta",
    "4217": "Concurso público",
    "4245": "Cotización",
    "4246": "Menor Cuantía",
    "4207": "Producción Nacional",
    "4209": "Precalificación",
    "386":  "Subasta Inversa Electrónica",
    "387":  "Licitación",
    "451":  "Publicación",
}

# ---------- Base de datos DuckDB (capa Gold) ----------
DB_PATH = DATA_DIR / "sercop.duckdb"

# Plantilla para construir la URL individual de cada proceso.
# Se usa en la tabla `procesos` para precalcular `url_detalle`.
URL_DETALLE_TEMPLATE = (
    "https://www.compraspublicas.gob.ec/ProcesoContratacion/compras/PC/"
    "informacionProcesoContratacion2.cpe?idSoliCompra={id_interno}"
)