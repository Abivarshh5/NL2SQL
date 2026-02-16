# tests/test_postgresql_generic.py

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.connector import DatabaseConnector
from backend.db.config import DatabaseConfig, DBType
from backend.schema.extractor import SchemaExtractor
from backend.schema.knowledge_graph import SchemaKnowledgeGraph

def interactive_test():
    print("--- PostgreSQL Knowledge Graph Interactive Tester ---")
    
    database = input("Database name (e.g., adventureworks): ").strip()
    host = input("Host (default: localhost): ").strip() or "localhost"
    port_raw = input("Port (default: 5432): ").strip()
    port = int(port_raw) if port_raw else 5432
    username = input("Username: ").strip()
    password = input("Password: ").strip()

    config = DatabaseConfig(
        db_type=DBType.POSTGRESQL,
        database=database,
        host=host,
        port=port,
        username=username,
        password=password,
    )

    connector = DatabaseConnector(config)
    print("\nAttempting to connect...")
    if not connector.connect():
        print("Failed to connect. Please check credentials.")
        return

    print("Extracting schema...")
    extractor = SchemaExtractor(connector)
    schema = extractor.extract_full_schema()
    
    print("Building Knowledge Graph...")
    kg = SchemaKnowledgeGraph()
    kg.build_from_schema(schema)
    
    summary = kg.get_graph_summary()
    print(f"\n--- Graph Summary ---")
    print(f"Total Tables: {summary['total_tables']}")
    print(f"Total Relationships: {summary['total_relationships']}")
    
    # Save visualization
    vis_path = f"{database}_graph.png"
    kg.visualize(vis_path)
    
    # Debug helper demo
    print(f"\nGraph visualization saved to {vis_path}")
    
    while True:
        table_to_inspect = input("\nEnter a table name to inspect (or 'q' to quit): ").strip()
        if table_to_inspect.lower() == 'q':
            break
            
        info = kg.get_table_info(table_to_inspect)
        if info:
            print(f"\nTable: {info['table_name']}")
            print(f"Columns: {', '.join(info['columns'])}")
            print(f"Relationships: {len(info['relationships'])}")
            for rel in info['relationships']:
                path_str = " (Multiple paths!)" if rel['has_multiple_paths'] else ""
                print(f"  -> {rel['connected_to']} ON {rel['join_condition']}{path_str}")
        else:
            print(f"Table '{table_to_inspect}' not found in graph.")

    connector.disconnect()

if __name__ == "__main__":
    interactive_test()
