import json
import os
from pathlib import Path

class CacheManager:
    def __init__(self, db_name: str, cache_dir: str = "backend/cache"):
        self.db_name = db_name
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.embeddings_file = self.cache_dir / f"{db_name}_embeddings.json"
        self.value_index_file = self.cache_dir / f"{db_name}_value_index.json"

    def load_embeddings(self):
        """Load cached embeddings if they exist."""
        if self.embeddings_file.exists():
            try:
                with open(self.embeddings_file, 'r') as f:
                    return json.load(f)
            except Exception as e:
                print(f"Warning: Could not load embeddings cache: {e}")
        return None

    def save_embeddings(self, tables, embeddings):
        """Save embeddings to cache."""
        data = {
            "tables": tables,
            "embeddings": embeddings.tolist() if hasattr(embeddings, 'tolist') else embeddings
        }
        try:
            with open(self.embeddings_file, 'w') as f:
                json.dump(data, f)
        except Exception as e:
            print(f"Warning: Could not save embeddings cache: {e}")

    def load_value_index(self):
        """Load cached value index if it exists."""
        if self.value_index_file.exists():
            try:
                with open(self.value_index_file, 'r') as f:
                    return json.load(f)
            except Exception as e:
                print(f"Warning: Could not load value index cache: {e}")
        return None

    def save_value_index(self, index, metadata=None):
        """Save value index to cache."""
        data = {
            "index": {k: list(v) for k, v in index.items()},  # Convert sets to lists for JSON
            "metadata": metadata or {}
        }
        try:
            with open(self.value_index_file, 'w') as f:
                json.dump(data, f)
        except Exception as e:
            print(f"Warning: Could not save value index cache: {e}")