"""
Capa Bronze: guarda los datos crudos del SERCOP sin transformarlos.
Un archivo Parquet + un CSV gemelo por cada consulta realizada.
"""
from datetime import datetime
from pathlib import Path

import polars as pl

from config.settings import BRONZE_DIR
from src.utils.logger import get_logger

log = get_logger("pipeline.bronze")


def _sanitizar_fecha(fecha: str) -> str:
    """Convierte '2026-11-18' → '2026-11-18' (sin cambios). Solo por claridad."""
    return fecha.replace("/", "-").replace(" ", "_")


def guardar_bronze(
    registros: list[dict],
    tipo: str,
    f_ini: str,
    f_fin: str,
    fecha_extraccion: datetime | None = None,
) -> Path | None:
    """
    Guarda una lista de registros crudos en la capa Bronze.

    - Si `registros` está vacío, no crea archivo y devuelve None.
    - Crea un .parquet (para el pipeline) y un .csv (para inspección manual).
    - Añade la columna `_fecha_extraccion` a cada fila.

    Devuelve la ruta del archivo .parquet creado.
    """
    if not registros:
        log.warning("⚠️ 0 registros: no se crea archivo en Bronze.")
        return None

    fecha_extraccion = fecha_extraccion or datetime.now()
    ts_ext = fecha_extraccion.strftime("%Y-%m-%d_%H-%M-%S")

    tipo_str = tipo if tipo else "TODOS"
    nombre_base = (
        f"{ts_ext}__{_sanitizar_fecha(f_ini)}_a_{_sanitizar_fecha(f_fin)}"
        f"__tipo-{tipo_str}"
    )

    # ---- 1. Construir DataFrame ----
    df = pl.DataFrame(registros)

    # Añadir columna de auditoría
    df = df.with_columns(
        pl.lit(fecha_extraccion.isoformat(sep=" ", timespec="seconds"))
          .alias("_fecha_extraccion")
    )

    # Limpiar textos largos (objeto, entidad) para que el CSV sea más legible
    for col in ("d", "r"):
        if col in df.columns:
            df = df.with_columns(
                pl.col(col)
                  .str.replace_all(r"\s+", " ")
                  .str.strip_chars()
                  .alias(col)
            )

    # ---- 2. Guardar Parquet ----
    parquet_path = BRONZE_DIR / f"{nombre_base}.parquet"
    df.write_parquet(parquet_path)
    log.info(f"🥉 Bronze Parquet: {len(df)} filas → {parquet_path.name}")

    # ---- 3. Guardar CSV gemelo ----
    csv_path = BRONZE_DIR / f"{nombre_base}.csv"
    df.write_csv(csv_path, separator=";")
    log.info(f"📄 Bronze CSV:     {len(df)} filas → {csv_path.name}")

    return parquet_path