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
from backend.schema.extractor import SchemaExtractor
from backend.schema.knowledge_graph import SchemaKnowledgeGraph
from backend.agents.table_selector import TableSelector
from backend.agents.llm_client import LLMFactory
from backend.engine.executor import SQLExecutor

from contextlib import asynccontextmanager

# Global state
db_connector = None
schema_data = None
kg = None
table_selector = None
llm_client = None
sql_executor = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle events for database connection."""
    global db_connector, schema_data, kg, table_selector, llm_client, sql_executor
    
    print("Starting FastAPI Lifespan...")
    try:
        # Initialize agents that don't depend on a DB connection yet
        print("Initializing LLM Client...")
        llm_client = LLMFactory.get_client(provider="ollama", model="gemma3:latest")
        print("🤖 LLM Client initialized (Wait for DB connection to start querying)")
        
        # TableSelector will load model on demand when first connection is made
        pass
            
    except Exception as e:
        print(f"CRITICAL ERROR during lifespan startup: {e}")
        import traceback
        traceback.print_exc()
        # Optionally re-raise if you want the server to fail fast
        raise e
    
    yield
    
    # Teardown logic
    try:
        if db_connector:
            print("Disconnecting DB...")
            db_connector.disconnect()
            print("🔌 Sidecar disconnected.")
    except Exception as e:
        print(f"Error during shutdown: {e}")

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
    """Dynamically connect to a database and rebuild the KG."""
    global db_connector, schema_data, kg, table_selector, sql_executor
    print(f"\n--- Incoming Connection Request ---")
    print(f"Data: {config_data}")
    try:
        db_type_str = config_data.get("db_type", "sqlite").lower()
        db_type = DBType(db_type_str)
        
        config = DatabaseConfig(
            db_type=db_type,
            database=config_data.get("database"),
            host=config_data.get("host", "localhost"),
            port=config_data.get("port"),
            username=config_data.get("username"),
            password=config_data.get("password")
        )
        
        print(f"Attempting to connect to {db_type}...")
        new_connector = DatabaseConnector(config)
        if new_connector.connect():
            print("Connection successful!")
            if db_connector:
                db_connector.disconnect()
            
            db_connector = new_connector
            
            # Rebuild KG
            print("Rebuilding Knowledge Graph...")
            extractor = SchemaExtractor(db_connector)
            schema_data = extractor.extract_full_schema()
            
            kg = SchemaKnowledgeGraph()
            kg.build_from_schema(schema_data)
            
            # Save outputs
            output_dir = ROOT / "backend" / "output" / "kg"
            kg.save_outputs(str(output_dir), name="current_schema")
            print(f"KG saved to {output_dir}")
            
            # Update agents
            # Use 'v2' mode by default now for better accuracy
            print(f"Initializing TableSelector in V2 mode...")
            table_selector = TableSelector(schema_data, mode="v2", kg=kg)
            sql_executor = SQLExecutor(db_connector)
            
            print(f"Schema data keys: {list(schema_data['tables'].keys())}")
            print("All agents updated. Ready.\n")
            return {"success": True, "message": "Connected successfully and KG rebuilt"}
        else:
            print("Connection failed at the connector level.\n")
            return {"success": False, "error": "Failed to establish connection. Check your credentials or file path."}
            
    except Exception as e:
        print(f"ERROR: {str(e)}\n")
        return {"success": False, "error": str(e)}

@app.get("/db/schema/graph")
def get_schema_graph():
    """Return the Knowledge Graph structure (JSON) for the frontend."""
    global kg
    if not kg:
        raise HTTPException(status_code=404, detail="KG not initialized")
    return kg.export_to_json()

@app.post("/query")
async def process_query(payload: dict):
    """Pruning Pipeline: NL Query -> Identified Tables via KG."""
    global table_selector, kg
    
    question = payload.get("question")
    if not question:
        raise HTTPException(status_code=400, detail="No question provided")
        
    print(f"\n[QUERY] Mapping request: '{question}'")
    
    if not table_selector:
        print("[ERROR] TableSelector not initialized.")
        raise HTTPException(status_code=503, detail="Database not connected")

    try:
        # 1. Prune Schema (The core logic for this phase)
        print("[DEBUG] Pruning schema via Knowledge Graph...")
        pruned = table_selector.get_pruned_schema(question, top_k=5)
        schema_tables = pruned.get("tables", {})
        relevant_tables = list(schema_tables.keys())
        
        print(f"--- Mapping Success ---")
        print(f"Question: {question}")
        print(f"Identified Tables: {relevant_tables}")
        print(f"------------------------\n")

        return {
            "success": True,
            "relevant_tables": relevant_tables,
            "message": "Mapping completed using Knowledge Graph"
        }
        
    except Exception as e:
        print(f"ERROR during mapping: {str(e)}\n")
        return {"success": False, "error": str(e)}
        
    except Exception as e:
        return {"success": False, "error": str(e)}

if __name__ == "__main__":
    # Launch uvicorn on a non-standard port to avoid conflicts
    uvicorn.run(app, host="127.0.0.1", port=8001)
