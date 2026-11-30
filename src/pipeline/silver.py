"""
Capa Silver: limpia, tipa y deduplica los datos de Bronze.
Resultado: un único Parquet consolidado y listo para análisis.
"""
from pathlib import Path
from datetime import datetime

import polars as pl

from config.settings import (
    BRONZE_DIR,
    SILVER_DIR,
    MAPA_TIPO_PROCESO,
)
from src.utils.logger import get_logger

log = get_logger("pipeline.silver")


def construir_silver() -> Path:
    """
    Lee todos los Parquet de Bronze, aplica transformaciones y guarda
    un único archivo en Silver.
    """
    # ---- 1. Localizar archivos de Bronze ----
    archivos = sorted(BRONZE_DIR.glob("*.parquet"))
    if not archivos:
        raise FileNotFoundError(f"No hay archivos Parquet en {BRONZE_DIR}")

    log.info(f"📥 Leyendo {len(archivos)} archivo(s) de Bronze…")

    # ---- 2. Leer y concatenar ----
    dfs = []
    for f in archivos:
        df = pl.read_parquet(f)
        dfs.append(df)
        log.info(f"   • {f.name}: {df.height} filas")

    df = pl.concat(dfs, how="diagonal_relaxed")
    log.info(f"   Total concatenado: {df.height} filas")

    # ---- 3. Renombrar columnas ----
    df = df.rename({
        "c": "codigo",
        "d": "objeto",
        "r": "entidad",
        "g": "estado",
        "s": "provincia_canton",
        "p": "presupuesto",
        "f": "fecha_publicacion",
        "i": "id_interno",
        "t": "tipo_proceso_codigo",
        "j": "tipo_compra",
        "_fecha_extraccion": "fecha_extraccion",
    })

    # ---- 4. Eliminar columnas técnicas (u, e, z, v) ----
    columnas_a_eliminar = [c for c in ("u", "e", "z", "v") if c in df.columns]
    if columnas_a_eliminar:
        df = df.drop(columnas_a_eliminar)
        log.info(f"   🗑️ Columnas eliminadas: {columnas_a_eliminar}")

    # ---- 5. Transformaciones ----
    log.info("   🔧 Aplicando transformaciones…")

    # 5.1 Limpiar textos largos
    df = df.with_columns([
        pl.col("objeto").str.replace_all(r"\s+", " ").str.strip_chars(),
        pl.col("entidad").str.replace_all(r"\s+", " ").str.strip_chars(),
    ])

    # 5.2 Dividir provincia_canton en dos columnas
    df = df.with_columns([
        pl.col("provincia_canton")
          .str.split_exact(" / ", 1)
          .struct.rename_fields(["provincia", "canton"])
          .alias("split_prov")
    ]).unnest("split_prov").drop("provincia_canton")

    # Limpiar posibles nulos en las nuevas columnas
    df = df.with_columns([
        pl.col("provincia").fill_null("").str.strip_chars().alias("provincia"),
        pl.col("canton").fill_null("").str.strip_chars().alias("canton"),
    ])

    # 5.3 Convertir presupuesto a Float64
    df = df.with_columns(
        pl.col("presupuesto")
          .cast(pl.Float64, strict=False)
          .fill_null(0.0)
          .alias("presupuesto")
    )

    # 5.4 Convertir fecha_publicacion a Datetime
    df = df.with_columns(
        pl.col("fecha_publicacion")
          .str.to_datetime("%Y-%m-%d %H:%M:%S", strict=False)
          .alias("fecha_publicacion")
    )

    # 5.5 Añadir tipo_proceso_nombre traducido
    df = df.with_columns(
        pl.col("tipo_proceso_codigo")
          .cast(pl.Utf8)
          .replace_strict(MAPA_TIPO_PROCESO, default=None)
          .alias("tipo_proceso_nombre")
    )
    # Si no está en el mapa, dejar "Tipo X (desconocido)"
    df = df.with_columns(
        pl.when(pl.col("tipo_proceso_nombre").is_null())
          .then(pl.format("Tipo {} (desconocido)", pl.col("tipo_proceso_codigo")))
          .otherwise(pl.col("tipo_proceso_nombre"))
          .alias("tipo_proceso_nombre")
    )

    # ---- 6. Deduplicar por codigo (quedarse con la fecha_extraccion MÁS RECIENTE) ----
    n_antes = df.height
    df = (
        df.sort("fecha_extraccion", descending=True)
          .unique(subset=["codigo"], keep="first")
    )
    log.info(f"   🔁 Deduplicación: {n_antes} → {df.height} filas "
             f"({n_antes - df.height} duplicados eliminados)")

    # ---- 7. Ordenar columnas de forma lógica ----
    orden_columnas = [
        "codigo", "objeto", "entidad", "estado",
        "tipo_proceso_codigo", "tipo_proceso_nombre", "tipo_compra",
        "provincia", "canton",
        "presupuesto", "fecha_publicacion",
        "id_interno", "fecha_extraccion",
    ]
    # Mantener solo las que existan
    orden_columnas = [c for c in orden_columnas if c in df.columns]
    df = df.select(orden_columnas)

    # ---- 8. Escribir Silver ----
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    out_path = SILVER_DIR / f"procesos_silver_{timestamp}.parquet"
    df.write_parquet(out_path)
    log.info(f"🥈 Silver: {df.height} filas × {df.width} columnas → {out_path.name}")

    return out_path