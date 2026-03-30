#!/usr/bin/env python3
"""
Debug utility: See what schema and prompt are sent to the LLM for a query.

Usage:
    python debug_prompt.py "list songs by the artist 'lost'"
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "backend"))

from db.config import DatabaseConfig, DBType
from engine.query_context import QueryContext
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def debug_query(question: str):
    """Show schema and prompt for a query without executing."""
    
    # Setup Chinook
    sqlite_path = Path(__file__).parent / "data" / "chinook" / "Chinook_Sqlite.sqlite"
    if not sqlite_path.exists():
        print(f"Chinook database not found at {sqlite_path}")
        return
    
    config = DatabaseConfig(db_type=DBType.SQLITE, database=str(sqlite_path))
    
    print("\n" + "=" * 80)
    print("DEBUGGING PROMPT FOR QUERY")
    print("=" * 80)
    print(f"\nQuestion: {question}\n")
    
    # Initialize context
    ctx = QueryContext(config, auto_limit=False)
    ctx.initialize()
    
    print("\n" + "-" * 80)
    print("Step 1: Table Selection")
    print("-" * 80)
    selected_tables = ctx.table_selector.select_tables(question)
    print(f"Selected tables: {selected_tables}")
    
    print("\n" + "-" * 80)
    print("Step 2: Table Expansion (via FK detection)")
    print("-" * 80)
    expanded_tables = ctx._expand_tables_with_fk_targets(selected_tables, question)
    print(f"Expanded tables: {expanded_tables}")
    
    print("\n" + "-" * 80)
    print("Step 3: Schema Representation")
    print("-" * 80)
    # Build schema text that will be shown to LLM
    schema_text = ""
    for table_name in expanded_tables:
        table_meta = ctx.schema_data["tables"].get(table_name)
        if table_meta:
            schema_text += f"\nTable: {table_name}\n"
            for col in table_meta["columns"][:10]:  # First 10 columns
                schema_text += f"  - {col['name']} ({col['type']})\n"
    
    print(schema_text)
    
    print("\n" + "-" * 80)
    print("Step 4: Full Prompt Sent to LLM")
    print("-" * 80)
    prompt = ctx._build_prompt(question, expanded_tables, "baseline")
    print(prompt)
    print("\n" + "=" * 80)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python debug_prompt.py \"your question here\"")
        sys.exit(1)
    
    question = " ".join(sys.argv[1:])
    debug_query(question)
