"""
Script de extracción.
Uso:
    python -m scripts.run_extraction
(desde la carpeta buscadorSercop/)
"""
import sys
from pathlib import Path

# Permite importar 'config' y 'src' desde la carpeta 'buscadorSercop'
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.scraper.client import SercopClient
from src.scraper.extractor import Extractor
from src.pipeline.bronze import guardar_bronze          # NUEVO
from src.utils.logger import get_logger

log = get_logger("scripts.run_extraction")


def main():
    # ---------- Configuración de la búsqueda ----------
    TIPO = ""                    # "" = TODOS los procesos
    F_INI = "2026-10-01"
    F_FIN = "2026-11-01"

    log.info(f"🚀 Iniciando extracción  |  tipo={TIPO or 'TODOS'}  |  {F_INI} → {F_FIN}")

    client = SercopClient()
    extractor = Extractor(client)

    resultados = extractor.buscar(
        tipo=TIPO,
        f_ini=F_INI,
        f_fin=F_FIN,
    )

    log.info(f"\n✅ Extracción finalizada: {len(resultados)} registros obtenidos.")

    # ---------- Guardar en Bronze ----------
    if resultados:
        guardar_bronze(
            registros=resultados,
            tipo=TIPO,
            f_ini=F_INI,
            f_fin=F_FIN,
        )
    else:
        log.warning("⚠️ No hay registros para guardar en Bronze.")


if __name__ == "__main__":
    main()