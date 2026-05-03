# backend/db/connector.py

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from .config import DatabaseConfig

class DatabaseConnector:
    """
    Unified database connector that abstracts
    connection logic across SQLite, PostgreSQL, MySQL.
    """

    def __init__(self, config: DatabaseConfig):
        self.config = config
        self.engine: Engine = None

    def connect(self) -> bool:
        """Establish connection and verify it works."""
        try:
            connection_string = self.config.get_connection_string()
            self.engine = create_engine(
                connection_string,
                echo=False  # set True for debugging
            )
            # verify connection actually works
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            print(f"Connected to {self.config.db_type.value} "
                  f"database: {self.config.database}")
            return True
        except Exception as e:
            error_msg = str(e)
            if "unable to open database file" in error_msg and "sqlite" in connection_string:
                print(f"Connection failed: {error_msg}")
                print("Tip: Check if the path is correct and the directory exists. Ensure there are no quotes around your path.")
            else:
                print(f"Connection failed: {e}")
            return False

    def get_inspector(self):
        """Return SQLAlchemy inspector for schema extraction."""
        if not self.engine:
            raise RuntimeError("Not connected. Call connect() first.")
        return inspect(self.engine)

    def execute_query(self, query: str) -> list:
        """Execute read-only SQL and return results."""
        # safety check — only allow SELECT
        if not query.strip().upper().startswith("SELECT"):
            raise ValueError("Only SELECT queries are permitted.")
        with self.engine.connect() as conn:
            result = conn.execute(text(query))
            columns = list(result.keys())
            rows = [dict(zip(columns, row)) for row in result.fetchall()]
            return rows

    def disconnect(self):
        """Close engine and release resources."""
        if self.engine:
            self.engine.dispose()
            self.engine = None