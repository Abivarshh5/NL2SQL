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
from backend.session_history import SessionHistoryManager
from backend.value_indexer import ValueIndexer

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
    print("Starting Text-to-SQL Pipeline (Connection Test Mode)...")

    # 1. Connect to Database (using SQLite Chinook for now)
    sqlite_path = ROOT / "data" / "chinook" / "Chinook_Sqlite.sqlite"
    if not sqlite_path.exists():
        print(f"❌ Error: Database file not found at {sqlite_path}")
        return

    config = DatabaseConfig(db_type=DBType.SQLITE, database=str(sqlite_path))
    connector = DatabaseConnector(config)
    
    if not connector.connect():
        print("Error: Failed to connect to database.")
        return
    print("Connected to SQLite database.")

    # 2. Extract Schema & Build Knowledge Graph
    extractor = SchemaExtractor(connector)
    schema_full = extractor.extract_full_schema()
    
    kg = SchemaKnowledgeGraph()
    kg.build_from_schema(schema_full)
    
    # Save KG outputs to the new folder
    output_dir = ROOT / "backend" / "output" / "kg"
    kg.save_outputs(str(output_dir), name="current_schema")
    print(f"Knowledge Graph persistent to {output_dir}")

    # 3. Initialize Agents
    try:
        # Use TableSelector for pruning
        # Pass the KG to enable Steiner-tree join paths
        selector = TableSelector(schema_full, mode="v1", kg=kg)
        
        # Use Groq for inference - ultra-fast cloud API (free tier available)
        from agents.llm_client import DEFAULT_SYSTEM_PROMPT
        llm_client = LLMFactory.get_client(
            provider="groq",
            system_prompt=DEFAULT_SYSTEM_PROMPT,
        )
        print(f"LLM Client initialized (Groq - cloud-based, ~1-2s per query)")
    except Exception as e:
        print(f"Error: Failed to initialize LLM: {e}")
        return

    executor = SQLExecutor(connector)

    # 4. Initialize History Manager
    history_manager = SessionHistoryManager()
    history_manager.initialize()
    session_id = "cli_session_001"
    print("History Manager initialized.")

    # 5. Initialize Value Indexer
    value_indexer = ValueIndexer()
    value_indexer.index_database(connector, schema_full)
    print("Value Indexer initialized.")

    # 6. Interactive Loop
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

            # A. Value-Based Entity Lookup (Identify entities before pruning)
            entity_matches = value_indexer.lookup(user_input)
            entity_hints = value_indexer.get_hint(user_input)
            
            # Force-include tables found via entity lookup
            forced_tables = [m["table"] for m in entity_matches]
            # Manual mapping fallback for common synonyms
            if any(w in user_input.lower() for w in ["song", "track", "music", "audio", "title"]):
                # find all tables related to tracks
                track_tables = [t for t in selector.tables.keys() if "track" in t.lower() and "playlist" not in t.lower()]
                # If we didn't find specific track table, just add any containing track
                if not track_tables:
                    track_tables = [t for t in selector.tables.keys() if "track" in t.lower()]
                forced_tables.extend(track_tables)

            if forced_tables:
                pass # Silent in production

            # B. Prune Schema based on question + forced tables
            selected_base = selector.select_tables(user_input, top_k=5)
            total_selected = list(set(selected_base) | set(forced_tables))
            
            # Use KG for pruning if available, else fallback
            if selector.kg:
                pruned = selector.kg.prune_schema(total_selected)
            else:
                pruned = selector.get_pruned_schema(user_input)
                # Ensure forced tables are actually in pruned tables
                for ft in forced_tables:
                    if ft not in pruned["tables"] and ft in selector.tables:
                        pruned["tables"][ft] = selector.tables[ft]

            schema_tables = pruned.get("tables", {})
            
            # Simple prompt construction
            schema_str = format_schema_simple(schema_tables)
            
            join_hints = ""
            if pruned.get("join_sql_hints"):
                join_hints = "\nJoin Instructions:\n" + "\n".join(pruned["join_sql_hints"])

            system_msg = """You are a SQL expert. Output ONLY the SQL query - nothing else.
- Do NOT include explanations, thinking tags, or reasoning.
- Do NOT output <think> tags or any markdown.
- The response must start with SELECT and contain only valid SQL.
- Use the provided schema exactly. Do not invent tables."""
            
            # C. Build Context from History
            history_context = history_manager.build_context_prompt(session_id)
            
            user_prompt = f"Schema:\n{schema_str}{join_hints}\n\n"
            if history_context:
                user_prompt += f"{history_context}\n\n"
            
            if entity_hints:
                user_prompt += f"{entity_hints}\n\n"
            
            user_prompt += f"Question: {user_input}\n\nSQL Query:"
            
            # C. Call LLM
            try:
                generated_sql = llm_client.generate(user_prompt, system_prompt=system_msg)
                # Clean markup and thinking tags
                import re
                cleaned_sql = generated_sql.replace("```sql", "").replace("```", "").strip()
                # Remove thinking tags
                cleaned_sql = re.sub(r'<think>.*?</think>', '', cleaned_sql, flags=re.DOTALL | re.IGNORECASE).strip()
                cleaned_sql = re.sub(r'<reasoning>.*?</reasoning>', '', cleaned_sql, flags=re.DOTALL | re.IGNORECASE).strip()
                print(f"Generated SQL:\n{cleaned_sql}")
            except Exception as e:
                print(f"LLM Error: {e}")
                continue

            # C. Execute SQL
            result = executor.execute(cleaned_sql)
            
            if result["success"]:
                print(f"Success! ({len(result['data'])} rows)")
                if result["columns"]:
                    header = " | ".join(result["columns"])
                    print(header)
                    print("-" * len(header))
                
                for row in result["data"][:5]:
                    print(" | ".join(str(val) for val in row.values()))
                
                if len(result["data"]) > 5:
                    print(f"... and {len(result['data']) - 5} more rows.")
                # Save to history
                summary = f"Success: {len(result['data'])} rows"
                history_manager.save_interaction(session_id, user_input, cleaned_sql, summary)
            else:
                print(f"SQL Execution Error: {result['error']}")
                # Save to history even if it failed but we generated SQL
                history_manager.save_interaction(session_id, user_input, cleaned_sql, f"Error: {result['error']}")

    except KeyboardInterrupt:
        print("\n\nKeyboard interrupt.")
    finally:
        connector.disconnect()
        print("Goodbye!")

if __name__ == "__main__":
    main()
