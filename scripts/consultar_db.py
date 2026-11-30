"""
CLI para consultar la base de datos DuckDB desde la terminal.
Uso:
    python -m scripts.consultar_db "SELECT * FROM gold_resumen_entidades LIMIT 5"
    python -m scripts.consultar_db --tablas
    python -m scripts.consultar_db --schema procesos
    python -m scripts.consultar_db --interactivo
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import duckdb
from config.settings import DB_PATH
from src.utils.logger import get_logger

log = get_logger("scripts.consultar_db")


def _conectar() -> duckdb.DuckDBPyConnection:
    if not DB_PATH.exists():
        log.error(f"❌ No existe la BD {DB_PATH}. Ejecuta primero: python -m scripts.run_gold")
        sys.exit(1)
    return duckdb.connect(str(DB_PATH), read_only=True)


def listar_tablas():
    con = _conectar()
    try:
        filas = con.execute("""
            SELECT table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = 'main'
            ORDER BY table_type, table_name
        """).fetchall()
        print(f"\n📋 Tablas y vistas en {DB_PATH.name}:")
        for nombre, tipo in filas:
            emoji = "📊" if tipo == "BASE TABLE" else "👁️"
            print(f"   {emoji} [{tipo:12s}] {nombre}")
    finally:
        con.close()


def mostrar_schema(tabla: str):
    con = _conectar()
    try:
        filas = con.execute(f"DESCRIBE {tabla}").fetchall()
        print(f"\n🔎 Esquema de '{tabla}':")
        for col, tipo, *_ in filas:
            print(f"   {col:25s} → {tipo}")
    finally:
        con.close()


def ejecutar_sql(sql: str):
    con = _conectar()
    try:
        df = con.execute(sql).fetchdf()
        if df.empty:
            print("(Sin resultados)")
            return
        # Formato tabular legible
        print()
        with __import__("pandas").option_context(
            "display.max_columns", None,
            "display.width", 200,
            "display.max_colwidth", 60,
        ):
            print(df.to_string(index=False))
        print(f"\n({len(df)} filas)")
    except Exception as e:
        log.error(f"❌ Error en SQL: {e}")
    finally:
        con.close()


def modo_interactivo():
    print("🔁 Modo interactivo. Escribe SQL y Enter. 'exit' para salir.\n")
    con = _conectar()
    try:
        while True:
            try:
                sql = input("duckdb> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if sql.lower() in ("exit", "quit", "\\q"):
                break
            if not sql:
                continue
            try:
                df = con.execute(sql).fetchdf()
                print(df.to_string(index=False) if not df.empty else "(Sin resultados)")
                print()
            except Exception as e:
                print(f"❌ {e}\n")
    finally:
        con.close()


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return

    if args[0] == "--tablas":
        listar_tablas()
    elif args[0] == "--schema" and len(args) >= 2:
        mostrar_schema(args[1])
    elif args[0] == "--interactivo":
        modo_interactivo()
    else:
        sql = " ".join(args)
        ejecutar_sql(sql)


if __name__ == "__main__":
    main()