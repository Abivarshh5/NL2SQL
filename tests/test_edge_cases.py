# tests/test_edge_cases.py

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.schema.knowledge_graph import SchemaKnowledgeGraph

def test_missing_fks():
    """Test graph with many tables but no foreign keys."""
    kg = SchemaKnowledgeGraph()
    schema = {
        "tables": {
            "users": {"columns": [{"name": "id", "type": "INTEGER"}], "primary_keys": ["id"]},
            "orders": {"columns": [{"name": "id", "type": "INTEGER"}], "primary_keys": ["id"]}
        },
        "foreign_keys": []
    }
    kg.build_from_schema(schema)
    
    assert kg.graph.number_of_nodes() == 2
    assert kg.graph.number_of_edges() == 0
    assert kg.find_join_path("users", "orders") is None

def test_disconnected_subgraphs():
    """Test graph with two separate clusters of tables."""
    kg = SchemaKnowledgeGraph()
    schema = {
        "tables": {
            "A": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]},
            "B": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]},
            "C": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]},
            "D": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]}
        },
        "foreign_keys": [
            {"source_table": "A", "source_columns": ["b_id"], "target_table": "B", "target_columns": ["id"]},
            {"source_table": "C", "source_columns": ["d_id"], "target_table": "D", "target_columns": ["id"]}
        ]
    }
    kg.build_from_schema(schema)
    
    assert kg.find_join_path("A", "B") is not None
    assert kg.find_join_path("A", "C") is None

def test_circular_references(capsys):
    """Test graph with a circular dependency (A->B->C->A)."""
    kg = SchemaKnowledgeGraph()
    schema = {
        "tables": {
            "A": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]},
            "B": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]},
            "C": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]}
        },
        "foreign_keys": [
            {"source_table": "A", "source_columns": ["b_id"], "target_table": "B", "target_columns": ["id"]},
            {"source_table": "B", "source_columns": ["c_id"], "target_table": "C", "target_columns": ["id"]},
            {"source_table": "C", "source_columns": ["a_id"], "target_table": "A", "target_columns": ["id"]}
        ]
    }
    kg.build_from_schema(schema)
    
    captured = capsys.readouterr()
    assert "WARNING: Circular reference detected" in captured.out

def test_multiple_fks():
    """Test two tables with multiple foreign key relationships."""
    kg = SchemaKnowledgeGraph()
    schema = {
        "tables": {
            "flights": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]},
            "airports": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]}
        },
        "foreign_keys": [
            {"source_table": "flights", "source_columns": ["origin_id"], "target_table": "airports", "target_columns": ["id"]},
            {"source_table": "flights", "source_columns": ["dest_id"], "target_table": "airports", "target_columns": ["id"]}
        ]
    }
    kg.build_from_schema(schema)
    
    edge_data = kg.graph.get_edge_data("flights", "airports")
    assert "extra_fk_conditions" in edge_data
    assert len(edge_data["extra_fk_conditions"]) == 1 # 1 main + 1 extra

def test_get_table_info():
    kg = SchemaKnowledgeGraph()
    schema = {
        "tables": {
            "T1": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]}
        },
        "foreign_keys": []
    }
    kg.build_from_schema(schema)
    info = kg.get_table_info("T1")
    assert info["table_name"] == "T1"
    assert "columns" in info

if __name__ == "__main__":
    # Manual run if not using pytest
    import pytest
    sys.exit(pytest.main([__file__]))
