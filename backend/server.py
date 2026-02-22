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
    
    sqlite_path = ROOT / "data" / "chinook" / "Chinook_Sqlite.sqlite"
    
    try:
        # 1. Connect
        config = DatabaseConfig(db_type=DBType.SQLITE, database=str(sqlite_path))
        db_connector = DatabaseConnector(config)
        
        if db_connector.connect():
            print(f"SUCCESS: Sidecar auto-connected to: {sqlite_path}")
            
            # 2. Extract & Build KG
            extractor = SchemaExtractor(db_connector)
            schema_data = extractor.extract_full_schema()
            
            kg = SchemaKnowledgeGraph()
            kg.build_from_schema(schema_data)
            
            # Save outputs
            output_dir = ROOT / "backend" / "output" / "kg"
            kg.save_outputs(str(output_dir), name="current_schema")
            
            # 3. Initialize Agents
            table_selector = TableSelector(schema_data, mode="v1", kg=kg)
            llm_client = LLMFactory.get_client(provider="ollama", model="gemma3:latest")
            sql_executor = SQLExecutor(db_connector)
            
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
    """Dynamically connect to a database and rebuild the KG."""
    global db_connector, schema_data, kg, table_selector, sql_executor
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
        
        new_connector = DatabaseConnector(config)
        if new_connector.connect():
            if db_connector:
                db_connector.disconnect()
            
            db_connector = new_connector
            
            # Rebuild KG
            extractor = SchemaExtractor(db_connector)
            schema_data = extractor.extract_full_schema()
            
            kg = SchemaKnowledgeGraph()
            kg.build_from_schema(schema_data)
            
            # Save outputs
            output_dir = ROOT / "backend" / "output" / "kg"
            kg.save_outputs(str(output_dir), name="current_schema")
            
            # Update agents
            table_selector = TableSelector(schema_data, mode="v1", kg=kg)
            sql_executor = SQLExecutor(db_connector)
            
            return {"success": True, "message": "Connected successfully and KG rebuilt"}
        else:
            return {"success": False, "error": "Failed to establish connection."}
            
    except Exception as e:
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
    """Complete pipeline: NL Query -> Pruned Schema -> LLM -> SQL -> Results."""
    global table_selector, kg, llm_client, sql_executor
    
    question = payload.get("question")
    if not question:
        raise HTTPException(status_code=400, detail="No question provided")
        
    if not table_selector or not llm_client:
        raise HTTPException(status_code=503, detail="Agents not initialized")

    try:
        # 1. Prune Schema
        pruned = table_selector.get_pruned_schema(question, top_k=5)
        schema_tables = pruned.get("tables", {})
        
        # 2. Build Prompt
        # Simplified for now, can be improved with a dedicated PromptBuilder
        table_definitions = []
        for t_name, t_info in schema_tables.items():
            cols = [f"{c['name']} ({c['type']})" for c in t_info.get("columns", [])]
            table_definitions.append(f"Table: {t_name}\nColumns: {', '.join(cols)}")
            
        schema_str = "\n\n".join(table_definitions)
        
        join_hints = ""
        if pruned.get("join_sql_hints"):
            join_hints = "\nJoin instructions:\n" + "\n".join(pruned["join_sql_hints"])
            
        system_msg = "You are a SQL expert. Output ONLY valid SQL query. No implementation details. Use the provided schema exactly."
        user_prompt = f"Schema:\n{schema_str}{join_hints}\n\nQuestion: {question}\n\nSQL Query:"
        
        # 3. LLM Generate
        generated_sql = llm_client.generate(user_prompt, system_prompt=system_msg)
        cleaned_sql = generated_sql.replace("```sql", "").replace("```", "").strip()
        
        # 4. Execute
        result = sql_executor.execute(cleaned_sql)
        
        return {
            "success": True,
            "sql": cleaned_sql,
            "data": result["data"][:100], # Limit payload size
            "columns": result["columns"],
            "pruned_tables": list(schema_tables.keys()),
            "error": result.get("error")
        }
        
    except Exception as e:
        return {"success": False, "error": str(e)}

if __name__ == "__main__":
    # Launch uvicorn on a non-standard port to avoid conflicts
    uvicorn.run(app, host="127.0.0.1", port=8001)
