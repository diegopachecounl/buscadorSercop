"""
Construye la capa Silver a partir de todos los archivos de Bronze.
Uso:
    python -m scripts.run_silver
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline.silver import construir_silver
from src.utils.logger import get_logger

log = get_logger("scripts.run_silver")


def main():
    log.info("🚀 Construyendo capa Silver…")
    out = construir_silver()
    log.info(f"✅ Capa Silver lista: {out}")


if __name__ == "__main__":
    main()