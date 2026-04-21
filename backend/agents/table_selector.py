import os
import sys
import re
import warnings
from collections import Counter
from typing import Optional

# Silence unnecessary technical warnings from TensorFlow and oneDNN
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
os.environ['TF_ENABLE_ONEDNN_OPTS'] = '0'
warnings.filterwarnings('ignore', category=FutureWarning)

# Add parent directory to path for imports when running as script
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


class TableSelector:
    def __init__(self, schema: dict, mode: str = "v1", kg=None, db_name: str = "chinook"):
        """
        schema: dict output from SchemaExtractor.
        mode:   "v1" for keyword matching, "v2" for embedding-based semantic search.
        kg:     Optional SchemaKnowledgeGraph instance. When provided, `get_retrieved_schema`
                delegates to kg.retrieve_schema() for Steiner-tree join paths and SQL hints.
        db_name: Database identifier for caching. Used to store/load embeddings per database.
        """
        self.schema = schema
        self.mode = mode
        self.kg = kg  # SchemaKnowledgeGraph — optional, enhances FK expansion
        self.db_name = db_name  # Database identifier for caching
        self.tables = schema.get("tables", {})
        self.all_foreign_keys = schema.get("foreign_keys", [])

        # V2 specific initialization
        self.model = None
        self.table_embeddings = None
        self.table_names_list = []
        self.column_embeddings = {}  # NEW: Store column embeddings

        if self.mode == "v2":
            self._init_v2()

    def attach_kg(self, kg):
        """
        Attach a SchemaKnowledgeGraph after construction.
        Useful when the KG is built after the selector is initialized.
        """
        self.kg = kg

    def _init_v2(self):
        """Lazy-load sentence-transformers and build embeddings (with caching)."""
        try:
            # Suppress verbose HuggingFace and transformers warnings
            # We use HuggingFace's sentence-transformers to compute semantic embeddings for table names
            # This allows us to match "customer info" to "CustomerDetails" table via embedding similarity
            # (not related to llama.cpp which is used separately for LLM inference)
            import warnings
            warnings.filterwarnings('ignore', category=UserWarning, module='huggingface_hub')
            warnings.filterwarnings('ignore', category=FutureWarning, module='transformers')
            
            from sentence_transformers import SentenceTransformer
            import numpy as np
            self.np = np
        except ImportError:
            print("Warning: sentence-transformers not installed. Falling back to V1.")
            self.mode = "v1"
            return

        # Try to load from cache first
        from backend.cache.cache_manager import CacheManager
        cache = CacheManager(self.db_name)  # Use passed-in db_name for dynamic caching
        cached_data = cache.load_embeddings()
        
        if cached_data:
            # Use cached embeddings
            print("Loading table embeddings from cache...")
            self.model = SentenceTransformer("all-MiniLM-L6-v2")  # Still need model for new queries
            self.table_names_list = cached_data.get("tables", [])
            self.table_embeddings = np.array(cached_data.get("embeddings", []))
            print(f"✓ Loaded {len(self.table_names_list)} table embeddings from cache")
            
            # NEW: Load column embeddings from cache
            cached_col_embeddings = cache.load_column_embeddings()
            if cached_col_embeddings:
                self.column_embeddings = cached_col_embeddings
                print(f"✓ Loaded column embeddings from cache")
            else:
                print("Building column embeddings (first run, will be cached)...")
                self.column_embeddings = self._build_column_embeddings()
                cache.save_column_embeddings(self.column_embeddings)
            
            return

        # No cache found, compute embeddings
        print("Building table embeddings (first run, will be cached)...")
        self.model = SentenceTransformer("all-MiniLM-L6-v2")

        corpus = []
        self.table_names_list = list(self.tables.keys())

        for table_name in self.table_names_list:
            info = self.tables[table_name]
            table_text = self._build_descriptor(table_name, info)
            corpus.append(table_text)

        self.table_embeddings = self.model.encode(corpus, show_progress_bar=False)
        
        # Save to cache for next time
        try:
            cache.save_embeddings(self.table_names_list, self.table_embeddings)
        except Exception as e:
            print(f"Warning: Could not save embeddings cache: {e}")
        
        # NEW: Build and cache column embeddings
        print("Building column embeddings (first run, will be cached)...")
        self.column_embeddings = self._build_column_embeddings()
        try:
            cache.save_column_embeddings(self.column_embeddings)
        except Exception as e:
            print(f"Warning: Could not save column embeddings cache: {e}")

    def _build_descriptor(self, table_name: str, info: dict) -> str:
        """Create a rich, schema-aware string to embed instead of just the name."""
        descriptor = [f"Table: {table_name}"]
        if "description" in info:
            descriptor.append(f"Description: {info['description']}")
            
        columns = info.get("columns", [])
        if columns:
            col_names = []
            for c in columns:
                if isinstance(c, dict):
                    name = c.get("name", "")
                    if c.get("primary_key"):
                        name += " (PrimaryKey)"
                    if c.get("foreign_key", False):
                        name += " (ForeignKey)"
                    col_names.append(name)
                else:
                    col_names.append(str(c))
            descriptor.append(f"Columns: {', '.join(col_names)}")
            
        return " | ".join(descriptor)

    def select_tables(self, question: str, top_k: int = 5) -> list[str]:
        """
        Hybrid Mode: prefer semantic results (v2) and fill with keyword matches (v1).
        Always returns at most top_k tables to avoid prompt bloat.
        """
        if not self.tables:
            return []

        v1_results = self._select_v1(question, top_k=top_k * 2)

        if self.mode == "v2" and self.model is not None:
            v2_results = self._select_v2(question, top_k=top_k * 2)
            out = []
            for t in v2_results:
                if t not in out:
                    out.append(t)
                if len(out) >= top_k:
                    return out
            for t in v1_results:
                if t not in out:
                    out.append(t)
                if len(out) >= top_k:
                    break
            return out

        return v1_results[:top_k]

    def _select_v1(self, question: str, top_k: int = 5) -> list[str]:
        """V1: Keyword and substring matching with simple plural handling."""
        q_lower = question.lower()
        # Basic plural normalization: remove 's' at the end of tokens
        q_tokens = set(re.findall(r'\w+', q_lower))
        norm_tokens = {t.rstrip('s') for t in q_tokens} | q_tokens

        scores = {}
        for table_full_name, info in self.tables.items():
            score = 0
            # Compare using just the table name part (after the dot)
            t_name_part = table_full_name.lower().split(".")[-1]
            t_name_norm = t_name_part.rstrip('s')

            cols_raw = info.get("columns", [])
            if cols_raw and isinstance(cols_raw[0], dict):
                cols_meta = [{"name": c["name"].lower(), "pk": c.get("primary_key", False)} for c in cols_raw]
            else:
                cols_meta = [{"name": c.lower(), "pk": False} for c in cols_raw]

            # 1. Table Name Match
            if t_name_part in norm_tokens or t_name_norm in norm_tokens:
                score += 25  # Increased weight
            
            # 2. Column Token Match
            for col in cols_meta:
                c_name = col["name"]
                c_name_norm = c_name.rstrip('s')
                if c_name in norm_tokens or c_name_norm in norm_tokens:
                    if "id" in c_name or col["pk"]:
                        score += 10
                    else:
                        score += 5

            # 3. Substring / Phrase Match
            if t_name_part in q_lower:
                score += 10
            
            for col in cols_meta:
                if col["name"] in q_lower:
                    score += 5

            scores[table_full_name] = score

        # Filter noise
        results = sorted([(t, s) for t, s in scores.items() if s >= 5],
                         key=lambda x: x[1], reverse=True)
        return [t for t, _ in results[:top_k]]

    def _select_v2(self, question: str, top_k: int = 5) -> list[str]:
        """V2: Embedding-based semantic search with cosine similarity."""
        q_embedding = self.model.encode([question], show_progress_bar=False)
        sims = self.np.dot(self.table_embeddings, q_embedding.T).flatten()

        scores = [
            (self.table_names_list[i], float(sim))
            for i, sim in enumerate(sims) if sim > 0.3
        ]
        scores.sort(key=lambda x: x[1], reverse=True)
        return [t for t, _ in scores[:top_k]]

    def _expand_foreign_keys(self, selected_tables: list[str]) -> list[str]:
        """
        Simple FK closure: includes immediate parent tables.
        Used as a fallback when no KG is attached.
        """
        expanded = set(selected_tables)

        # Root-level FK list (SchemaExtractor format)
        for fk in self.all_foreign_keys:
            source = fk.get("source_table")
            target = fk.get("target_table")
            if source in selected_tables and target in self.tables:
                expanded.add(target)

        # Table-level FKs (fallback/mock format)
        for table in selected_tables:
            if table in self.tables:
                for fk in self.tables[table].get("foreign_keys", []):
                    ref_table = fk.get("ref_table") or fk.get("target_table") if isinstance(fk, dict) else fk
                    if ref_table and ref_table in self.tables:
                        expanded.add(ref_table)

        return list(expanded)

    def _build_column_embeddings(self) -> dict:
        """
        Build embeddings for all columns across all tables.
        Returns dict with structure {
            "columns": [{"table": ..., "column": ..., "descriptor": ...}, ...],
            "embeddings": [[...], [...], ...]
        }
        """
        if self.model is None:
            return {}
        
        columns_meta = []
        embeddings = []
        
        for table_name, table_info in self.tables.items():
            # Get columns from table schema
            columns = table_info.get("columns", [])
            
            for col_def in columns:
                if isinstance(col_def, dict):
                    col_name = col_def.get("name")
                else:
                    col_name = str(col_def)
                
                if col_name:
                    col_type = ""
                    if isinstance(col_def, dict):
                        col_type = str(col_def.get("type", ""))
                    descriptor = f"{col_name} ({col_type}) from {table_name}".strip()
                    col_embedding = self.model.encode(descriptor, convert_to_tensor=False)
                    columns_meta.append({
                        "table": table_name,
                        "column": col_name,
                        "descriptor": descriptor,
                    })
                    embeddings.append(col_embedding.tolist())

        return {
            "columns": columns_meta,
            "embeddings": embeddings,
        }

    def get_retrieved_schema(self, question: str, top_k: int = 5) -> dict:
        """
        Returns the retrieved schema for the given question.

        If a KG is attached:
          - Delegates to kg.retrieve_schema() which uses Steiner-tree join path
            computation to include intermediate tables and SQL join hints.
        Otherwise:
          - Falls back to simple FK parent expansion.
        """
        selected = self.select_tables(question, top_k)

        if self.kg is not None:
            # KG-based retrieval: gives Steiner-tree join paths and SQL hints
            return self.kg.retrieve_schema(selected)

        # Fallback: simple FK parent expansion
        all_relevant = self._expand_foreign_keys(selected)
        retrieved_tables = {t: self.tables[t] for t in all_relevant if t in self.tables}
        retrieved_fks = [
            fk for fk in self.all_foreign_keys
            if fk.get("source_table") in retrieved_tables and fk.get("target_table") in retrieved_tables
        ]
        return {
            "tables": retrieved_tables,
            "foreign_keys": retrieved_fks
        }


if __name__ == "__main__":
    from backend.db.connector import DatabaseConnector
    from backend.db.config import DatabaseConfig, DBType
    from backend.schema.extractor import SchemaExtractor
    from backend.schema.knowledge_graph import SchemaKnowledgeGraph

    print("--- Text-to-SQL Table Selector + Knowledge Graph ---")

    print("\nSelect Database Type:")
    print("1. SQLite")
    print("2. PostgreSQL")
    print("3. MySQL")
    choice = input("Choice [1-3]: ").strip()

    if choice not in ["1", "2", "3"]:
        print("Invalid choice. Exiting.")
        sys.exit(1)

    schema_data = None
    connector = None

    try:
        db_type_map = {"1": DBType.SQLITE, "2": DBType.POSTGRESQL, "3": DBType.MYSQL}
        db_type = db_type_map[choice]

        params = {"db_type": db_type}
        if choice == "1":
            params["database"] = input("SQLite DB path: ").strip()
        else:
            params["host"]     = input("Host [localhost]: ").strip() or "localhost"
            params["port"]     = int(
                input(f"Port [{'5432' if choice == '2' else '3306'}]: ").strip()
                or (5432 if choice == "2" else 3306)
            )
            params["database"] = input("Database Name: ").strip()
            params["username"] = input("Username: ").strip()
            params["password"] = input("Password: ").strip()

        config    = DatabaseConfig(**params)
        connector = DatabaseConnector(config)

        if not connector.connect():
            print("Connection failed. Exiting.")
            sys.exit(1)

        print("Extracting schema...")
        extractor   = SchemaExtractor(connector)
        schema_data = extractor.extract_full_schema()
        connector.disconnect()

        # --- Build Knowledge Graph ---
        print("Building Knowledge Graph...")
        kg = SchemaKnowledgeGraph()
        kg.build_from_schema(schema_data)
        summary = kg.get_graph_summary()
        print(f"KG ready: {summary['total_tables']} tables, {summary['total_relationships']} relationships")

        # --- Save KG snapshot (new timestamped files every run) ---
        import json
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        snapshot_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "data", "kg_snapshots"
        )
        os.makedirs(snapshot_dir, exist_ok=True)

        json_path = os.path.join(snapshot_dir, f"kg_{timestamp}.json")
        png_path  = os.path.join(snapshot_dir, f"kg_{timestamp}.png")

        with open(json_path, "w") as f:
            json.dump(kg.export_to_json(), f, indent=2)
        print(f"KG saved → {json_path}")

        kg.visualize(png_path)   # saves PNG (requires matplotlib)

        mode = "v1" if "--v1" in sys.argv else "v2"
        selector = TableSelector(schema_data, mode=mode, kg=kg)
        print(f"Initialized in {selector.mode.upper()} mode with KG integration.")
        print("Type 'exit' to quit, 'graph' to show KG summary.\n")

        while True:
            question = input("Question: ").strip()
            if not question:
                continue
            if question.lower() in ["exit", "quit"]:
                break
            if question.lower() == "graph":
                print(summary)
                continue

            retrieved = selector.get_retrieved_schema(question, top_k=3)
            print(f"\n  Tables:  {list(retrieved['tables'].keys())}")

            if retrieved.get("join_sql_hints"):
                print("  Joins:")
                for hint in retrieved["join_sql_hints"]:
                    print(f"    {hint}")
            print()

    except KeyboardInterrupt:
        print("\nExiting...")
    except Exception as e:
        print(f"Error: {e}")
        import traceback; traceback.print_exc()
    finally:
        if connector:
            connector.disconnect()

