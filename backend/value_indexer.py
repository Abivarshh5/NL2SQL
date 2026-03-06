import re
from typing import Dict, List, Tuple, Set
from backend.db.connector import DatabaseConnector
from backend.schema.extractor import SchemaExtractor

class ValueIndexer:
    """
    Lite version of entity search.
    Scans the database for descriptive string values and indexes them
    to provide context hints for the LLM.
    """
    def __init__(self):
        # Maps value (lowercase) -> Set of (table_name, column_name)
        self.index: Dict[str, Set[Tuple[str, str]]] = {}
        # Strategy: only index columns that look like names, titles, categories
        self.targeted_patterns = [
            r'name', r'title', r'label', r'category', r'type', r'genre', r'artist', r'track', r'band', r'city', r'country'
        ]

    def index_database(self, connector: DatabaseConnector, schema_data: dict, limit_per_col: int = 1000):
        """
        Scans the database and builds an index of unique string values.
        """
        print("Deep Scanning database for descriptive values...")
        self.index = {}
        tables = schema_data.get("tables", {})

        for table_name, table_meta in tables.items():
            schema_name = table_meta.get("schema")
            # For SQLite 'main' is usually the default and can be omitted in queries
            # but SQLAlchemy often includes it.
            
            for column in table_meta.get("columns", []):
                col_name = column["name"]
                col_type = str(column["type"]).lower()

                # Only index string-like columns that match our patterns
                is_string = any(t in col_type for t in ["varchar", "text", "string", "char", "ntext", "nvarchar"])
                matches_pattern = any(re.search(pat, col_name, re.IGNORECASE) for pat in self.targeted_patterns)

                if is_string and matches_pattern:
                    try:
                        # Extract unique values. Handle schema qualification if present.
                        if "." in table_name:
                            parts = table_name.split(".")
                            # Quote each part: "main"."Artist"
                            quoted_table = ".".join([f'"{p}"' for p in parts])
                        else:
                            quoted_table = f'"{table_name}"'

                        query = f"SELECT DISTINCT \"{col_name}\" FROM {quoted_table} WHERE \"{col_name}\" IS NOT NULL LIMIT {limit_per_col}"
                        
                        rows = connector.execute_query(query)
                        count_for_col = 0
                        for row in rows:
                            val = str(row[col_name]).strip()
                            if val:
                                val_lower = val.lower()
                                if val_lower not in self.index:
                                    self.index[val_lower] = set()
                                self.index[val_lower].add((table_name, col_name))
                                count_for_col += 1
                        # print(f"  - Indexed {count_for_col} values for {table_name}.{col_name}")
                    except Exception as e:
                        print(f"  - Error indexing {table_name}.{col_name}: {e}")
                        pass
        
        print(f"Indexed {len(self.index)} unique values across targeted columns.")

    def lookup(self, query_text: str) -> List[dict]:
        """
        Searches the index for words present in the query.
        Returns a list of matches with table/column info.
        """
        # Split query into words, filter short/common words
        words = re.findall(r'\w+', query_text.lower())
        stop_words = {'the', 'and', 'for', 'list', 'show', 'all', 'with', 'starts', 'ends', 'that', 'where', 'find'}
        words = [w for w in words if len(w) > 2 and w not in stop_words]

        matches = []
        found_entities = set()

        # Simple keyword matching for now
        # Better: bi-gram or fuzzy match, but "Lite" version starts here.
        for word in words:
            if word in self.index:
                for table, col in self.index[word]:
                    entity_key = f"{table}.{col}:{word}"
                    if entity_key not in found_entities:
                        matches.append({
                            "word": word,
                            "table": table,
                            "column": col
                        })
                        found_entities.add(entity_key)
        
        # Also handle multi-word phrases (if query has 'smashing pumpkins')
        # We can check if any key in index is contained in query
        query_lower = query_text.lower()
        for indexed_val, locations in self.index.items():
            if indexed_val in query_lower and len(indexed_val) > 3:
                for table, col in locations:
                    entity_key = f"{table}.{col}:{indexed_val}"
                    if entity_key not in found_entities:
                        matches.append({
                            "word": indexed_val,
                            "table": table,
                            "column": col
                        })
                        found_entities.add(entity_key)

        return matches

    def get_hint(self, query_text: str) -> str:
        """
        Returns a formatted string containing hints for the LLM.
        """
        matches = self.lookup(query_text)
        if not matches:
            return ""

        hints = ["Database Value Hints:"]
        # Group by table/column for cleaner display
        grouped = {}
        for m in matches:
            key = (m["table"], m["column"])
            if key not in grouped:
                grouped[key] = []
            grouped[key].append(m["word"])

        for (table, col), vals in grouped.items():
            vals_str = ", ".join([f"'{v}'" for v in vals[:5]]) # show top 5 matches
            hints.append(f"- Identified {vals_str} likely in column '{col}' of table '{table}'")

        return "\n".join(hints)
