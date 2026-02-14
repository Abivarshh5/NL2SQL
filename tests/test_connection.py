# tests/test_connection.py

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.connector import DatabaseConnector
from backend.db.config import DatabaseConfig, DBType


def _prompt_db_type() -> DBType:
    raw = input("Choose DB type (sqlite/postgresql/mysql): ").strip().lower()
    if raw in ("sqlite", "sqlite3"):
        return DBType.SQLITE
    if raw in ("postgres", "postgresql", "psql"):
        return DBType.POSTGRESQL
    if raw in ("mysql", "mariadb"):
        return DBType.MYSQL
    raise ValueError("Unsupported DB type. Use sqlite, postgresql, or mysql.")


def _prompt_config() -> DatabaseConfig:
    db_type = _prompt_db_type()
    if db_type == DBType.SQLITE:
        database = input("SQLite file path (absolute or relative to project root): ").strip().strip('"').strip("'")
        db_path = Path(database)
        if not db_path.is_absolute():
            db_path = ROOT / db_path
        if not db_path.exists():
            raise FileNotFoundError(f"SQLite file not found: {db_path}")
        return DatabaseConfig(db_type=db_type, database=str(db_path))

    database = input("Database name: ").strip()
    host = input("Host (default: localhost): ").strip() or "localhost"
    port_raw = input("Port (optional): ").strip()
    port = int(port_raw) if port_raw else None
    username = input("Username: ").strip()
    password = input("Password: ").strip()
    return DatabaseConfig(
        db_type=db_type,
        database=database,
        host=host,
        port=port,
        username=username,
        password=password,
    )


config = _prompt_config()
connector = DatabaseConnector(config)
if not connector.connect():
    raise SystemExit("Failed to connect. Check your connection details and try again.")

# verify we can query
if config.db_type == DBType.SQLITE:
    query = "SELECT name FROM sqlite_master WHERE type='table'"
elif config.db_type == DBType.POSTGRESQL:
    query = "SELECT table_name AS name FROM information_schema.tables WHERE table_schema='public'"
else:
    query = "SELECT table_name AS name FROM information_schema.tables WHERE table_schema = DATABASE()"

results = connector.execute_query(query)
print("Tables found:", results)

connector.disconnect()