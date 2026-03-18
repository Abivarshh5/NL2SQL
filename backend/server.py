# backend/server.py

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
import os
import sys
import asyncio
import time
import logging
from typing import Optional
from pathlib import Path

# Setup basic logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger(__name__)

# Fix import path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.config import DatabaseConfig, DBType
from backend.engine.query_context import QueryContext

app = FastAPI(title="Text-to-SQL Sidecar API")

# Enable CORS for the Electron frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ctx: Optional[QueryContext] = None

class QueryRequest(BaseModel):
    question: str

class QueryResponse(BaseModel):
    success: bool
    sql: Optional[str] = None
    results: Optional[list] = None
    error: Optional[str] = None
    relevant_tables: Optional[list] = None
    message: Optional[str] = None

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.get("/db/status")
def get_db_status():
    is_ready = ctx is not None and ctx._initialized
    return {
        "status": "ready" if is_ready else "loading",
        "connected": ctx is not None and ctx.engine is not None,
        "ready": is_ready,
        "error": None
    }

def background_init(config: DatabaseConfig, auto_limit: bool):
    global ctx
    try:
        new_ctx = QueryContext(config, use_history=True, history_limit=3, auto_limit=auto_limit)
        new_ctx.initialize()
        ctx = new_ctx
        print("[BG-INIT] Initialization complete. All agents ready.\n")
    except Exception as e:
        print(f"[BG-INIT] ERROR: {e}")
        import traceback
        traceback.print_exc()

@app.post("/db/connect")
async def connect_db(config_data: dict, background_tasks: BackgroundTasks):
    global ctx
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
        
        # Test connection before long init
        from backend.db.connector import DatabaseConnector
        test_conn = DatabaseConnector(config)
        if test_conn.connect():
            # Set uninitialized ctx so status knows we are working
            auto_limit = bool(config_data.get("auto_limit", True))
            ctx = QueryContext(config, use_history=True, history_limit=3, auto_limit=auto_limit)
            background_tasks.add_task(background_init, config, auto_limit)
            return {"success": True, "message": "Connected! Initializing in background."}
        else:
            return {"success": False, "error": "Connection failed."}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.get("/db/schema/graph")
def get_schema_graph():
    global ctx
    if not ctx or not ctx.kg:
        raise HTTPException(status_code=404, detail="KG not initialized")
    return ctx.kg.export_to_json()

@app.post("/query", response_model=QueryResponse)
async def process_query(payload: QueryRequest):
    global ctx
    start_total = time.time()
    if not payload.question:
        raise HTTPException(status_code=400, detail="No question provided")
        
    if not ctx or not ctx._initialized:
        raise HTTPException(status_code=503, detail="System is still initializing. Please wait a few seconds.")

    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, ctx.answer_query, payload.question)
    
    total_time = time.time() - start_total
    logger.info(f"Total request time: {total_time:.2f} seconds")
    
    return QueryResponse(
        success=result.get("error") is None,
        sql=result.get("sql"),
        results=result.get("results"),
        error=result.get("error"),
        relevant_tables=result.get("relevant_tables", []), 
        message="SQL generated successfully" if not result.get("error") else "Failed to generate SQL"
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.server:app", host="0.0.0.0", port=8001, reload=True)
