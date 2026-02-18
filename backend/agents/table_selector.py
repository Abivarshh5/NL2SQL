import os
import sys
import re
import warnings
from collections import Counter

# Silence unnecessary technical warnings from TensorFlow and oneDNN
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
os.environ['TF_ENABLE_ONEDNN_OPTS'] = '0'
warnings.filterwarnings('ignore', category=FutureWarning)

# Add parent directory to path for imports when running as script
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

class TableSelector:
    def __init__(self, schema: dict, mode: str = "v1"):
        """
        schema: dict output from SchemaExtractor.
        mode: "v1" for keyword matching, "v2" for embedding-based semantic search
        """
        self.schema = schema
        self.mode = mode
        self.tables = schema.get("tables", {})
        self.all_foreign_keys = schema.get("foreign_keys", []) # Root level in SchemaExtractor
        
        # V2 specific initialization
        self.model = None
        self.table_embeddings = None
        self.table_names_list = []
        
        if self.mode == "v2":
            self._init_v2()

    def _init_v2(self):
        """Lazy-load sentence-transformers and build embeddings."""
        try:
            # Import here to avoid taking a dependency if V2 isn't used
            from sentence_transformers import SentenceTransformer
            import numpy as np
            self.np = np
        except ImportError:
            print("Error: sentence-transformers or numpy not installed. Falling back to V1.")
            self.mode = "v1"
            return

        # Initialize model silently
        self.model = SentenceTransformer("all-MiniLM-L6-v2")
        
        corpus = []
        self.table_names_list = list(self.tables.keys())
        
        for table_name in self.table_names_list:
            info = self.tables[table_name]
            # Handle both list of strings or list of dicts (Extractor format)
            cols_raw = info.get("columns", [])
            if cols_raw and isinstance(cols_raw[0], dict):
                cols = ", ".join([c["name"] for c in cols_raw])
            else:
                cols = ", ".join(cols_raw)
            
            # Name Boosting: Repeat the table name to anchor the embedding
            table_text = (
                f"Table name: {table_name}. "
                f"{table_name}. {table_name}. {table_name}. "
                f"This table is called {table_name}. "
                f"Columns: {cols}."
            )
            corpus.append(table_text)
            
        self.table_embeddings = self.model.encode(corpus, show_progress_bar=False)

    def select_tables(self, question: str, top_k: int = 5) -> list[str]:
        """
        Union Mode: Runs keyword match AND semantic search, unioning the results.
        """
        if not self.tables:
            return []

        # Run both selection methods to increase recall
        v1_results = self._select_v1(question, top_k)
        
        v2_results = []
        if self.mode == "v2" and self.model is not None:
            v2_results = self._select_v2(question, top_k)
            
        # Union the results
        combined = list(set(v1_results) | set(v2_results))
        return combined

    def _select_v1(self, question: str, top_k: int = 5) -> list[str]:
        """V1: Keyword and substring matching."""
        q_lower = question.lower()
        q_tokens = set(re.findall(r'\w+', q_lower))
        
        scores = {}
        for table_name, info in self.tables.items():
            score = 0
            t_name_lower = table_name.lower()
            
            cols_raw = info.get("columns", [])
            if cols_raw and isinstance(cols_raw[0], dict):
                cols_lower = [c["name"].lower() for c in cols_raw]
            else:
                cols_lower = [c.lower() for c in cols_raw]
            
            # Exact token matching (High boost)
            if t_name_lower in q_tokens:
                score += 10
            
            for col in cols_lower:
                if col in q_tokens:
                    score += 5
                    
            # fuzzy substring match (only if no exact token matches found)
            if score == 0:
                if t_name_lower in q_lower or q_lower in t_name_lower:
                    score += 2
                for col in cols_lower:
                    if col in q_lower or q_lower in col:
                        score += 1
            
            scores[table_name] = score
            
        # Filter and sort
        results = sorted([(t, s) for t, s in scores.items() if s >= 2], 
                        key=lambda x: x[1], reverse=True)
        return [t for t, _ in results[:top_k]]

    def _select_v2(self, question: str, top_k: int = 5) -> list[str]:
        """V2: Embedding-based semantic search with cosine similarity."""
        q_embedding = self.model.encode([question], show_progress_bar=False)
        
        # Compute cosine similarity
        sims = self.np.dot(self.table_embeddings, q_embedding.T).flatten()
        
        # Sort and filter by similarity threshold
        scores = []
        for i, sim in enumerate(sims):
            if sim > 0.3:
                scores.append((self.table_names_list[i], sim))
        
        scores.sort(key=lambda x: x[1], reverse=True)
        return [t for t, _ in scores[:top_k]]

    def _expand_foreign_keys(self, selected_tables: list[str]) -> list[str]:
        """
        FK Closure expansion: Includes immediate parents to ensure join-ability.
        """
        expanded = set(selected_tables)
        
        # Search root-level FK list (Extractor format)
        for fk in self.all_foreign_keys:
            source = fk.get("source_table")
            target = fk.get("target_table")
            # If child is selected, add parent (referenced table)
            if source in selected_tables and target in self.tables:
                expanded.add(target)
        
        # Search table-level FKs (Fallback format)
        for table in selected_tables:
            if table in self.tables:
                fks = self.tables[table].get("foreign_keys", [])
                for fk in fks:
                    ref_table = fk.get("ref_table") or fk.get("target_table") if isinstance(fk, dict) else fk
                    if ref_table and ref_table in self.tables:
                        expanded.add(ref_table)
                        
        return list(expanded)

    def get_pruned_schema(self, question: str, top_k: int = 5) -> dict:
        """Returns the full schema dict filtered to selected and linked tables."""
        selected = self.select_tables(question, top_k)
        all_relevant = self._expand_foreign_keys(selected)
        
        pruned_tables = {t: self.tables[t] for t in all_relevant if t in self.tables}
        pruned_fks = [
            fk for fk in self.all_foreign_keys
            if fk.get("source_table") in pruned_tables and fk.get("target_table") in pruned_tables
        ]
        
        return {
            "tables": pruned_tables,
            "foreign_keys": pruned_fks
        }

if __name__ == "__main__":
    from backend.db.connector import DatabaseConnector
    from backend.db.config import DatabaseConfig, DBType
    from backend.schema.extractor import SchemaExtractor

    print("--- Text-to-SQL Table Selector (Interactive) ---")
    
    print("\nSelect Database Type:")
    print("1. SQLite")
    print("2. PostgreSQL")
    print("3. MySQL")
    print("4. Demo (Mock Schema)")
    choice = input("Choice [1-4]: ") or "4"

    schema_data = None
    connector = None
    
    try:
        if choice in ["1", "2", "3"]:
            db_type_map = {"1": DBType.SQLITE, "2": DBType.POSTGRESQL, "3": DBType.MYSQL}
            db_type = db_type_map[choice]
            
            params = {"db_type": db_type}
            if choice == "1":
                params["database"] = input("Enter SQLite DB path: ").strip()
            else:
                params["host"] = input("Host (localhost): ").strip() or "localhost"
                params["port"] = int(input(f"Port ({'5432' if choice=='2' else '3306'}): ").strip() or (5432 if choice=="2" else 3306))
                params["database"] = input("Database Name: ").strip()
                params["username"] = input("Username: ").strip()
                params["password"] = input("Password: ").strip()
            
            config = DatabaseConfig(**params)
            connector = DatabaseConnector(config)
            
            if connector.connect():
                extractor = SchemaExtractor(connector)
                schema_data = extractor.extract_full_schema()
                connector.disconnect()
            else:
                sys.exit(1)
        else:
            # Mock Schema for Demo
            schema_data = {
                "tables": {
                    "Artist": {"columns": ["ArtistId", "Name"]},
                    "Album": {"columns": ["AlbumId", "Title", "ArtistId"]},
                    "Track": {"columns": ["TrackId", "Name", "AlbumId", "GenreId"]},
                    "Genre": {"columns": ["GenreId", "Name"]},
                    "Playlist": {"columns": ["PlaylistId", "Name"]}
                },
                "foreign_keys": [
                    {"source_table": "Album", "target_table": "Artist"},
                    {"source_table": "Track", "target_table": "Album"},
                    {"source_table": "Track", "target_table": "Genre"}
                ]
            }

        if schema_data:
            mode = "v2" if "--v1" not in sys.argv else "v1"
            selector = TableSelector(schema_data, mode=mode)
            
            print(f"\nInitialized in {selector.mode.upper()} mode.")
            print("Enter questions to see selected tables (type 'exit' to quit).")
            
            while True:
                question = input("\nQuestion: ").strip()
                if question.lower() in ["exit", "quit"]:
                    break
                if not question:
                    continue
                    
                pruned = selector.get_pruned_schema(question, top_k=2)
                selected_list = list(pruned["tables"].keys())
                
                print(f"Selected Tables: {selected_list}")
                if pruned["foreign_keys"]:
                    print(f"Relevant FKs: {len(pruned['foreign_keys'])}")
                    
    except KeyboardInterrupt:
        print("\nExiting...")
    except Exception as e:
        print(f"Error: {e}")
    finally:
        if connector:
            connector.disconnect()



