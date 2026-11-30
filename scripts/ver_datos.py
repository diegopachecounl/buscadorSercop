"""
Inspecciona el archivo más reciente de Bronze o Silver.
Uso:
    python -m scripts.ver_datos bronze
    python -m scripts.ver_datos silver
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import polars as pl
from config.settings import BRONZE_DIR, SILVER_DIR
from src.utils.logger import get_logger

log = get_logger("scripts.ver_datos")


def inspeccionar(capa: str):
    if capa == "bronze":
        carpeta = BRONZE_DIR
    elif capa == "silver":
        carpeta = SILVER_DIR
    else:
        log.error("❌ Usa 'bronze' o 'silver'")
        return

    archivos = sorted(carpeta.glob("*.parquet"))
    if not archivos:
        log.warning(f"⚠️ No hay archivos Parquet en {carpeta}")
        return

    ultimo = archivos[-1]
    log.info(f"📂 Inspeccionando: {ultimo.name}")
    df = pl.read_parquet(ultimo)

    log.info(f"   Filas: {df.height}  |  Columnas: {df.width}")
    log.info(f"   Columnas: {df.columns}")

    log.info("\n📋 Primeras 5 filas:")
    with pl.Config(tbl_rows=5, fmt_str_lengths=60, tbl_cols=20):
        print(df.head(5))

    log.info("\n📊 Tipos de columnas:")
    for col, dtype in df.schema.items():
        log.info(f"   {col:25s} → {dtype}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python -m scripts.ver_datos [bronze|silver]")
        sys.exit(1)
    inspeccionar(sys.argv[1].lower())