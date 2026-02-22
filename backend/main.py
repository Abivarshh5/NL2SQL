# backend/main.py

import sys
import os
from pathlib import Path

# Fix import path for running from backend/ or root
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.connector import DatabaseConnector
from backend.db.config import DatabaseConfig, DBType
from backend.schema.extractor import SchemaExtractor
from backend.schema.knowledge_graph import SchemaKnowledgeGraph
from backend.agents.llm_client import LLMEngine, LLMFactory
from backend.agents.table_selector import TableSelector
from backend.engine.executor import SQLExecutor

def format_schema_simple(schema_tables: dict) -> str:
    """Minimal schema formatter for connection testing."""
    lines = []
    for table_name, meta in schema_tables.items():
        lines.append(f"Table: {table_name}")
        cols = [f"- {col['name']} ({col['type']})" for col in meta.get("columns", [])]
        lines.extend(cols)
        lines.append("")
    return "\n".join(lines)

def main():
    print("🚀 Starting Text-to-SQL Pipeline (Connection Test Mode)...")

    # 1. Connect to Database (using SQLite Chinook for now)
    sqlite_path = ROOT / "data" / "chinook" / "Chinook_Sqlite.sqlite"
    if not sqlite_path.exists():
        print(f"❌ Error: Database file not found at {sqlite_path}")
        return

    config = DatabaseConfig(db_type=DBType.SQLITE, database=str(sqlite_path))
    connector = DatabaseConnector(config)
    
    if not connector.connect():
        print("❌ Failed to connect to database.")
        return
    print("✅ Connected to SQLite database.")

    # 2. Extract Schema & Build Knowledge Graph
    extractor = SchemaExtractor(connector)
    schema_full = extractor.extract_full_schema()
    
    kg = SchemaKnowledgeGraph()
    kg.build_from_schema(schema_full)
    
    # Save KG outputs to the new folder
    output_dir = ROOT / "backend" / "output" / "kg"
    kg.save_outputs(str(output_dir), name="current_schema")
    print(f"✅ Knowledge Graph persistent to {output_dir}")

    # 3. Initialize Agents
    try:
        # Use TableSelector for pruning
        selector = TableSelector(schema_full, mode="v1") # Default to v1 for speed in CLI
        
        # Use gemma3:latest as requested
        llm_client = LLMFactory.get_client(provider="ollama", model="gemma3:latest")
        print(f"✅ LLM Client initialized (Model: {llm_client.model})")
    except Exception as e:
        print(f"❌ Failed to initialize LLM: {e}")
        return

    executor = SQLExecutor(connector)

    # 4. Interactive Loop
    print("\nAsk a question about the database (or type 'exit'):")
    print("(Note: Advanced prompt matching/table selection is currently paused.)")
    
    try:
        while True:
            user_input = input("> ").strip()
            if user_input.lower() in ("exit", "quit"):
                break
            
            if not user_input:
                continue

            print("...Thinking...")

            # A. Prune Schema based on question
            pruned = selector.get_pruned_schema(user_input, top_k=5)
            schema_tables = pruned.get("tables", {})
            
            # Simple prompt construction
            schema_str = format_schema_simple(schema_tables)
            system_msg = "You are a SQL expert. Output ONLY valid SQL query. No implementation details. Use the provided schema exactly."
            
            # Add join hints if available from KG (Future integration)
            # join_paths = kg.find_multi_table_join_path(list(schema_tables.keys()))
            
            user_prompt = f"Schema:\n{schema_str}\n\nQuestion: {user_input}\n\nSQL Query:"

            # B. Call LLM
            try:
                generated_sql = llm_client.generate(user_prompt, system_prompt=system_msg)
                # Clean markup
                cleaned_sql = generated_sql.replace("```sql", "").replace("```", "").strip()
                print(f"📝 Generated SQL:\n{cleaned_sql}")
            except Exception as e:
                print(f"❌ LLM Error: {e}")
                continue

            # C. Execute SQL
            result = executor.execute(cleaned_sql)
            
            if result["success"]:
                print(f"✅ Success! ({len(result['data'])} rows)")
                if result["columns"]:
                    header = " | ".join(result["columns"])
                    print(header)
                    print("-" * len(header))
                
                for row in result["data"][:5]:
                    print(" | ".join(str(val) for val in row.values()))
                
                if len(result["data"]) > 5:
                    print(f"... and {len(result['data']) - 5} more rows.")
            else:
                print(f"❌ SQL Execution Error: {result['error']}")

    except KeyboardInterrupt:
        print("\n\nKeyboard interrupt.")
    finally:
        connector.disconnect()
        print("👋 Goodbye!")

if __name__ == "__main__":
    main()
