# tests/test_pagila.py

import sys
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.connector import DatabaseConnector
from backend.db.config import DatabaseConfig, DBType
from backend.schema.extractor import SchemaExtractor
from backend.schema.knowledge_graph import SchemaKnowledgeGraph

def setup_pagila(connector: DatabaseConnector):
    """Ingest Pagila schema and data if they don't exist."""
    schema_path = ROOT / "data" / "pagila" / "pagila-schema.sql"
    data_path = ROOT / "data" / "pagila" / "pagila-data.sql"
    
    if not schema_path.exists():
        print(f"Schema file not found at {schema_path}")
        return False
        
    print("Ingesting Pagila schema...")
    with open(schema_path, "r", encoding="utf-8") as f:
        # PostgreSQL scripts can be complex; we'll try simple split or use specialized tool if needed
        # For this test, we assume the user might have already run the SQL or we try to execute it.
        # SQLAlchemy text() can execute multi-statement SQL but it depends on the driver.
        from sqlalchemy import text
        sql = f.read()
        with connector.engine.connect() as conn:
            # We wrap in transaction
            trans = conn.begin()
            try:
                # Some SQL scripts use format which SQLAlchemy text() might struggle with if not handled.
                # We'll execute it in chunks or as a whole.
                conn.execute(text(sql))
                trans.commit()
                print("Schema ingested successfully.")
            except Exception as e:
                trans.rollback()
                print(f"Schema ingestion failed (it might already exist): {e}")

    return True

def run_test():
    # Configuration - can be overridden by environment variables
    config = DatabaseConfig(
        db_type=DBType.POSTGRESQL,
        database=os.getenv("DB_NAME", "pagila"),
        host=os.getenv("DB_HOST", "localhost"),
        username=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASS", "password"),
        port=int(os.getenv("DB_PORT", 5432))
    )
    
    connector = DatabaseConnector(config)
    if not connector.connect():
        print("Could not connect to PostgreSQL. Skipping Pagila test.")
        print("Ensure PostgreSQL is running and credentials are correct.")
        return

    # Optional: Setup
    # setup_pagila(connector)

    extractor = SchemaExtractor(connector)
    schema = extractor.extract_full_schema()
    
    kg = SchemaKnowledgeGraph()
    kg.build_from_schema(schema)
    
    summary = kg.get_graph_summary()
    print(f"\nKnowledge Graph Summary for Pagila:")
    print(f"Total Tables: {summary['total_tables']}")
    print(f"Total Relationships: {summary['total_relationships']}")
    
    # Verify specific Pagila relationships
    # film -> language
    path = kg.find_join_path("film", "language")
    if path:
        print(f"\nJoin path 'film' -> 'language':")
        for join in path:
            print(f"  {join['from_table']} -> {join['to_table']} ON {join['join_condition']}")
    else:
        print("\nCould not find join path 'film' -> 'language'")

    # Visualize
    kg.visualize("pagila_graph.png")
    
    connector.disconnect()

if __name__ == "__main__":
    run_test()
