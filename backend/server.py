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

# Load environment variables from .env file
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1].parent / ".env")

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
from backend.engine.visualization_agent import visualize_sql_result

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
    use_history: bool = False
    history_limit: int = 3
    auto_limit: bool = True

class QueryResponse(BaseModel):
    success: bool
    sql: Optional[str] = None
    results: Optional[list] = None
    error: Optional[str] = None
    relevant_tables: Optional[list] = None
    message: Optional[str] = None
    chart_type: Optional[str] = None
    chart_data: Optional[dict] = None
    explanation: Optional[str] = None
    column_types: Optional[dict] = None  # {col_name: "numeric"|"categorical"|"time"}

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

@app.get("/suggest-values")
async def suggest_values(question: str):
    """Get value suggestions for user query (autocomplete/fuzzy matching)."""
    global ctx
    if not question or not question.strip():
        raise HTTPException(status_code=400, detail="No question provided")
    
    if not ctx or not ctx._initialized:
        raise HTTPException(status_code=503, detail="System is still initializing. Please wait a few seconds.")
    
    if not ctx.value_indexer:
        return {"suggestions": {}, "message": "Value indexer not available"}
    
    suggestions = ctx.value_indexer.suggest_values(question)
    return {"suggestions": suggestions}

@app.post("/query", response_model=QueryResponse)
async def process_query(payload: QueryRequest):
    global ctx
    start_total = time.time()
    if not payload.question:
        raise HTTPException(status_code=400, detail="No question provided")
        
    if not ctx or not ctx._initialized:
        raise HTTPException(status_code=503, detail="System is still initializing. Please wait a few seconds.")

    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        None,
        lambda: ctx.answer_query(
            payload.question,
            use_history=payload.use_history,
            history_limit=payload.history_limit,
            auto_limit=payload.auto_limit,
        ),
    )

    # Helper to convert numpy types to native Python for JSON serialization
    def sanitize_for_json(obj):
        import numpy as np
        if isinstance(obj, dict):
            return {k: sanitize_for_json(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [sanitize_for_json(v) for v in obj]
        elif isinstance(obj, (np.integer,)):
            return int(obj)
        elif isinstance(obj, (np.floating,)):
            return float(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        return obj

    # Generate visualization if results are present
    viz_data = {"chart_type": "table", "chart_data": None, "explanation": None}
    if result.get("results") and not result.get("error"):
        try:
            if result['results']:
                columns = list(result['results'][0].keys())
                rows = [list(r.values()) for r in result['results']]
                viz_result = visualize_sql_result(columns, rows)
                chart_data = sanitize_for_json(viz_result.get("chart_data", {}))
                viz_data = {
                    "chart_type": viz_result.get("chart_type", "table"),
                    "chart_data": chart_data,
                    "explanation": viz_result.get("explanation", "")
                }
                print(f"[VIZ] chart_type={viz_data['chart_type']}, chart_data_keys={list(chart_data.keys()) if chart_data else 'None'}")
        except Exception as e:
            import traceback
            print(f"[VIZ] Visualization error: {e}")
            traceback.print_exc()

    # Compute column types for the frontend explorer
    column_types = None
    if result.get("results") and not result.get("error") and result["results"]:
        _TIME_KW = {"year","date","month","time","day","quarter","week","period","timestamp","datetime","created","updated"}
        col_types = {}
        first_row = result["results"][0]
        for col_name in first_row.keys():
            # Check time heuristic first
            if any(kw in col_name.lower() for kw in _TIME_KW):
                col_types[col_name] = "time"
            else:
                # Sample values to determine type
                numeric_count = 0
                sample_size = min(len(result["results"]), 20)
                for row in result["results"][:sample_size]:
                    val = row.get(col_name)
                    if val is not None:
                        try:
                            float(val)
                            numeric_count += 1
                        except (ValueError, TypeError):
                            pass
                col_types[col_name] = "numeric" if numeric_count > sample_size * 0.5 else "categorical"
        column_types = col_types
    
    total_time = time.time() - start_total
    logger.info(f"Total request time: {total_time:.2f} seconds")
    
    return QueryResponse(
        success=result.get("error") is None,
        sql=result.get("sql"),
        results=result.get("results"),
        error=result.get("error"),
        relevant_tables=result.get("relevant_tables", []), 
        message="SQL generated successfully" if not result.get("error") else "Failed to generate SQL",
        chart_type=viz_data["chart_type"],
        chart_data=viz_data["chart_data"],
        explanation=viz_data["explanation"],
        column_types=column_types
    )

class DirectSQLRequest(BaseModel):
    sql: str

@app.post("/direct-sql", response_model=QueryResponse)
async def execute_direct_sql(payload: DirectSQLRequest):
    """Execute custom/edited SQL directly without table selection or prompt assembly."""
    global ctx
    
    if not payload.sql or not payload.sql.strip():
        raise HTTPException(status_code=400, detail="No SQL provided")
    
    if not ctx or not ctx._initialized:
        raise HTTPException(status_code=503, detail="System is still initializing. Please wait a few seconds.")
    
    start_total = time.time()
    
    # Helper to convert numpy types
    def sanitize_for_json(obj):
        import numpy as np
        if isinstance(obj, dict):
            return {k: sanitize_for_json(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [sanitize_for_json(v) for v in obj]
        elif isinstance(obj, (np.integer,)):
            return int(obj)
        elif isinstance(obj, (np.floating,)):
            return float(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        return obj
    
    # Execute the SQL directly
    from backend.engine.executor import SQLExecutor
    executor = SQLExecutor(ctx.connector)
    exec_result = executor.execute(payload.sql)
    
    viz_data = {"chart_type": "table", "chart_data": None, "explanation": None}
    column_types = None
    
    if exec_result["success"] and exec_result.get("data"):
        try:
            columns = list(exec_result["data"][0].keys()) if exec_result["data"] else []
            rows = [list(r.values()) for r in exec_result["data"]] if exec_result["data"] else []
            if columns and rows:
                viz_result = visualize_sql_result(columns, rows)
                chart_data = sanitize_for_json(viz_result.get("chart_data", {}))
                viz_data = {
                    "chart_type": viz_result.get("chart_type", "table"),
                    "chart_data": chart_data,
                    "explanation": viz_result.get("explanation", "")
                }
        except Exception as e:
            print(f"[VIZ] Visualization error on direct-sql: {e}")
        
        # Compute column types
        if exec_result["data"]:
            _TIME_KW = {"year","date","month","time","day","quarter","week","period","timestamp","datetime","created","updated"}
            col_types = {}
            first_row = exec_result["data"][0]
            for col_name in first_row.keys():
                if any(kw in col_name.lower() for kw in _TIME_KW):
                    col_types[col_name] = "time"
                else:
                    numeric_count = 0
                    sample_size = min(len(exec_result["data"]), 20)
                    for row in exec_result["data"][:sample_size]:
                        val = row.get(col_name)
                        if val is not None:
                            try:
                                float(val)
                                numeric_count += 1
                            except (ValueError, TypeError):
                                pass
                    col_types[col_name] = "numeric" if numeric_count > sample_size * 0.5 else "categorical"
            column_types = col_types
    
    total_time = time.time() - start_total
    logger.info(f"Direct SQL execution time: {total_time:.2f} seconds")
    
    return QueryResponse(
        success=exec_result["success"],
        sql=payload.sql,
        results=exec_result.get("data"),
        error=exec_result.get("error"),
        relevant_tables=[],
        message="SQL executed successfully" if exec_result["success"] else "Error executing SQL",
        chart_type=viz_data["chart_type"],
        chart_data=viz_data["chart_data"],
        explanation=viz_data["explanation"],
        column_types=column_types
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.server:app", host="0.0.0.0", port=8001, reload=True)
