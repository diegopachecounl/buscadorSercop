"""
Inspecciona el archivo Bronze más reciente.
Uso:
    python -m scripts.ver_bronze
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import polars as pl
from config.settings import BRONZE_DIR
from src.utils.logger import get_logger

log = get_logger("scripts.ver_bronze")


def main():
    parquets = sorted(BRONZE_DIR.glob("*.parquet"))
    if not parquets:
        log.warning("⚠️ No hay archivos Parquet en Bronze.")
        return

    ultimo = parquets[-1]
    log.info(f"📂 Inspeccionando: {ultimo.name}")

    df = pl.read_parquet(ultimo)
    log.info(f"   Filas: {df.height}  |  Columnas: {df.width}")
    log.info(f"   Columnas: {df.columns}")

    log.info("\n📋 Primeras 5 filas (columnas clave):")
    cols_mostrar = [c for c in ("c", "r", "d", "g", "f", "_fecha_extraccion") if c in df.columns]
    with pl.Config(tbl_rows=5, fmt_str_lengths=80):
        print(df.select(cols_mostrar).head(5))

    log.info(f"\n📊 Resumen de presupuesto (columna 'p'):")
    if "p" in df.columns:
        df_p = df.with_columns(pl.col("p").cast(pl.Float64, strict=False).alias("p"))
        log.info(
            f"   Total: {df_p['p'].sum():,.2f}  |  "
            f"Promedio: {df_p['p'].mean():,.2f}  |  "
            f"Max: {df_p['p'].max():,.2f}"
        )


if __name__ == "__main__":
    main()