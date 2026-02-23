# backend/server.py

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
import os
import sys
import json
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
is_ready = False  # Track if KG/Agents are fully initialized
init_error = None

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
    """Check if the database is currently connected and if agents are ready."""
    global db_connector, is_ready, init_error
    status = {
        "connected": db_connector is not None and db_connector.engine is not None,
        "ready": is_ready,
        "error": init_error
    }
    return status

def background_init(connector):
    """Heavy initialization logic run in a background thread."""
    global db_connector, schema_data, kg, table_selector, sql_executor, is_ready, init_error
    try:
        is_ready = False
        init_error = None
        
        # 1. Extract Schema
        print("[BG-INIT] Extracting full schema...")
        extractor = SchemaExtractor(connector)
        schema_data = extractor.extract_full_schema()
        
        # 2. Rebuild KG
        print("[BG-INIT] Building Knowledge Graph...")
        kg = SchemaKnowledgeGraph()
        kg.build_from_schema(schema_data)
        
        # 3. Save outputs
        output_dir = ROOT / "backend" / "output" / "kg"
        kg.save_outputs(str(output_dir), name="current_schema")
        
        # 4. Initialize TableSelector (Heavy embedding generation here)
        print("[BG-INIT] Initializing TableSelector (generating embeddings)...")
        table_selector = TableSelector(schema_data, mode="v2", kg=kg)
        sql_executor = SQLExecutor(connector)
        
        is_ready = True
        print("[BG-INIT] Initialization complete. All agents ready.\n")
    except Exception as e:
        init_error = str(e)
        print(f"[BG-INIT] ERROR: {e}")
        import traceback
        traceback.print_exc()

@app.post("/db/connect")
async def connect_db(config_data: dict, background_tasks: BackgroundTasks):
    """Dynamically connect to a database and start background initialization."""
    global db_connector, is_ready
    print(f"\n--- Incoming Connection Request ---")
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
            print("Connection successful! Handing off to background initialization...")
            
            if db_connector:
                db_connector.disconnect()
            
            db_connector = new_connector
            is_ready = False # Reset ready status for the new connection
            
            # Start heavy lifting in background
            background_tasks.add_task(background_init, db_connector)
            
            return {"success": True, "message": "Connected! Initializing Knowledge Graph in background."}
        else:
            return {"success": False, "error": "Connection failed. Check credentials or path."}
            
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
    """Pipeline: NL Query -> KG Pruning -> LLM SQL Generation."""
    global table_selector, kg, llm_client
    
    question = payload.get("question")
    if not question:
        raise HTTPException(status_code=400, detail="No question provided")
        
    print(f"\n[QUERY] LLM Request: '{question}'")
    
    if not table_selector or not llm_client or not is_ready:
        print("[ERROR] Agents not initialized or still building KG.")
        raise HTTPException(status_code=503, detail="System is still building Knowledge Graph. Please wait a few seconds.")

    try:
        # 1. Prune Schema via Knowledge Graph
        print("[DEBUG] Pruning schema via Knowledge Graph...")
        pruned = table_selector.get_pruned_schema(question, top_k=5)
        schema_tables = pruned.get("tables", {})
        relevant_tables = list(schema_tables.keys())
        
        # 2. Save Pruned Schema to JSON (as requested)
        output_dir = ROOT / "backend" / "output" / "kg"
        output_dir.mkdir(parents=True, exist_ok=True)
        pruned_path = output_dir / "pruned_schema.json"
        with open(pruned_path, "w") as f:
            json.dump(pruned, f, indent=2)
        print(f"[DEBUG] Pruned schema saved to {pruned_path}")

        # 3. Build Prompt for LLM
        table_definitions = []
        for t_name, t_info in schema_tables.items():
            cols = [f"{c['name']} ({c['type']})" for c in t_info.get("columns", [])]
            table_definitions.append(f"Table: {t_name}\nColumns: {', '.join(cols)}")
            
        schema_str = "\n\n".join(table_definitions)
        
        join_hints = ""
        if pruned.get("join_sql_hints"):
            join_hints = "\nJoin instructions:\n" + "\n".join(pruned["join_sql_hints"])
            
        system_msg = "You are a SQL expert. Output ONLY valid SQL query. No implementation details. Use the provided schema exactly."
        user_prompt = f"Schema Structure:\n{schema_str}{join_hints}\n\nQuestion: {question}\n\nSQL Query:"
        
        # 4. Generate SQL via LLM
        print("[DEBUG] Calling LLM (gemma3)...")
        generated_sql = llm_client.generate(user_prompt, system_prompt=system_msg)
        cleaned_sql = generated_sql.replace("```sql", "").replace("```", "").strip()
        
        print(f"--- Generation Success ---")
        print(f"Question: {question}")
        print(f"Relevant Tables: {relevant_tables}")
        print(f"Generated SQL: {cleaned_sql[:100]}...")
        print(f"------------------------\n")

        return {
            "success": True,
            "sql": cleaned_sql,
            "relevant_tables": relevant_tables,
            "message": "SQL generated successfully"
        }
        
    except Exception as e:
        print(f"ERROR: {str(e)}\n")
        return {"success": False, "error": str(e)}

if __name__ == "__main__":
    # Launch uvicorn on a non-standard port to avoid conflicts
    uvicorn.run(app, host="127.0.0.1", port=8001)
