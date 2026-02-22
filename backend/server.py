# backend/server.py

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
import os
import sys
from pathlib import Path

# Fix import path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.connector import DatabaseConnector
from backend.db.config import DatabaseConfig, DBType

from contextlib import asynccontextmanager

# Global state for DB connection
db_connector = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle events for database connection."""
    global db_connector
    sqlite_path = ROOT / "data" / "chinook" / "Chinook_Sqlite.sqlite"
    
    try:
        config = DatabaseConfig(db_type=DBType.SQLITE, database=str(sqlite_path))
        db_connector = DatabaseConnector(config)
        
        if db_connector.connect():
            print(f"SUCCESS: Sidecar auto-connected to: {sqlite_path}")
        else:
            print(f"ERROR: Sidecar failed to connect to: {sqlite_path}")
    except Exception as e:
        print(f"WARNING: Exception during sidecar startup connection: {e}")
        
    yield
    
    # Teardown logic
    if db_connector:
        db_connector.disconnect()
        print("🔌 Sidecar disconnected.")

app = FastAPI(title="Text-to-SQL Sidecar API", lifespan=lifespan)

# Enable CORS for the Electron frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.get("/db/status")
def get_db_status():
    """Check if the database is currently connected."""
    global db_connector
    # DatabaseConnector uses 'engine', not 'connection'
    if db_connector and db_connector.engine:
        return {"connected": True}
    return {"connected": False}

@app.post("/db/connect")
async def connect_db(config_data: dict):
    """Dynamically connect to a database."""
    global db_connector
    try:
        # Map db_type string to Enum
        db_type_str = config_data.get("db_type", "sqlite").lower()
        db_type = DBType(db_type_str)
        
        # Create config object
        config = DatabaseConfig(
            db_type=db_type,
            database=config_data.get("database"),
            host=config_data.get("host", "localhost"),
            port=config_data.get("port"),
            username=config_data.get("username"),
            password=config_data.get("password")
        )
        
        # Instantiate and connect
        new_connector = DatabaseConnector(config)
        if new_connector.connect():
            # If successful, replace the global connector
            if db_connector:
                db_connector.disconnect()
            db_connector = new_connector
            return {"success": True, "message": "Connected successfully"}
        else:
            return {"success": False, "error": "Failed to establish connection. Check credentials."}
            
    except Exception as e:
        return {"success": False, "error": str(e)}

if __name__ == "__main__":
    # Launch uvicorn on a non-standard port to avoid conflicts
    uvicorn.run(app, host="127.0.0.1", port=8001)
