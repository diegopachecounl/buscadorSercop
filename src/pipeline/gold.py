"""
Capa Gold: carga el dataset de Silver en DuckDB y genera:
  - Tabla maestra `procesos` (con url_detalle precalculada)
  - 5 tablas de resumen: entidades, tipo_proceso, provincia, mes, estado
  - Vistas SQL de conveniencia
"""
from datetime import datetime
from pathlib import Path

import duckdb
import polars as pl

from config.settings import (
    DB_PATH,
    SILVER_DIR,
    URL_DETALLE_TEMPLATE,
)
from src.utils.logger import get_logger

log = get_logger("pipeline.gold")


def _ultimo_silver() -> Path:
    """Devuelve el Parquet de Silver más reciente."""
    archivos = sorted(SILVER_DIR.glob("*.parquet"))
    if not archivos:
        raise FileNotFoundError(f"No hay archivos Parquet en {SILVER_DIR}")
    return archivos[-1]


def _preparar_procesos(silver_path: Path) -> pl.DataFrame:
    """Lee Silver, añade url_detalle y devuelve un DataFrame listo para DuckDB."""
    log.info(f"📥 Leyendo Silver: {silver_path.name}")
    df = pl.read_parquet(silver_path)

    # Añadir url_detalle precalculada
    df = df.with_columns(
        pl.format(
            URL_DETALLE_TEMPLATE.replace("{id_interno}", "{}"),
            pl.col("id_interno"),
        ).alias("url_detalle")
    )

    log.info(f"   → {df.height} filas × {df.width} columnas (con url_detalle)")
    return df


def _crear_tablas_gold(con: duckdb.DuckDBPyConnection):
    """Crea las 5 tablas de resumen en DuckDB."""
    log.info("   🔧 Creando tablas Gold…")

    # ---------- 1. Resumen por entidad ----------
    con.execute("""
        CREATE OR REPLACE TABLE gold_resumen_entidades AS
        SELECT
            entidad,
            COUNT(*)                            AS num_procesos,
            ROUND(SUM(presupuesto), 2)          AS presupuesto_total,
            ROUND(AVG(presupuesto), 2)          AS presupuesto_promedio,
            ROUND(MAX(presupuesto), 2)          AS presupuesto_maximo,
            MIN(fecha_publicacion)              AS primera_publicacion,
            MAX(fecha_publicacion)              AS ultima_publicacion
        FROM procesos
        WHERE entidad IS NOT NULL AND entidad != ''
        GROUP BY entidad
        ORDER BY presupuesto_total DESC NULLS LAST
    """)

    # ---------- 2. Resumen por tipo de proceso ----------
    con.execute("""
        CREATE OR REPLACE TABLE gold_resumen_tipo_proceso AS
        SELECT
            tipo_proceso_codigo,
            tipo_proceso_nombre,
            COUNT(*)                                            AS num_procesos,
            ROUND(SUM(presupuesto), 2)                          AS presupuesto_total,
            ROUND(AVG(presupuesto), 2)                          AS presupuesto_promedio,
            SUM(CASE WHEN estado = 'Desierta'   THEN 1 ELSE 0 END) AS num_desiertos,
            SUM(CASE WHEN estado = 'Cancelado'  THEN 1 ELSE 0 END) AS num_cancelados,
            SUM(CASE WHEN estado = 'Adjudicada' THEN 1 ELSE 0 END) AS num_adjudicados,
            ROUND(100.0 * SUM(CASE WHEN estado = 'Desierta' THEN 1 ELSE 0 END)
                  / COUNT(*), 2)                                AS pct_desiertos,
            ROUND(100.0 * SUM(CASE WHEN estado = 'Cancelado' THEN 1 ELSE 0 END)
                  / COUNT(*), 2)                                AS pct_cancelados
        FROM procesos
        GROUP BY tipo_proceso_codigo, tipo_proceso_nombre
        ORDER BY num_procesos DESC
    """)

    # ---------- 3. Resumen por provincia ----------
    con.execute("""
        CREATE OR REPLACE TABLE gold_resumen_provincia AS
        SELECT
            provincia,
            COUNT(*)                            AS num_procesos,
            ROUND(SUM(presupuesto), 2)          AS presupuesto_total,
            ROUND(AVG(presupuesto), 2)          AS presupuesto_promedio,
            COUNT(DISTINCT entidad)             AS num_entidades,
            COUNT(DISTINCT canton)              AS num_cantones
        FROM procesos
        WHERE provincia IS NOT NULL AND provincia != ''
        GROUP BY provincia
        ORDER BY presupuesto_total DESC NULLS LAST
    """)

    # ---------- 4. Evolución mensual ----------
    con.execute("""
        CREATE OR REPLACE TABLE gold_evolucion_mensual AS
        SELECT
            date_trunc('month', fecha_publicacion)::DATE  AS mes,
            COUNT(*)                                       AS num_procesos,
            ROUND(SUM(presupuesto), 2)                     AS presupuesto_total,
            ROUND(AVG(presupuesto), 2)                     AS presupuesto_promedio,
            SUM(CASE WHEN estado = 'Adjudicada' THEN 1 ELSE 0 END) AS num_adjudicados,
            SUM(CASE WHEN estado = 'Desierta'   THEN 1 ELSE 0 END) AS num_desiertos,
            SUM(CASE WHEN estado = 'Cancelado'  THEN 1 ELSE 0 END) AS num_cancelados
        FROM procesos
        WHERE fecha_publicacion IS NOT NULL
        GROUP BY mes
        ORDER BY mes
    """)

    # ---------- 5. Resumen por estado ----------
    con.execute("""
        CREATE OR REPLACE TABLE gold_resumen_estados AS
        SELECT
            estado,
            COUNT(*)                                            AS num_procesos,
            ROUND(SUM(presupuesto), 2)                          AS presupuesto_total,
            ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM procesos), 2) AS pct_del_total
        FROM procesos
        GROUP BY estado
        ORDER BY num_procesos DESC
    """)

    # ---------- Vistas de conveniencia ----------
    con.execute("""
        CREATE OR REPLACE VIEW v_procesos_por_anio AS
        SELECT
            EXTRACT(YEAR FROM fecha_publicacion)::INT AS anio,
            COUNT(*)                                   AS num_procesos,
            ROUND(SUM(presupuesto), 2)                 AS presupuesto_total
        FROM procesos
        WHERE fecha_publicacion IS NOT NULL
        GROUP BY anio
        ORDER BY anio
    """)

    log.info("   ✅ 5 tablas Gold + 1 vista creadas")


def construir_gold() -> Path:
    """
    Construye la base de datos DuckDB desde el Silver más reciente.
    Reemplaza la BD entera si ya existía.
    """
    silver_path = _ultimo_silver()
    df = _preparar_procesos(silver_path)

    # Si la BD ya existe, la borramos para recarga limpia
    if DB_PATH.exists():
        log.info(f"🗑️  Borrando BD anterior: {DB_PATH.name}")
        DB_PATH.unlink()

    log.info(f"🗄️  Creando BD DuckDB: {DB_PATH.name}")
    con = duckdb.connect(str(DB_PATH))

    try:
        # Registrar el DataFrame de Polars como vista temporal
        con.register("_df_procesos", df)
        con.execute("CREATE TABLE procesos AS SELECT * FROM _df_procesos")

        # Crear tablas Gold
        _crear_tablas_gold(con)

        # Resumen en consola
        n = con.execute("SELECT COUNT(*) FROM procesos").fetchone()[0]
        log.info(f"🥇 Gold listo: tabla 'procesos' con {n} filas")
        log.info(f"   📊 Tablas: gold_resumen_entidades, gold_resumen_tipo_proceso,")
        log.info(f"              gold_resumen_provincia, gold_evolucion_mensual,")
        log.info(f"              gold_resumen_estados")
        log.info(f"   👁️  Vista:  v_procesos_por_anio")
    finally:
        con.close()

    return DB_PATH