# backend/db/config.py

from dataclasses import dataclass
from enum import Enum
from urllib.parse import quote_plus
import os
from pathlib import Path

class DBType(Enum):
    SQLITE = "sqlite"
    POSTGRESQL = "postgresql"
    MYSQL = "mysql"

@dataclass
class DatabaseConfig:
    db_type: DBType
    database: str  # path for SQLite, db name for others
    host: str = "localhost"
    port: int = None
    username: str = None
    password: str = None

    def get_connection_string(self) -> str:
        # Quote credentials to handle special characters like '@'
        user = quote_plus(self.username) if self.username else ""
        pwd = quote_plus(self.password) if self.password else ""

        if self.db_type == DBType.SQLITE:
            # Clean up the path (remove quotes, normalize)
            clean_db = self.database.strip().strip("'").strip('"')
            # Convert to absolute path and use forward slashes for SQLAlchemy
            abs_path = os.path.abspath(clean_db)
            if os.name == 'nt':
                abs_path = abs_path.replace('\\', '/')
            return f"sqlite:///{abs_path}"
        elif self.db_type == DBType.POSTGRESQL:
            return (
                f"postgresql://{user}:{pwd}"
                f"@{self.host}:{self.port or 5432}/{self.database}"
            )
        elif self.db_type == DBType.MYSQL:
            return (
                f"mysql+mysqlconnector://{user}:{pwd}"
                f"@{self.host}:{self.port or 3306}/{self.database}"
            )