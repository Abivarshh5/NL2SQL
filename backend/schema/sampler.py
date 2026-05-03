# backend/schema/sampler.py
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from _thread import interrupt_main

from sqlalchemy import Engine, text

logger = logging.getLogger(__name__)

class DataSampler:
    """
    Offline data sampler for Tier 2 (Categorical Distinct Values) and Tier 3 (Semantic Row Samples).
    Runs in the background and caches results to disk to eliminate query-time latency.
    """

    def __init__(self, engine: Engine, schema_dict: dict, cache_dir: str = "backend/cache", db_name: str = None):
        self.engine = engine
        self.schema_dict = schema_dict
        self.cache_dir = cache_dir
        self.db_name = db_name  # Database identifier for caching
        cache_name = f"{db_name}_data_samples.json" if db_name else "data_samples.json"
        self.cache_file = os.path.join(self.cache_dir, cache_name)
        self.cache = {}
        
        # Ensure cache directory exists
        os.makedirs(self.cache_dir, exist_ok=True)
        
        # Load existing cache if available
        self._load_cache()

    def _load_cache(self):
        """Load cache from disk if it exists."""
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    self.cache = json.load(f)
                logger.info(f"Loaded existing data sampling cache from {self.cache_file}")
            except Exception as e:
                logger.warning(f"Failed to load sample cache: {e}. Starting fresh.")
                self.cache = {"tables": {}}
        else:
            self.cache = {"tables": {}}

    def _save_cache(self):
        """Save the current cache state to disk."""
        try:
            # Update timestamp
            from datetime import datetime
            self.cache["last_updated"] = datetime.now().isoformat()
            
            with open(self.cache_file, 'w', encoding='utf-8') as f:
                json.dump(self.cache, f, indent=2, default=str)
            logger.info(f"Saved data sampling cache to {self.cache_file}")
        except Exception as e:
            logger.error(f"Failed to save sample cache: {e}")

    def _is_categorical(self, column: dict) -> bool:
        """Determine if a column should get distinct values (Tier 2)."""
        name = column.get("name", "").lower()
        col_type = str(column.get("type", "")).upper()
        
        # Rule of exclusion: skip IDs, dates, guids, modification tracking
        skip_patterns = ["id", "date", "time", "guid", "rowguid", "modified", "created"]
        if any(p in name for p in skip_patterns):
            return False
            
        # Structural exclusion
        if column.get("primary_key"):
            return False
            
        # Rule of inclusion by Type
        cat_types = ["VARCHAR", "CHAR", "TEXT", "SMALLINT", "TINYINT", "BOOLEAN", "BOOL", "BIT", "ENUM"]
        if any(t in col_type for t in cat_types):
            # For varchars, only if it's relatively short
            if "VARCHAR" in col_type or "CHAR" in col_type:
                length = column.get("max_length") or column.get("length")
                if length and isinstance(length, int) and length > 100:
                    return False
            return True
            
        # Rule of inclusion by Name Semantic
        cat_names = ["status", "type", "category", "flag", "gender", "country", "state", "code", "role"]
        if any(c in name for c in cat_names):
            return True
            
        return False

    def _is_custom_boolean_values(self, values: list) -> bool:
        """Detect custom boolean columns that use yes/no instead of true/false."""
        if not values:
            return False

        normalized = {str(v).strip().lower() for v in values if v is not None}
        if not normalized:
            return False

        yes_no = {"yes", "no", "y", "n"}
        return normalized.issubset(yes_no)

    def _get_distinct_values(self, table_name: str, col_name: str, limit: int = 5) -> list:
        """Tier 2: Run GROUP BY to get top frequent values."""
        # Determine dialect quote char
        q = '"'
        if self.engine.dialect.name == "mysql":
            q = '`'
            
        # Handle schema-qualified names
        parts = table_name.split(".")
        if len(parts) == 2:
            qualified_table = f'{q}{parts[0]}{q}.{q}{parts[1]}{q}'
        else:
            qualified_table = f'{q}{table_name}{q}'
            
        quoted_col = f'{q}{col_name}{q}'
        
        query = text(f"""
            SELECT {quoted_col} 
            FROM {qualified_table} 
            WHERE {quoted_col} IS NOT NULL
            GROUP BY {quoted_col} 
            ORDER BY COUNT(*) DESC 
            LIMIT {limit}
        """)

        try:
            with self.engine.connect() as conn:
                # Execution with a 30s timeout (engine dialect dependent, this is a best-effort structural timeout wrapper)
                conn.execution_options(timeout=30)
                result = conn.execute(query).fetchall()
                # Convert all to strings and filter out non-primitives to ensure JSON serializability
                return [str(row[0]) for row in result if row[0] is not None]
        except Exception as e:
            logger.debug(f"Tier 2 sampling failed for {table_name}.{col_name}: {e}")
            return []

    def _get_semantic_row_samples(self, table_name: str, table_meta: dict, limit: int = 1) -> list[dict]:
        """Tier 3: Pull rows using only semantic columns."""
        semantic_cols = []
        skip_patterns = ["id", "_id", "date", "modified", "created", "rowguid", "_guid", "password"]
        
        for col in table_meta.get("columns", []):
            name = col.get("name", "")
            lower_name = name.lower()
            
            # Keep primary keys as structural anchors even if they contain 'id'
            if col.get("primary_key"):
                semantic_cols.append(name)
                continue
                
            # Skip junk
            if any(p in lower_name for p in skip_patterns):
                continue
                
            # Keep common semantic names
            include_patterns = ["name", "description", "title", "code", "value", "label", "status", "type", "category"]
            if any(p in lower_name for p in include_patterns):
                semantic_cols.append(name)
                continue
                
            # Default fallback for short strings/numbers if we have very few columns
            col_type = str(col.get("type", "")).upper()
            if any(t in col_type for t in ["VARCHAR", "INT", "DECIMAL", "NUMERIC"]):
                semantic_cols.append(name)

        # Cap at max 8 columns to keep prompt small
        semantic_cols = semantic_cols[:8]
        
        if not semantic_cols:
            return []

        # Determine dialect quote char
        q = '"'
        if self.engine.dialect.name == "mysql":
            q = '`'

        # Handle schema-qualified names
        parts = table_name.split(".")
        if len(parts) == 2:
            qualified_table = f'{q}{parts[0]}{q}.{q}{parts[1]}{q}'
        else:
            qualified_table = f'{q}{table_name}{q}'
            
        select_cols = ", ".join(f'{q}{c}{q}' for c in semantic_cols)
        query = text(f"SELECT {select_cols} FROM {qualified_table} LIMIT {limit}")

        try:
            with self.engine.connect() as conn:
                conn.execution_options(timeout=30)
                result = conn.execute(query).fetchall()
                
                rows = []
                for row in result:
                    # Zip column names with row values
                    row_dict = {}
                    for i, col_name in enumerate(semantic_cols):
                        val = row[i]
                        # Convert un-serializable types to strings
                        if hasattr(val, 'isoformat'):  # datetimes/dates
                            val = val.isoformat()
                        elif isinstance(val, (bytes, bytearray)):
                            val = "<binary>"
                        row_dict[col_name] = val
                    rows.append(row_dict)
                return rows
        except Exception as e:
            logger.debug(f"Tier 3 sampling failed for {table_name}: {e}")
            return []

    def _process_single_table(self, table_name: str, table_meta: dict) -> dict:
        """Process a single table for Tier 2 and Tier 3 samples."""
        start_time = time.time()
        table_cache = {"samples": []}
        
        # Simple row count check to skip massive tables (>10M rows)
        # Using a fast statistical count depending on dialect is better, but a LIMIT 1 check ensures table exists.
        # We will assume if the table is in schema, we attempt the targeted queries. 
        # The 30s timeout on connection execution acts as our safety net.

        try:
            # 1. Tier 2: Distinct Values for categoricals
            for col in table_meta.get("columns", []):
                if self._is_categorical(col):
                    col_name = col.get("name", "")
                    vals = self._get_distinct_values(table_name, col_name)
                    if vals:
                        col_payload = {
                            "type": str(col.get("type", "")),
                            "values": vals
                        }

                        if self._is_custom_boolean_values(vals):
                            col_payload["custom_boolean"] = True

                        table_cache[col_name] = col_payload

            # 2. Tier 3: Row Samples
            table_cache["samples"] = self._get_semantic_row_samples(table_name, table_meta)
            
        except Exception as e:
            logger.error(f"Error processing {table_name} for samples: {e}")
            
        elapsed = time.time() - start_time
        logger.info(f"Sampled {table_name} in {elapsed:.2f}s")
        return table_cache

    def build_cache(self) -> None:
        """Run the sampling pipeline for all tables and save to disk."""
        if "tables" not in self.cache:
            self.cache["tables"] = {}

        tables_dict = self.schema_dict.get("tables", {})
        total_tables = len(tables_dict)
        logger.info(f"Starting background data sampling for {total_tables} tables...")

        # Process in parallel to speed up startup
        with ThreadPoolExecutor(max_workers=4) as executor:
            future_to_table = {
                executor.submit(self._process_single_table, t_name, t_meta): t_name 
                for t_name, t_meta in tables_dict.items()
            }
            
            completed = 0
            for future in as_completed(future_to_table):
                table_name = future_to_table[future]
                completed += 1
                try:
                    result = future.result()
                    self.cache["tables"][table_name] = result
                    if completed % 10 == 0:
                        logger.info(f"Sampling progress: {completed}/{total_tables}")
                except Exception as e:
                    logger.error(f"Sampler failed for target {table_name}: {e}")

        self._save_cache()
        logger.info("Data sampling complete and cached.")

    def refresh(self) -> None:
        """Force rebuild of the cache."""
        self.build_cache()

    def get_samples_for_tables(self, table_list: list[str]) -> dict:
        """Extract only the sampled context needed for a specific query prompt.
        If a table has not been sampled yet, it will be dynamically sampled and cached."""
        result = {}
        if "tables" not in self.cache:
            self.cache["tables"] = {}
            
        cached_tables = self.cache["tables"]
        tables_dict = self.schema_dict.get("tables", {})
        
        needs_save = False
        
        for table in table_list:
            # Try exact match first
            if table in cached_tables:
                result[table] = cached_tables[table]
                continue
                
            # Try suffix match
            found = False
            for t_name, t_data in cached_tables.items():
                if t_name.endswith("." + table) or table.endswith("." + t_name) or t_name.lower() == table.lower():
                    result[table] = t_data
                    found = True
                    break
                    
            if not found:
                # Dynamically sample the table (Lazy Loading)
                meta = None
                real_name = table
                if table in tables_dict:
                    meta = tables_dict[table]
                else:
                    for t_name, t_meta in tables_dict.items():
                        if t_name.endswith("." + table) or table.endswith("." + t_name) or t_name.lower() == table.lower():
                            meta = t_meta
                            real_name = t_name
                            break
                            
                if meta:
                    logger.info(f"Dynamically sampling table missing from cache: {real_name}")
                    sample_data = self._process_single_table(real_name, meta)
                    if "tables" not in self.cache:
                        self.cache["tables"] = {}
                    self.cache["tables"][real_name] = sample_data
                    result[table] = sample_data
                    needs_save = True
                else:
                    logger.warning(f"Could not find metadata to sample table: {table}")
                    
        if needs_save:
            self._save_cache()
            
        return result
