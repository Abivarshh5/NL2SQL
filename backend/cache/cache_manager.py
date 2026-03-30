# backend/cache/cache_manager.py
"""
Cache management for expensive initialization tasks.

Caches:
1. Table embeddings (SentenceTransformer)
2. Value index (database string column values)
3. Data samples

Usage:
    cache = CacheManager(db_name="chinook")
    embeddings = cache.load_embeddings()  # Fast
    
    # Or use context manager:
    with CacheManager("chinook") as cache:
        embeddings = cache.load_embeddings()
"""

import os
import json
import logging
import hashlib
from pathlib import Path
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)


class CacheManager:
    """Manages caching of expensive initialization components."""
    
    def __init__(self, db_name: str, cache_dir: str = "backend/cache"):
        self.db_name = db_name
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        
        # Cache file paths
        self.embeddings_file = self.cache_dir / f"{db_name}_embeddings.json"
        self.value_index_file = self.cache_dir / f"{db_name}_value_index.json"
        self.metadata_file = self.cache_dir / f"{db_name}_metadata.json"
    
    def get_embeddings_cache_path(self) -> Path:
        """Get path to embeddings cache file."""
        return self.embeddings_file
    
    def get_value_index_cache_path(self) -> Path:
        """Get path to value index cache file."""
        return self.value_index_file
    
    def load_embeddings(self) -> Optional[Dict[str, Any]]:
        """
        Load cached table embeddings.
        
        Returns:
            Dict with keys: 'tables', 'embeddings', 'metadata'
            Or None if cache doesn't exist
        """
        if not self.embeddings_file.exists():
            logger.info(f"No embeddings cache found: {self.embeddings_file}")
            return None
        
        try:
            with open(self.embeddings_file, 'r') as f:
                data = json.load(f)
            logger.info(f"✓ Loaded embeddings from cache ({len(data.get('tables', []))} tables)")
            return data
        except Exception as e:
            logger.warning(f"Failed to load embeddings cache: {e}")
            return None
    
    def save_embeddings(self, tables: list, embeddings: list, metadata: dict = None):
        """
        Save table embeddings to cache.
        
        Args:
            tables: List of table names
            embeddings: Numpy array of embeddings (will be converted to list)
            metadata: Optional metadata dict
        """
        try:
            # Convert numpy arrays to lists for JSON serialization
            if hasattr(embeddings, 'tolist'):
                embeddings = embeddings.tolist()
            
            data = {
                "tables": tables,
                "embeddings": embeddings,
                "metadata": metadata or {},
                "db_name": self.db_name
            }
            
            with open(self.embeddings_file, 'w') as f:
                json.dump(data, f, indent=2)
            
            logger.info(f"✓ Saved embeddings cache ({len(tables)} tables, {len(embeddings)} embeddings)")
        except Exception as e:
            logger.error(f"Failed to save embeddings cache: {e}")
    
    def load_value_index(self) -> Optional[Dict[str, Any]]:
        """
        Load cached value index (database string values).
        
        Returns:
            Dict mapping lowercase values to (table, column) tuples
            Or None if cache doesn't exist
        """
        if not self.value_index_file.exists():
            logger.info(f"No value index cache found: {self.value_index_file}")
            return None
        
        try:
            with open(self.value_index_file, 'r') as f:
                data = json.load(f)
            logger.info(f"✓ Loaded value index from cache ({len(data.get('index', {}))} distinct values)")
            return data
        except Exception as e:
            logger.warning(f"Failed to load value index cache: {e}")
            return None
    
    def save_value_index(self, index: dict, metadata: dict = None):
        """
        Save value index to cache.
        
        Args:
            index: Dict mapping values to list of (table, column) tuples
            metadata: Optional metadata (tables indexed, count, etc.)
        """
        try:
            # Convert sets to lists for JSON serialization
            serializable_index = {}
            for key, value_set in index.items():
                if isinstance(value_set, set):
                    serializable_index[key] = list(value_set)
                else:
                    serializable_index[key] = value_set
            
            data = {
                "index": serializable_index,
                "metadata": metadata or {},
                "db_name": self.db_name
            }
            
            with open(self.value_index_file, 'w') as f:
                json.dump(data, f, indent=2)
            
            logger.info(f"✓ Saved value index cache ({len(serializable_index)} distinct values)")
        except Exception as e:
            logger.error(f"Failed to save value index cache: {e}")
    
    def clear(self, what: str = "all"):
        """
        Clear cache files.
        
        Args:
            what: "embeddings", "values", or "all"
        """
        if what in ["embeddings", "all"]:
            if self.embeddings_file.exists():
                self.embeddings_file.unlink()
                logger.info(f"Cleared embeddings cache: {self.embeddings_file}")
        
        if what in ["values", "all"]:
            if self.value_index_file.exists():
                self.value_index_file.unlink()
                logger.info(f"Cleared value index cache: {self.value_index_file}")
    
    def __enter__(self):
        return self
    
    def __exit__(self, *args):
        pass


# Convenience function
def get_cache_manager(db_name: str) -> CacheManager:
    """Get a cache manager for the specified database."""
    return CacheManager(db_name)
