# backend/db/config.py

from dataclasses import dataclass
from enum import Enum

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
        if self.db_type == DBType.SQLITE:
            return f"sqlite:///{self.database}"
        elif self.db_type == DBType.POSTGRESQL:
            return (
                f"postgresql://{self.username}:{self.password}"
                f"@{self.host}:{self.port or 5432}/{self.database}"
            )
        elif self.db_type == DBType.MYSQL:
            return (
                f"mysql+mysqlconnector://{self.username}:{self.password}"
                f"@{self.host}:{self.port or 3306}/{self.database}"
            )