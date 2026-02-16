# tests/test_visualization.py

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.schema.knowledge_graph import SchemaKnowledgeGraph

def test_visualization():
    """Build a sample graph and save its visualization."""
    kg = SchemaKnowledgeGraph()
    schema = {
        "tables": {
            "users": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]},
            "posts": {"columns": [{"name": "id", "type": "INT"}, {"name": "user_id", "type": "INT"}], "primary_keys": ["id"]},
            "comments": {"columns": [{"name": "id", "type": "INT"}, {"name": "post_id", "type": "INT"}], "primary_keys": ["id"]},
            "tags": {"columns": [{"name": "id", "type": "INT"}], "primary_keys": ["id"]},
            "post_tags": {"columns": [{"name": "post_id", "type": "INT"}, {"name": "tag_id", "type": "INT"}], "primary_keys": []}
        },
        "foreign_keys": [
            {"source_table": "posts", "source_columns": ["user_id"], "target_table": "users", "target_columns": ["id"]},
            {"source_table": "comments", "source_columns": ["post_id"], "target_table": "posts", "target_columns": ["id"]},
            {"source_table": "post_tags", "source_columns": ["post_id"], "target_table": "posts", "target_columns": ["id"]},
            {"source_table": "post_tags", "source_columns": ["tag_id"], "target_table": "tags", "target_columns": ["id"]}
        ]
    }
    
    kg.build_from_schema(schema)
    output_filename = "knowledge_graph_sample.png"
    print(f"Generating visualization: {output_filename}")
    kg.visualize(output_filename)
    
    if Path(output_filename).exists():
        print(f"SUCCESS: Visualization saved as {output_filename}")
    else:
        print("FAILED: Visualization file not created.")

if __name__ == "__main__":
    test_visualization()
