# tests/test_large_schemas.py

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.connector import DatabaseConnector
from backend.db.config import DatabaseConfig, DBType
from backend.schema.extractor import SchemaExtractor
from backend.schema.knowledge_graph import SchemaKnowledgeGraph

def test_sqlite_dataset(name: str, path: Path):
    if not path.exists():
        print(f"Dataset {name} not found at {path}")
        return

    print(f"\n--- Testing Dataset: {name} ---")
    config = DatabaseConfig(db_type=DBType.SQLITE, database=str(path))
    connector = DatabaseConnector(config)
    
    if not connector.connect():
        return

    start_time = time.time()
    extractor = SchemaExtractor(connector)
    schema = extractor.extract_full_schema()
    extraction_time = time.time() - start_time
    
    start_time = time.time()
    kg = SchemaKnowledgeGraph()
    kg.build_from_schema(schema)
    build_time = time.time() - start_time
    
    summary = kg.get_graph_summary()
    print(f"Tables: {summary['total_tables']}")
    print(f"Edges: {summary['total_relationships']}")
    print(f"Extraction Time: {extraction_time:.2f}s")
    print(f"Graph Build Time: {build_time:.2f}s")
    
    connector.disconnect()

def run_all_large_tests():
    datasets = {
        "Chinook": ROOT / "data" / "chinook" / "chinook.db",
        "AdventureWorks": ROOT / "data" / "adventureworks" / "adventureworks.db",
    }
    
    for name, path in datasets.items():
        test_sqlite_dataset(name, path)

    # For Spider, find all .sqlite files
    spider_path = ROOT / "data" / "spider"
    if spider_path.exists():
        print("\n--- Testing Spider Databases (Sample) ---")
        sqlite_files = list(spider_path.glob("**/*.sqlite"))
        for i, path in enumerate(sqlite_files[:5]): # Test first 5
            test_sqlite_dataset(f"Spider_{path.stem}", path)

if __name__ == "__main__":
    run_all_large_tests()
