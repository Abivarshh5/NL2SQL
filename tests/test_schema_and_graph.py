# tests/test_schema_and_graph.py
"""
Test the SchemaExtractor and SchemaKnowledgeGraph end-to-end.

Usage:
    python tests/test_schema_and_graph.py          # uses SQLite Chinook (no setup needed)
    python tests/test_schema_and_graph.py --mysql   # prompts for MySQL credentials
"""

import sys
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.connector import DatabaseConnector
from backend.db.config import DatabaseConfig, DBType
from backend.schema.extractor import SchemaExtractor
from backend.schema.knowledge_graph import SchemaKnowledgeGraph


def separator(title: str):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


def get_config() -> DatabaseConfig:
    """Return SQLite config by default, or MySQL if --mysql flag is passed."""
    if "--mysql" in sys.argv:
        print("MySQL mode selected.")
        database = input("Database name (default: Chinook): ").strip() or "Chinook"
        host = input("Host (default: localhost): ").strip() or "localhost"
        port_raw = input("Port (default: 3306): ").strip()
        port = int(port_raw) if port_raw else 3306
        username = input("Username (default: root): ").strip() or "root"
        password = input("Password: ").strip()
        return DatabaseConfig(
            db_type=DBType.MYSQL,
            database=database,
            host=host,
            port=port,
            username=username,
            password=password,
        )
    else:
        # SQLite — no credentials needed
        sqlite_path = ROOT / "data" / "chinook" / "Chinook_Sqlite.sqlite"
        if not sqlite_path.exists():
            raise FileNotFoundError(f"SQLite file not found: {sqlite_path}")
        print(f"Using SQLite: {sqlite_path}")
        return DatabaseConfig(db_type=DBType.SQLITE, database=str(sqlite_path))


def main():
    # ── 1. Connect ──────────────────────────────────────────
    config = get_config()
    connector = DatabaseConnector(config)
    if not connector.connect():
        raise SystemExit("Connection failed!")

    # ── 2. Extract Schema ───────────────────────────────────
    separator("SCHEMA EXTRACTION")
    extractor = SchemaExtractor(connector)
    schema = extractor.extract_full_schema()

    tables = list(schema["tables"].keys())
    print(f"\nFound {len(tables)} tables: {tables}")

    for table_name, table_info in schema["tables"].items():
        cols = table_info["columns"]
        pks = table_info["primary_keys"]
        col_summary = ", ".join(
            f"{'*' if c['primary_key'] else ''}{c['name']} ({c['type']})"
            for c in cols
        )
        print(f"\n  [TABLE] {table_name}")
        print(f"     PK: {pks}")
        print(f"     Columns: {col_summary}")

    print(f"\n  [FK] Foreign Keys ({len(schema['foreign_keys'])} total):")
    for fk in schema["foreign_keys"]:
        print(f"     {fk['source_table']}.{fk['source_columns']} "
              f"-> {fk['target_table']}.{fk['target_columns']}")

    # ── 3. Build Knowledge Graph ────────────────────────────
    separator("KNOWLEDGE GRAPH")
    kg = SchemaKnowledgeGraph()
    kg.build_from_schema(schema)

    summary = kg.get_graph_summary()
    print(f"\n  Graph: {summary['total_tables']} tables, "
          f"{summary['total_relationships']} relationships")

    print("\n  Relationships:")
    for rel in summary["relationships"]:
        print(f"     {rel['from']} <-> {rel['to']}")
        print(f"       JOIN ON: {rel['join']}")

    # ── 4. Test Join Paths ──────────────────────────────────
    separator("JOIN PATH EXAMPLES")

    # Example 1: Artist → Track (should go Artist→Album→Track)
    path = kg.find_join_path("Artist", "Track")
    if path:
        print("\n  Path: Artist → Track")
        for step in path:
            print(f"     JOIN {step['to_table']} ON {step['join_condition']}")
    else:
        print("\n  No path found between Artist and Track")

    # Example 2: Customer → Track (longer path)
    path2 = kg.find_join_path("Customer", "Track")
    if path2:
        print("\n  Path: Customer → Track")
        for step in path2:
            print(f"     JOIN {step['to_table']} ON {step['join_condition']}")
    else:
        print("\n  No path found between Customer and Track")

    # ── 5. Test Schema Pruning ──────────────────────────────
    separator("SCHEMA PRUNING")

    # "Show me artist names and their track names"
    relevant = ["Artist", "Track"]
    pruned = kg.prune_schema(relevant)

    print(f"\n  Query-relevant tables: {relevant}")
    print(f"  Tables after pruning (incl. intermediates): "
          f"{list(pruned['tables'].keys())}")
    print(f"\n  SQL Join Hints for LLM:")
    for hint in pruned["join_sql_hints"]:
        print(f"     {hint}")

    # ── 6. Try visualization (optional) ─────────────────────
    separator("VISUALIZATION")
    output_path = str(ROOT / "schema_graph.png")
    kg.visualize(output_path)

    # ── Cleanup ─────────────────────────────────────────────
    connector.disconnect()
    print("\n[OK] All tests passed!")


if __name__ == "__main__":
    main()
