import json
import os
import re
from pathlib import Path

class CacheManager:
    def __init__(self, db_name: str, cache_dir: str = "backend/cache"):
        # Make db_name safe for using as file prefix (especially for sqlite paths)
        safe_name = re.sub(r'[^a-zA-Z0-9_\-]', '_', os.path.basename(str(db_name)).split('.')[0])
        if not safe_name:
            safe_name = "default_db"
            
        self.db_name = safe_name
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.embeddings_file = self.cache_dir / f"{self.db_name}_embeddings.json"
        self.value_index_file = self.cache_dir / f"{self.db_name}_value_index.json"
        self.column_embeddings_file = self.cache_dir / f"{self.db_name}_column_embeddings.json"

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

    def load_column_embeddings(self):
        """Load cached column embeddings if they exist."""
        if self.column_embeddings_file.exists():
            try:
                with open(self.column_embeddings_file, 'r') as f:
                    return json.load(f)
            except Exception as e:
                print(f"Warning: Could not load column embeddings cache: {e}")
        return None

    def save_column_embeddings(self, columns_metadata, embeddings=None):
        """Save column embeddings to cache.
        
        Args:
            columns_metadata: Either a dict of embeddings (for direct save) or list of dicts with {table, column, descriptor}
            embeddings: numpy array or list of embeddings (optional if columns_metadata is a dict)
        """
        # Handle both formats: dict format from _build_column_embeddings, or separate metadata/embeddings
        if embeddings is None and isinstance(columns_metadata, dict):
            # Direct dict format from _build_column_embeddings
            data = columns_metadata
        else:
            # Separate metadata and embeddings format
            data = {
                "columns": columns_metadata,
                "embeddings": embeddings.tolist() if hasattr(embeddings, 'tolist') else embeddings
            }
        
        try:
            with open(self.column_embeddings_file, 'w') as f:
                json.dump(data, f)
        except Exception as e:
            print(f"Warning: Could not save column embeddings cache: {e}")