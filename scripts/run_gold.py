"""
Construye la base de datos DuckDB a partir de Silver.
Uso:
    python -m scripts.run_gold
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline.gold import construir_gold
from src.utils.logger import get_logger

log = get_logger("scripts.run_gold")


def main():
    log.info("🚀 Construyendo capa Gold (DuckDB)…")
    db_path = construir_gold()
    log.info(f"✅ Base de datos lista: {db_path}")


if __name__ == "__main__":
    main()